from datetime import UTC, datetime
from threading import RLock
from typing import Literal, Protocol
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr


class SecretVersion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    credential_ref: UUID
    version_id: UUID
    environment_id: UUID
    consumer_ids: frozenset[UUID] = Field(min_length=1)
    purpose: str = Field(min_length=1, max_length=128)
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    revoked_at: AwareDatetime | None
    value: SecretStr = Field(min_length=1)


class ResolvedSecret(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    credential_ref: UUID
    version_id: UUID
    value: SecretStr


class SecretProvider(Protocol):
    mode: Literal["SIMULATED", "PRODUCTION"]

    def resolve(
        self, credential_ref: UUID, environment_id: UUID, purpose: str
    ) -> ResolvedSecret: ...


class SecretAccessError(Exception):
    pass


class SimulatedSecretProvider:
    mode: Literal["SIMULATED", "PRODUCTION"] = "SIMULATED"

    def __init__(self, consumer_id: UUID, versions: tuple[SecretVersion, ...]) -> None:
        self.consumer_id = consumer_id
        self._current = {item.credential_ref: item.model_copy(deep=True) for item in versions}
        self._lock = RLock()
        if len(self._current) != len(versions):
            raise ValueError("秘密引用存在重复当前版本")

    def resolve(self, credential_ref: UUID, environment_id: UUID, purpose: str) -> ResolvedSecret:
        with self._lock:
            record = self._current.get(credential_ref)
            now = datetime.now(UTC)
            if (
                record is None
                or record.environment_id != environment_id
                or self.consumer_id not in record.consumer_ids
                or record.purpose != purpose
                or not record.valid_from <= now < record.valid_until
                or record.revoked_at is not None
            ):
                raise SecretAccessError("秘密引用当前不可使用")
            return ResolvedSecret(
                credential_ref=record.credential_ref,
                version_id=record.version_id,
                value=record.value,
            )

    def rotate(self, expected_version: UUID, replacement: SecretVersion) -> None:
        with self._lock:
            current = self._current.get(replacement.credential_ref)
            if current is None or current.version_id != expected_version:
                raise ValueError("秘密引用版本已经变化")
            if (
                replacement.version_id == current.version_id
                or replacement.environment_id != current.environment_id
                or replacement.purpose != current.purpose
            ):
                raise ValueError("秘密引用的新版本范围无效")
            self._current[replacement.credential_ref] = replacement.model_copy(deep=True)

    def snapshot(self) -> tuple[SecretVersion, ...]:
        with self._lock:
            return tuple(record.model_copy(deep=True) for record in self._current.values())
