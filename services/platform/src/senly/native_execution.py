import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from sqlalchemy import text

from senly.contracts.core_models import Kind
from senly.contracts.models import ResourceType
from senly.contracts.native_models import DeviceCommand, ExecutionLease
from senly.contracts.runtime_models import StepResult
from senly.contracts.signing import parameter_digest
from senly.identity.models import AccessRequest, AuthenticatedIdentity, TrustedExecutionContext
from senly.identity.secrets import SecretProvider
from senly.identity.service import IdentityService
from senly.runtime.results import RunScope
from senly.runtime.service import RunService


class ApprovedCommandSource(Protocol):
    mode: str

    def read(self, action_id: UUID) -> tuple[DeviceCommand, ExecutionLease]: ...


@dataclass(frozen=True, repr=False)
class SignedDeviceCommand:
    body: bytes
    signature: bytes


class PlatformExecutionAuthority:
    def __init__(
        self,
        identity: IdentityService,
        actor: AuthenticatedIdentity,
        runs: RunService,
        commands: ApprovedCommandSource,
        secrets: SecretProvider,
        credential_ref: UUID,
        organization_id: UUID,
        device_session_id: UUID,
        purpose: str,
    ) -> None:
        self.mode = identity.settings.mode
        if any(source != self.mode for source in (runs.mode, commands.mode, secrets.mode)):
            raise ValueError("身份、任务、原命令及签名服务的环境模式必须一致")
        record = identity.read_current(actor)
        if record.principal.kind != Kind.EMPLOYEE:
            raise PermissionError("本地会话需要当前可信员工身份")
        self.identity = identity
        self.actor = actor
        self.runs = runs
        self.commands = commands
        self.secrets = secrets
        self.credential_ref = credential_ref
        self.environment_id = record.environment_id
        self.organization_id = organization_id
        self.device_session_id = device_session_id
        self.principal_id = record.principal.principal_id
        self.purpose = purpose
        secret = secrets.resolve(credential_ref, self.environment_id, "native.command.sign")
        self._key_version = secret.version_id
        self.validate_session()

    def _context(self, resource_id: UUID, action: str) -> TrustedExecutionContext:
        context = self.identity.authorize(
            self.actor,
            AccessRequest(
                environment_id=self.environment_id,
                organization_id=self.organization_id,
                resource_id=resource_id,
                action=action,
                purpose=self.purpose,
            ),
        )
        if context.executor_id != self.principal_id:
            raise PermissionError("当前执行员工与原本地会话不一致")
        return context

    def validate_session(self) -> None:
        self._context(self.device_session_id, "desktop_session.read")

    def _key(self) -> Ed25519PrivateKey:
        secret = self.secrets.resolve(
            self.credential_ref, self.environment_id, "native.command.sign"
        )
        if secret.version_id != self._key_version:
            raise PermissionError("签名版本已经变化，需要重新建立受控服务绑定")
        return Ed25519PrivateKey.from_private_bytes(
            base64.b64decode(secret.value.get_secret_value(), validate=True)
        )

    @property
    def public_key(self) -> Ed25519PublicKey:
        return self._key().public_key()

    def validate_command(self, command: DeviceCommand, lease: ExecutionLease) -> None:
        self.validate_session()
        original_command, original_lease = self.commands.read(command.action_id)
        if original_command != command or original_lease != lease:
            raise PermissionError("命令或执行租约与原获准记录不一致")
        if (
            lease.environment_id != self.environment_id
            or lease.organization_id != self.organization_id
            or lease.principal_id != self.principal_id
            or lease.device_session_id != self.device_session_id
            or command.device_session_id != lease.device_session_id
            or command.action_id != lease.action_id
            or command.lease_id != lease.lease_id
            or command.definition_version != lease.definition_version
            or command.parameter_hash != lease.parameter_hash
            or parameter_digest(command.parameters) != lease.parameter_hash
        ):
            raise PermissionError("原命令与当前员工、环境、组织或参数不一致")
        self._context(command.action_id, "desktop.execute")
        context = self._context(command.run_id, "run.read")
        snapshot = self.runs.get(context, command.run_id)
        if snapshot.run.execution_state.value not in {"Running", "Waiting"}:
            raise PermissionError("当前Run没有新增本地输入资格")
        pointer = next(
            (
                item
                for item in snapshot.resources
                if item.resource_type == ResourceType.step and item.object_id == command.step_id
            ),
            None,
        )
        if pointer is None:
            raise PermissionError("原命令的步骤不属于当前Run")
        scope = RunScope(self.environment_id, self.organization_id, command.run_id)
        with self.runs.engine.begin() as connection:
            result = self.runs.results.read(connection, scope, UUID(pointer.result_ref))
            run_purpose = connection.scalar(
                text(
                    "SELECT purpose FROM runtime.run WHERE environment_id=:environment_id "
                    "AND organization_id=:organization_id AND run_id=:run_id"
                ),
                scope.parameters(),
            )
        if run_purpose != self.purpose:
            raise PermissionError("当前消费用途与原Run用途不一致")
        if str(result.schema_id) != "urn:senly:lld:runtime:1.0.0#/$defs/StepResult":
            raise PermissionError("当前步骤结果没有固定到步骤Schema")
        step = StepResult.model_validate(result.content)
        if (
            step.step_id != command.step_id
            or step.version != pointer.version
            or step.status.value not in {"Running", "Waiting"}
        ):
            raise PermissionError("当前步骤没有新增本地输入资格")
        self._key()
        now = datetime.now(UTC)
        if (
            command.deadline <= now
            or lease.expires_at <= now
            or lease.issued_at > now
            or lease.issued_at >= lease.expires_at
            or lease.revoked_at is not None
        ):
            raise PermissionError("原命令或执行租约已经失效")

    def sign(self, action_id: UUID) -> SignedDeviceCommand:
        command, lease = self.commands.read(action_id)
        self.validate_command(command, lease)
        body = json.dumps(
            {"command": command.model_dump(mode="json"), "lease": lease.model_dump(mode="json")},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        return SignedDeviceCommand(body, self._key().sign(body))
