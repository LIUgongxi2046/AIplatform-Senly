import argparse
import asyncio
import fcntl
import hashlib
import hmac
import json
import os
import secrets
import stat
from collections.abc import AsyncGenerator, Callable, Generator, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from ssl import create_default_context
from threading import Event, RLock
from typing import Annotated, Any, Literal, Protocol, Self, TypedDict, cast
from uuid import UUID, uuid4, uuid5

import uvicorn
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.x509.oid import NameOID
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.security.utils import get_authorization_scheme_param
from joserfc.jwk import RSAKey
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr, TypeAdapter, model_validator
from pypdf import PdfReader
from senly.acceptance.api import install_acceptance
from senly.acceptance.service import seed_reference_data as seed_acceptance_data
from senly.adoption.api import install_adoption
from senly.adoption.models import AdoptionFailure
from senly.adoption.service import seed_reference_data as seed_adoption_data
from senly.agent.questions import AgentQuestions, QuestionBinding
from senly.agent.skills import SkillResolver
from senly.agent.tool_registry import AgentRole, ToolRegistry
from senly.app import create_platform_app
from senly.assets.api import install_assets
from senly.assets.definitions import DefinitionService, package_file
from senly.assets.errors import AssetFailure
from senly.assets.revisions import AssetService
from senly.cases.api import (
    CaseAssignInput,
    CaseNotificationCenter,
    CaseOpenRequest,
    CaseWorkbench,
    CaseWorkItemSpec,
    DecisionInput,
    WorkItemCompletions,
    install_case_api,
)
from senly.cases.handoff_receipts import HandoffReceipts, install_handoff_receipts
from senly.cases.handoffs import CaseHandoffs, install_handoff_creation
from senly.cases.listing import CaseLists, install_case_lists
from senly.cases.modes import ReminderProfile
from senly.cases.reader import CaseReader, install_case_reads
from senly.cases.receipts import WorkItemReceipts, install_work_item_receipts
from senly.cases.work_items import CaseWorkItems, install_work_item_creation
from senly.catalog.api import install_catalog
from senly.catalog.launch import PublishedWorkflowWorker
from senly.content.api import install_completion, install_uploads
from senly.content.completion import UploadCompletionService
from senly.content.documents import authorize_parse_document
from senly.content.inspection import inspect_markdown, inspect_pdf, inspect_text
from senly.content.simulation import (
    SimulatedContentConfig,
    SimulatedSourceAuthority,
    assemble_simulated_content,
    read_simulated_source,
    register_simulated_source,
    start_simulated_object_storage,
)
from senly.content.uploads import ContentActor, UploadService
from senly.context.api import install_context
from senly.context.service import Context
from senly.context.service import seed_reference_data as seed_context_reference
from senly.contracts.capability_models import ModelVerificationInputDefinition
from senly.contracts.case_models import (
    AcceptResourceInput,
    CaseView,
    CompleteResourceInput,
    HandoffView,
    ResultRef,
)
from senly.contracts.catalog import ToolCatalog
from senly.contracts.catalog_models import AssetContentView
from senly.contracts.core_models import (
    Kind,
    PrincipalView,
    SessionScope,
    WaitDecisionInput,
    WaitDecisionResult,
)
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.governance_upgrade_models import (
    PluginInstallRequest,
    SecurityMarkingRule,
)
from senly.contracts.identity_models import (
    AllowedClientId,
    AuthorizationResourceKind,
    EmploymentState,
    IdentityLifecycle,
    IdentityMappingDefinition,
    IdentityMappingView,
    IdentityMembership,
    IdentitySource,
    ServiceIdentityView,
)
from senly.contracts.metering_models import BudgetScopeView, ModelCallView
from senly.contracts.models import CreateRunRequest, RunInput1, StreamEvent
from senly.contracts.personal_models import ScheduleOverlapPolicy
from senly.contracts.registry import SchemaRegistry
from senly.contracts.resource_api import ResourceApi
from senly.contracts.runtime_models import Kind as WaitKind
from senly.contracts.runtime_models import QuestionType, RunWaitStatus, WaitResult
from senly.contracts.signing import parameter_digest
from senly.contracts.tool_models import ActionResult
from senly.conversation.api import install_conversation
from senly.conversation.service import ConversationService
from senly.data.api import install_data
from senly.data.service import seed_reference_data as seed_data_reference
from senly.desktop.api import install_desktop
from senly.desktop.models import DesktopSessionCreateInput
from senly.desktop.service import Desktop as DesktopService
from senly.desktop.service import seed_reference_data as seed_desktop_reference
from senly.followup.api import install_followup
from senly.followup.models import FollowupView
from senly.followup.service import seed_reference_data as seed_followup_tasks
from senly.fulfillment.api import install_fulfillment
from senly.fulfillment.authority import DatabaseRunStateReader, OperationsSubmissionAuthority
from senly.fulfillment.models import (
    FulfillmentCreateInput,
    FulfillmentStatus,
    FulfillmentView,
    SourceEventInput,
    SubmissionCreateInput,
    SubmissionState,
    SubmissionView,
)
from senly.fulfillment.runtime_receipts import (
    FULFILLMENT_RECEIPT_RULE,
    FULFILLMENT_SUBMISSION_QUEUE,
    fulfillment_submission_run,
    persist_fulfillment_acceptance,
    persist_fulfillment_unknown,
    reconcile_fulfillment_write,
    verify_fulfillment_receipt_completion,
)
from senly.fulfillment.service import Fulfillment, FulfillmentFailure
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.harness.api import harness_routes
from senly.harness.evaluation import OnlineEvaluationWorker
from senly.harness.isolation import SimulatedIsolation, SimulatedSandboxJobs
from senly.harness.ledger import HookLedger
from senly.harness.releases import ProfileReleases
from senly.harness.runtime import RuntimeHarness
from senly.harness.store import HarnessStore, profiles, sandboxes, scoped_transaction
from senly.harness.store import hooks as harness_hooks
from senly.identity.access_requests import AccessRequestService, install_access_requests
from senly.identity.admin_rbac import GOVERNANCE_ADMIN_ACTIONS, AdminRbacService, install_admin_rbac
from senly.identity.authorization import (
    authorize_transaction_resource,
    require_current_authorization,
    trusted_request_identity,
)
from senly.identity.directory import IdentityDirectory, install_identity_directory
from senly.identity.directory_export import IdentityDirectoryExport, install_identity_exports
from senly.identity.errors import IdentityFailure
from senly.identity.export_manifest import (
    EXPORT_INPUT_SCHEMA,
    EXPORT_RESULT_SCHEMA_REF,
    simulated_identity_export_manifest,
)
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    BrowserSession,
    IdentityRecord,
    ResourceGrant,
    ServiceDelegation,
    ServiceOwnership,
    TrustedExecutionContext,
)
from senly.identity.organizations import (
    OrganizationService,
    RetentionPolicy,
    SimulatedRetentionPolicySource,
    install_organizations,
)
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.scopes import scope_is_current
from senly.identity.secrets import SimulatedSecretProvider
from senly.identity.separation import AssetSeparationPolicySource
from senly.identity.service import IdentityService
from senly.identity.simulated_role_grants import SimulatedRoleGrants
from senly.identity.simulation_environment import (
    IdentityEnvironment,
    capture_environment,
    create_environment,
    restore_environment,
)
from senly.identity.verification_sources import (
    PostgresAccessVerificationSource,
    PostgresVerificationSource,
)
from senly.integration.action_api import install_action_reads, read_action
from senly.integration.action_intents import record_dispatch
from senly.knowledge.api import install_knowledge
from senly.knowledge.service import KnowledgeService
from senly.membership.api import install_membership
from senly.membership.models import CampaignView
from senly.membership.service import seed_reference_data as seed_membership_data
from senly.metering.approval import BudgetApprovalService
from senly.metering.models import BudgetDefinition, NativeMeasurement
from senly.metering.queries import MeteringQueries
from senly.metering.store import MeteringStore
from senly.model_gateway.access import ModelAccessDefinition, ModelAccessService
from senly.model_gateway.api import install_model_registry
from senly.model_gateway.credential import CredentialRotationService
from senly.model_gateway.export_authority import (
    ModelExportAuthorityStore,
    revalidate_export_authority,
)
from senly.model_gateway.export_worker import (
    EXPORT_INPUT_SCHEMA as MODEL_EXPORT_INPUT_SCHEMA,
)
from senly.model_gateway.export_worker import (
    EXPORT_NODE_KEY as MODEL_EXPORT_NODE_KEY,
)
from senly.model_gateway.export_worker import (
    EXPORT_QUEUE as MODEL_EXPORT_QUEUE,
)
from senly.model_gateway.export_worker import (
    EXPORT_RESULT_SCHEMA_REF as MODEL_EXPORT_RESULT_REF,
)
from senly.model_gateway.export_worker import ModelExportWorker, simulated_export_manifest
from senly.model_gateway.management import install_model_management
from senly.model_gateway.provider import ProviderEndpoint, ProviderInvocation, ProviderReply
from senly.model_gateway.real_adapter import (
    RealModelConversationAdapter,
    RealModelSettings,
    build_default_test_model_resources,
    load_default_test_model_configs,
    seed_default_test_models,
)
from senly.model_gateway.registry import ModelRegistry
from senly.model_gateway.runtime_authority import ModelExportRunAuthority
from senly.model_gateway.simulation import (
    SIMULATED_MODEL_DATA_VERSION,
    SimulatedModelReferences,
    simulated_model_draft,
)
from senly.model_gateway.verification_authority import VerificationAuthorization
from senly.model_gateway.verification_cancellation import VerificationCancellationReconciler
from senly.model_gateway.verification_manifest import VERIFICATION_INPUT_DEFINITION
from senly.model_gateway.verification_review import ModelVerificationReviewService
from senly.model_gateway.verification_run_authority import (
    ModelVerificationRunAuthority,
    VerificationResultSourceGuard,
)
from senly.model_gateway.verification_worker import VERIFICATION_RESULT_SCHEMA
from senly.ontology.api import install_ontology
from senly.ontology.governance import OntologyGovernance
from senly.ontology.graph import OntologyGraph, SourceObjectInput
from senly.ontology.models import (
    ObjectCreateInput,
    ObjectKind,
    ObjectStatus,
    PublishInput,
    RuleCreateInput,
    RuleKind,
    ValidateInput,
)
from senly.ontology.rule_validation import RuleValidationScheduler
from senly.ontology.rule_validation_worker import VERIFY_ACTION, RuleValidationWorker
from senly.ontology.security_markings import SecurityMarkings
from senly.ontology.service import OntologyService
from senly.ontology.starter_pack import inventory_exception_pack
from senly.operations.api import install_operations
from senly.operations.models import (
    AnalysisIssueView,
    ApprovalDecisionInput,
    ApprovalStatus,
    ApprovalView,
    ApproverOption,
    InventoryFact,
    InventoryStatus,
    MetricSnapshot,
    TimelinessState,
)
from senly.operations.service import Operations, OperationsFailure, decimal_text
from senly.opportunities.api import install_opportunities
from senly.personal.api import install_notification_settings
from senly.personal.authority import NotificationRecipientAuthority
from senly.personal.delivery import WorkbenchDeliveries
from senly.personal.delivery_manifest import RESULT_REF as DELIVERY_RESULT_REF
from senly.personal.delivery_manifest import simulated_workbench_manifest
from senly.personal.export import ACTION as NOTIFICATION_EXPORT_ACTION
from senly.personal.export import INPUT_SCHEMA as NOTIFICATION_EXPORT_INPUT_SCHEMA
from senly.personal.export import RESULT_REF as NOTIFICATION_EXPORT_RESULT_REF
from senly.personal.export import (
    NotificationExportManifest,
    NotificationExports,
    install_notification_exports,
)
from senly.personal.manifest import RESULT_REF as NOTIFICATION_RESULT_REF
from senly.personal.manifest import simulated_notification_manifest
from senly.personal.notifications import NotificationService
from senly.personal.policies import SimulatedNotificationPolicyVerifier
from senly.personal.worker import NotificationWorker
from senly.pharmacy.api import install_pharmacy
from senly.pharmacy.models import (
    MaterialCreateInput,
    MaterialView,
    ReviewView,
    TaskCreateInput,
    TaskView,
)
from senly.plugins.api import plugin_routes
from senly.plugins.credentials import CredentialBindings, CredentialInput, OAuthBroker, SecretVault
from senly.plugins.drift import McpDrifts
from senly.plugins.installations import PluginInstallations
from senly.plugins.packages import (
    ManifestInput,
    PackageActor,
    PackageMaterials,
    PluginPackages,
)
from senly.plugins.runtime import PluginRuntimeGate
from senly.quality.api import install_evaluations
from senly.quality.evaluation import EvaluationService
from senly.quality.worker import EvaluationWorker
from senly.readiness.api import install_readiness
from senly.readiness.service import seed_reference_data as seed_readiness_data
from senly.recall.api import install_recall
from senly.recall.models import NoticeView, StoreTaskView
from senly.recall.service import seed_reference_data as seed_recall_notices
from senly.replenishment.api import install_replenishment
from senly.replenishment.models import PlanAdoptInput, PlanView
from senly.replenishment.service import ReplenishmentFailure
from senly.replenishment.service import seed_reference_data as seed_replenishment_plans
from senly.runtime.admission import ActionPublication, NodeDefinition, SimulatedManifestProvider
from senly.runtime.api import install_runtime
from senly.runtime.cron import (
    CatalogCronDispatch,
    CronConfiguration,
    CronScheduler,
    CronWorker,
    PublishedCron,
)
from senly.runtime.cursors import CursorCodec
from senly.runtime.messages import MessageWriter
from senly.runtime.queue import JobLease
from senly.runtime.results import ResultStore, RunScope, set_scope
from senly.runtime.schema_debug import SchemaDebug, WorkflowToolCallResult
from senly.runtime.service import ExternalResolution, OriginalWriteReceipt, RunService
from senly.runtime.simulation import SimulatedSourceReader
from senly.runtime.simulation_parse import (
    PARSE_INPUT_SCHEMA,
    PARSE_NODE_KEY,
    PARSE_QUEUE,
    simulated_parse_manifest,
)
from senly.runtime.stream import StreamStore
from senly.runtime.trigger_events import CronInputTemplate, TriggerPublication
from senly.runtime.webhooks import PublishedWebhook, WebhookReceiver
from senly.runtime.wecom_message import WeComCredentials
from senly.runtime.workflow_tools import WorkflowReadTool, WorkflowTools
from senly.semantics.api import install_semantics
from senly.semantics.models import MetricView as SemanticMetricView
from senly.semantics.service import seed_reference_data as seed_semantics_data
from senly.suppliers.api import install_suppliers
from senly.suppliers.models import MaterialView as SupplierMaterialView
from senly.suppliers.models import ProfileView as SupplierProfileView
from senly.suppliers.models import ReviewDecision as SupplierReviewDecision
from senly.suppliers.models import ReviewView as SupplierReviewView
from senly.suppliers.service import seed_reference_data as seed_suppliers_data
from senly.support.api import install_support
from senly.support.models import TicketView
from senly.support.service import seed_reference_data as seed_support_tickets
from senly.tooling import store as tooling_store
from senly.tooling.access_grant_api import authorize_browser_access_grant, install_access_grants
from senly.tooling.access_grant_authority import AccessGrantAuthority, SourceAccess
from senly.tooling.access_grant_consumer import AccessGrantConsumer
from senly.tooling.access_grant_verification import (
    AccessGrantVerificationScheduler,
    SimulatedAccessGrantVerificationManifest,
)
from senly.tooling.access_grant_worker import AccessGrantVerificationWorker
from senly.tooling.access_grants import AccessGrantService
from senly.tooling.api import install_tooling
from senly.tooling.models import McpScope, McpServiceInput, McpTransport, ToolCallInput, ToolMode
from senly.tooling.seed import seed_reference_data as seed_tooling_reference
from senly.training.api import install_training
from senly.training.service import TrainingFailure
from senly.training.service import seed_reference_data as seed_training_courses
from sqlalchemy import bindparam, create_engine, insert, select, text, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection
from starlette.testclient import TestClient
from starlette.types import Lifespan
from uvicorn.protocols.http.h11_impl import H11Protocol, RequestResponseCycle

from deploy.demo_seed import DemoSeedContext, seed_rich_demo_data
from deploy.demo_seed.read_upgrade import (
    legacy_skill_profiles,
    owned_desktop_sessions,
    upgrade_records,
)
from deploy.preview_login import (
    ACCOUNTS,
    ADMIN,
    BUSINESS,
    DEVELOPMENT,
    DISPLAY_NAMES,
    ROLE_ACTIONS,
    SUPER,
    install_simulated_authorization,
    new_passwords,
    prepare_subjects,
)
from deploy.preview_organization import seed_preview_organization
from deploy.simulation_cursor_keys import CursorConsumer, restore_cursor_keys
from deploy.simulation_fulfillment_support import SimulatedDocumentSource
from deploy.simulation_model_verification import (
    SUBJECT as MODEL_VERIFICATION_SUBJECT,
)
from deploy.simulation_model_verification import (
    SimulationModelVerification,
    register_verification_budget,
    verification_input,
)
from deploy.simulation_operations_support import (
    CASE_IDS,
    SimulatedApprovalAuthority,
    SimulatedInventorySource,
    SimulatedMetricSource,
    approval_payload,
    recommendation_patch,
)
from deploy.simulation_run_scenario import scenario as build_run_scenario
from deploy.simulation_triggers import PluginBinding, TriggerConfiguration, TriggerCredentials


class SimulationApprovalAuthority(SimulatedApprovalAuthority):
    def __init__(
        self,
        approver_id: UUID,
        approver_name: str,
        *,
        initial_submissions: int = 0,
    ) -> None:
        super().__init__()
        self.submissions = initial_submissions
        self._approver_id = approver_id
        self._approver_name = approver_name

    def approvers(
        self, context: TrustedExecutionContext, case_id: UUID
    ) -> list[ApproverOption]:
        del context, case_id
        return [
            ApproverOption(
                approver_id=self._approver_id,
                approver_name=self._approver_name,
                position="供应链审批岗位（R03责任人）",
            )
        ]


class Scenario(Protocol):
    def __call__(self) -> tuple[RunService, Any, TrustedExecutionContext, CreateRunRequest]: ...


class ModelVerificationScope(TypedDict):
    environment_id: UUID
    organization_id: UUID
    purpose: str


class SimulationCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal["1"] = "1"
    configuration: dict[str, Any]
    identity_material: SecretStr
    provider_credential: SecretStr
    environment_id: UUID
    organization_id: UUID
    web_origin: str
    worker_subject: str
    worker_principal_id: UUID
    secondary_subject: str
    secondary_principal_id: UUID
    create_request: CreateRunRequest
    business_manifest: dict[str, Any]
    current_run: dict[str, UUID]
    current_model: dict[str, UUID]
    model_references: SimulatedModelReferences
    audit_policy: RetentionPolicy
    notification_references: dict[str, UUID]
    notification_policies: dict[str, dict[str, Any]]
    export_application_id: UUID
    export_manifest_id: UUID
    notification_application_id: UUID
    notification_manifest_id: UUID
    delivery_application_id: UUID
    delivery_manifest_id: UUID
    model_export_application_id: UUID
    model_export_manifest_id: UUID
    cursor_keys: dict[CursorConsumer, SecretStr] | tuple[SecretStr, ...]
    object_directory: Path | None
    content_configuration: dict[str, UUID] | None

    def private_json(self) -> bytes:
        payload = self.model_dump(mode="json")
        payload["identity_material"] = self.identity_material.get_secret_value()
        payload["provider_credential"] = self.provider_credential.get_secret_value()
        if isinstance(self.cursor_keys, tuple):
            payload["cursor_keys"] = [key.get_secret_value() for key in self.cursor_keys]
        else:
            payload["cursor_keys"] = {
                consumer.value: key.get_secret_value() for consumer, key in self.cursor_keys.items()
            }
        return (json.dumps(payload, ensure_ascii=False) + "\n").encode()


class SimulationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Literal["SIMULATED"]
    host: Literal["127.0.0.1"] = "127.0.0.1"
    port: int = Field(ge=1024, le=65535)
    web_origin: HttpUrl
    output: Path
    policy_validity_seconds: int = Field(default=3600, gt=0)
    worker_token_lifetime_seconds: int = Field(default=300, ge=3, le=300)
    access_grant_verifier_subject: Annotated[str, Field(min_length=1, max_length=256)] | None = None
    ontology_dispatch_worker_subject: (
        Annotated[str, Field(min_length=1, max_length=256)] | None
    ) = None
    rule_validation_worker_subject: (
        Annotated[str, Field(min_length=1, max_length=256)] | None
    ) = None
    evaluation_worker_subject: Annotated[str, Field(min_length=1, max_length=256)] | None = None
    access_grant_consumer_subject: Annotated[str, Field(min_length=1, max_length=256)] | None = None
    resume: bool = False
    preview_accounts: bool = False
    model_verification: bool = False
    demo_data: bool = False
    tool_read_endpoint: tuple[str, ...] = ()
    tool_mcp_endpoint: tuple[str, ...] = ()
    plugin_idp_endpoint: tuple[str, ...] = ()
    external_ca_file: Path | None = None
    plugin_idp_secret_file: Path | None = None
    upload_docx_executable: Path | None = None
    upload_font_manifest: Path | None = None

    @model_validator(mode="after")
    def require_compatible_settings(self) -> Self:
        if (self.upload_docx_executable is None) != (self.upload_font_manifest is None):
            raise ValueError("上传组合需要同时提供Office执行文件与字体清单")
        if self.demo_data and not self.preview_accounts:
            raise ValueError("模拟体验数据需要启用预览账号")
        return self

    def prepare(self) -> Path:
        if self.web_origin.scheme != "https" or self.web_origin.host != "localhost":
            raise ValueError("SIMULATED浏览器入口需要明确的HTTPS localhost来源")
        root = Path(__file__).resolve().parents[1]
        if self.resume and self.output.is_symlink():
            raise ValueError("恢复目录不能使用符号链接")
        output = self.output.resolve()
        if not output.is_relative_to(root / ".research_work"):
            raise ValueError("模拟数据目录必须位于项目专用中间结果目录")
        if self.resume:
            if not output.is_dir() or output.is_symlink():
                raise ValueError("恢复需要原模拟目录")
            private = output / "private"
            if not private.is_dir() or private.is_symlink():
                raise ValueError("恢复需要原私密配置目录")
            if private.stat().st_uid != os.getuid() or private.stat().st_mode & 0o077:
                raise PermissionError("恢复配置目录权限无效")
            return private
        output.mkdir(mode=0o700, parents=True, exist_ok=False)
        output.chmod(0o700)
        private = output / "private"
        private.mkdir(mode=0o700)
        return private


class SimulatedBusinessManifestProvider(SimulatedManifestProvider):
    def verify_completion_in_transaction(
        self, connection: Connection, scope: RunScope, completion_rule_ref: str
    ) -> bool:
        if completion_rule_ref == FULFILLMENT_RECEIPT_RULE:
            return verify_fulfillment_receipt_completion(connection, scope)
        return self.verify_completion(scope.run_id, completion_rule_ref)


type SimulatedProviderOutcome = Literal[
    "Completed", "NotSent", "UsageUnknown", "ResponseLost", "HoldResponse",
]


class ControlInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal[
        "append",
        "append_with_short_cursor",
        "new_run",
        "new_fulfillment_run",
        "new_trigger_run",
        "prepare_project_directory",
        "prepare_project_dependencies",
        "prepare_project_schemas",
        "prepare_project_agent_skills",
        "new_short_run",
        "revoke",
        "restore",
        "state",
        "switch_secondary",
        "switch_primary",
        "disconnect_streams",
        "wire_duplicate",
        "wire_gap",
        "step_running",
        "append_many",
        "create_human_wait",
        "grant_workflow_debug_wait",
        "grant_step_output_read",
        "revoke_step_output_read",
        "prepare_workflow_debug_reviewer",
        "create_unknown_write",
        "publish_original_write_receipt",
        "record_run_audit",
        "original_write_query_count",
        "fulfillment_source_state",
        "grant_action_read",
        "grant_rule_lifecycle",
        "revoke_action_read",
        "revoke_original_write",
        "revoke_fulfillment_submission_read",
        "revoke_fulfillment_submission_query",
        "grant_fulfillment_submission_query",
        "consume_wait",
        "schedule_notification",
        "grant_notification_worker_run",
        "grant_notification_worker_case",
        "grant_secondary_notification_actions",
        "lease_notification",
        "finish_notification_lease",
        "mark_notification_unknown",
        "read_original_notification",
        "block_notification_receiver",
        "expire_notification_receiver_membership",
        "restore_notification_receiver",
        "pause_delivery_sent",
        "resume_delivery_sent",
        "set_delivery_lease_seconds",
        "worker_identity_state",
        "pause_delivery_reconciliation",
        "resume_delivery_reconciliation",
        "delivery_connection_state",
        "grant_notification",
        "revoke_notification_source",
        "restore_notification_source",
        "grant_case_read",
        "consume_handoff",
        "grant_notification_settings",
        "revoke_model_read",
        "set_model_provider_outcome",
        "pause_model_verification",
        "resume_model_verification",
        "prepare_project_model_debug",
    ]
    text: str | None = None
    count: Annotated[int, Field(strict=True, ge=1, le=300)] | None = None
    provider_outcome: SimulatedProviderOutcome | None = None
    provider_iteration: Annotated[int, Field(strict=True, ge=1, le=999)] | None = None


class SimulatedStreamTransport(StreamStore):
    def __init__(self, source: StreamStore) -> None:
        super().__init__(source.engine, source.results, source.retention)
        self.faults: dict[UUID, Literal["wire_duplicate", "wire_gap"]] = {}
        self.lock = RLock()

    def events(self, connection: Connection, scope: RunScope, cursor: UUID) -> list[StreamEvent]:
        events = super().events(connection, scope, cursor)
        with self.lock:
            fault = self.faults.get(scope.run_id)
            if fault == "wire_gap" and len(events) < 2:
                return []
            if fault is not None and events:
                del self.faults[scope.run_id]
                if fault == "wire_duplicate":
                    return [events[0], events[0], *events[1:]]
                return events[1:]
        return events


def write_private(path: Path, value: bytes) -> None:
    pending = path.with_name("." + path.name + "." + str(uuid4()))
    descriptor = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(pending, path)
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read_private(path: Path) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as stream:
        status = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(status.st_mode)
            or status.st_uid != os.getuid() or status.st_mode & 0o077
        ):
            raise PermissionError("恢复配置文件权限无效")
        return stream.read()


def load_simulated_trigger_bindings(
    private: Path, workflow: SchemaDebug, identity: IdentityService, organization_id: UUID,
    *, provider_executor: Callable[[UUID], AuthenticatedIdentity | None] | None = None,
) -> tuple[dict[UUID, PublishedCron], WebhookReceiver | None]:
    configuration_path = private / "trigger-bindings.json"
    credentials_path = private / "trigger-credentials.json"
    if not os.path.lexists(configuration_path):
        if os.path.lexists(credentials_path):
            raise ValueError("签名凭证需要对应的触发器配置")
        return {}, None
    if identity.settings.mode != "SIMULATED" or workflow.runtime.mode != "SIMULATED":
        raise PermissionError("触发器私密文件仅适用于 SIMULATED 组合")
    configuration = TriggerConfiguration.model_validate_json(read_private(configuration_path))
    environment_id = identity.settings.environment_id
    if (configuration.environment_id, configuration.organization_id) != (
        environment_id, organization_id,
    ):
        raise PermissionError("触发器配置超出当前环境或组织")
    schedules = dict(item.bind(environment_id, organization_id) for item in configuration.cron)
    signed: dict[UUID, PublishedWebhook] = {}
    for item in configuration.signed_events:
        admission = item.admission()
        signed[admission.trigger.trigger_id] = item.bind(
            environment_id, organization_id, admission,
            github_push=item.github_push if isinstance(item, PluginBinding) else None,
            feishu_message=item.feishu_message if isinstance(item, PluginBinding) else None,
            wecom_message=item.wecom_message if isinstance(item, PluginBinding) else None,
            wecom_approval=item.wecom_approval if isinstance(item, PluginBinding) else None,
        )
    if len(schedules) != len(configuration.cron) or len(signed) != len(configuration.signed_events):
        raise ValueError("触发器配置存在重复编号")
    if not signed:
        if os.path.lexists(credentials_path):
            raise ValueError("签名凭证需要对应的签名事件配置")
        return schedules, None
    secrets_file = TriggerCredentials.model_validate_json(read_private(credentials_path))
    provider = SimulatedSecretProvider(secrets_file.consumer_id, secrets_file.credentials)
    has_provider_callbacks = any(
        any(source is not None for source in (
            item.github_push, item.feishu_message, item.wecom_message, item.wecom_approval,
        ))
        for item in signed.values()
    )
    if has_provider_callbacks and provider_executor is None:
        raise ValueError("供应方原始回调需要已登记服务身份入口")
    for release in signed.values():
        provider.resolve(release.credential_ref, environment_id, release.secret_purpose)
        if release.github_push is not None:
            provider.resolve(release.github_push.credential_ref, environment_id, "github.verify")
        if release.feishu_message is not None:
            provider.resolve(
                release.feishu_message.encrypt_key_ref, environment_id, "feishu.encrypt",
            )
            provider.resolve(
                release.feishu_message.verification_token_ref, environment_id, "feishu.challenge",
            )
        for source in (release.wecom_message, release.wecom_approval):
            if source is None:
                continue
            key = provider.resolve(
                source.encrypt_key_ref, environment_id, "wecom.encrypt",
            )
            token = provider.resolve(
                source.token_ref, environment_id, "wecom.verify",
            )
            WeComCredentials.from_values(
                key.value.get_secret_value(), token.value.get_secret_value(),
            )
    receiver = WebhookReceiver(
        workflow.runtime, identity, provider, signed.__getitem__, workflow=workflow,
        provider_executor=provider_executor if has_provider_callbacks else None,
    )
    return schedules, receiver


def simulated_cron_executor(
    environment: IdentityEnvironment, identity: IdentityService, principal_id: UUID,
) -> AuthenticatedIdentity | None:
    store = identity.store
    if not isinstance(store, PostgresIdentityStore) or store is not environment.store:
        raise ValueError("定时服务恢复需要当前环境的持久身份服务")
    original = store.read_principal(environment.settings.environment_id, principal_id)
    if (
        original is None or not original.enabled or original.principal.kind is not Kind.SERVICE
        or original.issuer != environment.settings.issuer
    ):
        return None
    return identity.authenticate_service_token(SecretStr(environment.token(sub=original.subject)))


def create_certificate(private: Path) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Senly SIMULATED localhost")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    write_private(
        private / "localhost-key.pem",
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    write_private(
        private / "localhost-cert.pem", certificate.public_bytes(serialization.Encoding.PEM)
    )


@contextmanager
def identity_environment(
    key: RSAKey, origin: str, *, auto_bind_default_scope: bool = False
) -> Generator[IdentityEnvironment]:
    yield from create_environment(
        key,
        use_postgres=True,
        web_origin=origin,
        auto_bind_default_scope=auto_bind_default_scope,
    )


def run(settings: SimulationSettings) -> None:
    private = settings.prepare()
    web_origin = str(settings.web_origin).rstrip("/")
    checkpoint = (
        SimulationCheckpoint.model_validate_json(
            read_private(private / "composition-checkpoint.json")
        )
        if settings.resume else None
    )
    if checkpoint is not None and checkpoint.web_origin != web_origin:
        raise ValueError("恢复入口与原浏览器来源不一致")
    enable_preview_evaluation = (
        checkpoint is not None and settings.preview_accounts
        and checkpoint.configuration.get("evaluation_worker_subject") is None
        and settings.evaluation_worker_subject == "simulation-evaluation-worker"
    )
    if checkpoint is not None and {
        "preview_accounts": False, "model_verification": False, "demo_data": False,
        "evaluation_worker_subject": None, "ontology_dispatch_worker_subject": None,
        "external_ca_file": None, "plugin_idp_secret_file": None,
        **checkpoint.configuration,
        **({"evaluation_worker_subject": settings.evaluation_worker_subject}
           if enable_preview_evaluation else {}),
    } != (
        settings.model_dump(mode="json", exclude={"resume"})
    ):
        raise ValueError("恢复参数与原SIMULATED组合不一致")
    if (
        checkpoint is not None
        and settings.upload_docx_executable is not None
        and checkpoint.content_configuration is None
    ):
        raise ValueError("恢复配置与原内容组合不一致")
    scenario = cast(Scenario, build_run_scenario)
    if checkpoint is None:
        signing_key = RSAKey.generate_key(2048, parameters={"kid": str(uuid4()), "alg": "RS256"})
        identity_context = identity_environment(
            signing_key,
            web_origin,
            auto_bind_default_scope=settings.preview_accounts,
        )
    else:
        identity_context = contextmanager(restore_environment)(
            checkpoint.identity_material,
            database_url=os.environ["SENLY_IDENTITY_DATABASE_URL"],
            auto_bind_default_scope=settings.preview_accounts,
        )
    with ExitStack() as resources:
        owner_flags = os.O_RDWR | os.O_NOFOLLOW
        if checkpoint is None:
            owner_flags |= os.O_CREAT | os.O_EXCL
        owner_fd = os.open(private / "composition.lock", owner_flags, 0o600)
        resources.callback(os.close, owner_fd)
        owner_status = os.fstat(owner_fd)
        if owner_status.st_uid != os.getuid() or owner_status.st_mode & 0o077:
            raise PermissionError("模拟组合独占记录权限无效")
        fcntl.flock(owner_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if checkpoint is None:
            create_certificate(private)
        else:
            read_private(private / "localhost-key.pem")
            read_private(private / "localhost-cert.pem")
        environment = resources.enter_context(identity_context)
        if checkpoint is None:
            environment.settings = environment.settings.model_copy(
                update={
                    "session_lifetime_seconds": 3600,
                    "authorization_endpoint": HttpUrl(web_origin + "/__simulation/authorize"),
                }
            )
            environment.settings = type(environment.settings).model_validate(
                environment.settings.model_dump()
            )
        configured, _, _, create_request = scenario()
        (admission,) = cast(SimulatedManifestProvider, configured.manifests).admissions.values()
        catalog_path = Path(__file__).resolve().parents[1] / "design/lld/tool-catalog.json"
        agent_tools = ToolRegistry(
            ToolCatalog.model_validate_json(catalog_path.read_bytes()), configured.results.registry,
        )
        business_manifest = {
            "document": admission.document(),
            "business_state": admission.business_state.model_dump(mode="json"),
        }
        agent_questions_published = (
            checkpoint is None or checkpoint.business_manifest != business_manifest
        )
        if agent_questions_published:
            publication = agent_tools.bind(AgentRole.EXECUTE, ("ask_user_question",))
            admission = replace(
                admission,
                nodes=tuple(replace(node, agent_tools=publication) for node in admission.nodes),
            )
            business_manifest["document"] = admission.document()
        if checkpoint is not None:
            if checkpoint.business_manifest != business_manifest:
                raise ValueError("原业务Manifest与当前组合不一致")
            create_request = checkpoint.create_request
            admission = replace(
                admission, application_id=create_request.application_id,
                manifest_id=create_request.manifest_id,
            )
        provider = SimulatedBusinessManifestProvider({admission.manifest_id: admission})
        runtime_engine = create_engine(
            configured.engine.url.set(username="senly_c03_runtime"), hide_parameters=True
        )
        with runtime_engine.connect() as connection:
            runtime_role = connection.execute(
                text(
                    "SELECT rolname,rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user"
                )
            ).one()
            if runtime_role.rolsuper or runtime_role.rolbypassrls:
                raise PermissionError("运行服务需要受限PostgreSQL身份")
            runtime_database_role = str(runtime_role.rolname)
        write_source = SimulatedSourceReader()
        original_writes: dict[UUID, WaitResult] = {}
        service = RunService(
            StreamStore(runtime_engine, configured.results, configured.stream.retention),
            provider,
            mode=configured.mode,
            effects=write_source,
        )
        configured.engine.dispose()
        transport = SimulatedStreamTransport(service.stream)
        service.stream = transport
        app = create_platform_app(
            environment.settings,
            environment.store,
            environment.http_client,
            environment.secret_provider,
        )
        identity = cast(IdentityService, app.state.identity_service)
        provider_credential = (
            checkpoint.provider_credential if checkpoint is not None
            else SecretStr(secrets.token_urlsafe(48))
        )
        provider_directory = private / "provider-results"
        if checkpoint is None:
            provider_directory.mkdir(mode=0o700)
        elif (
            not provider_directory.is_dir() or provider_directory.is_symlink()
            or provider_directory.stat().st_uid != os.getuid()
            or provider_directory.stat().st_mode & 0o077
        ):
            raise PermissionError("原SIMULATED模型来源目录不可使用")
        provider_lock = RLock()
        provider_outcome: SimulatedProviderOutcome = "Completed"
        provider_iteration: int | None = None
        provider_response_release = Event()
        verification_paused = Event()

        def require_provider(authorization: str) -> None:
            expected = "Bearer " + provider_credential.get_secret_value()
            if not hmac.compare_digest(authorization, expected):
                raise HTTPException(403, "SIMULATED模型服务凭证无效")

        @app.post("/__simulation/provider/invoke", include_in_schema=False)
        def simulated_provider_invoke(
            invocation: ProviderInvocation,
            authorization: Annotated[str, Header()],
            idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
        ) -> ProviderReply:
            require_provider(authorization)
            if idempotency_key != str(invocation.call_id):
                raise HTTPException(409, "SIMULATED模型调用标识不一致")
            path = provider_directory / (str(invocation.call_id) + ".json")
            digest = parameter_digest(invocation.model_dump(mode="json"))
            with provider_lock:
                invocations = provider_directory / (str(invocation.call_id) + ".invocations")
                count = int(read_private(invocations)) if invocations.is_file() else 0
                write_private(invocations, str(count + 1).encode())
                if path.exists():
                    original = json.loads(read_private(path))
                    if original["request_digest"] != digest:
                        raise HTTPException(409, "原模型调用输入不一致")
                    return ProviderReply.model_validate(original["reply"])
                evidence_ref = uuid4()
                proposal_input = invocation.input
                outcome = provider_outcome if provider_iteration is None or (
                    isinstance(proposal_input, dict)
                    and proposal_input.get("iteration") == provider_iteration
                ) else "Completed"
                completed = outcome != "NotSent"
                known = outcome in {"Completed", "ResponseLost", "HoldResponse"}
                output: dict[str, Any] | None = {"mode": "SIMULATED", "accepted": True}
                if (
                    isinstance(proposal_input, dict)
                    and proposal_input.get("agent_strategy") == "规划与执行"
                ):
                    skills = proposal_input["skills"]
                    task = proposal_input["task"]
                    assert isinstance(skills, list) and isinstance(task, dict)
                    assert all(isinstance(skill, dict) and skill["path"] == "SKILL.md"
                               for skill in skills)
                    if proposal_input["phase"] == "plan":
                        output = {"kind": "plan", "steps": [{
                            "skill_id": skill["skill_id"], "objective": "核对日报总额",
                        } for skill in skills if isinstance(skill, dict)]}
                    else:
                        output = {"kind": "answer", "output": {"accepted": (
                            task.get("total") == 7 and any(
                                isinstance(skill, dict) and skill["content"] ==
                                f"# SIMULATED 日报核查\n\n{create_request.purpose}\n"
                                for skill in skills
                            )
                        )}}
                elif isinstance(proposal_input, dict) and "agent_strategy" in proposal_input:
                    observed = proposal_input["observations"]
                    task = proposal_input["task"]
                    assert isinstance(observed, list) and isinstance(task, dict)
                    if observed:
                        record = observed[-1]
                        assert isinstance(record, dict) and isinstance(record["result"], dict)
                        output = {"kind": "answer", "output": {
                            "accepted": record["result"]["status"] == "Verified",
                        }}
                    else:
                        output = {"kind": "tool", "tool_id": "query_action",
                                  "arguments": {"action_id": task["start.action_id"]}}
                elif isinstance(proposal_input, dict) and proposal_input.get("workflow_operation"):
                    user_input = proposal_input["user"]
                    assert isinstance(user_input, str)
                    terms = user_input.split()
                    if proposal_input["workflow_operation"] == "question-classifier":
                        output = {"category": terms[0]} if terms else {}
                    elif proposal_input["workflow_operation"] == "parameter-extractor":
                        output = {"store_id": terms[1]} if len(terms) > 1 else {}
                        if len(terms) > 2 and terms[2].isascii() and terms[2].isdecimal():
                            output["quantity"] = int(terms[2])
                reply = ProviderReply.model_validate({
                    "call_id": invocation.call_id, "model_version": invocation.model_version,
                    "provider_request_id": (
                        "SIMULATED-" + str(invocation.call_id) if completed else None
                    ),
                    "status": "Completed" if completed else "NotSent",
                    "output": output if completed else None,
                    "native_usage": [NativeMeasurement.model_validate({
                        "source_field": "request_count", "native_unit": "request",
                        "quantity": "1", "state": "Known", "category": "REQUEST",
                        "accounting_role": "INDEPENDENT", "included_in": [], "reason": None,
                        "evidence_ref": str(evidence_ref),
                    }).model_dump(mode="json")] if known else [],
                    "input_units": None, "output_units": None,
                    "usage_state": "Known" if known else "Unknown",
                    "raw_usage": (
                        {"request_count": "1", "mode": "SIMULATED"} if known
                        else {"mode": "SIMULATED"}
                    ),
                    "source_key": "SIMULATED-" + str(invocation.call_id),
                    "evidence_ref": evidence_ref,
                })
                write_private(path, json.dumps({
                    "request_digest": digest, "reply": reply.model_dump(mode="json")
                }).encode())
            if outcome == "HoldResponse":
                provider_response_release.wait(8)
            if outcome == "ResponseLost":
                raise HTTPException(503, "SIMULATED发送响应不可用")
            return reply

        @app.get("/__simulation/provider/calls/{call_id}", include_in_schema=False)
        def simulated_provider_query(
            call_id: UUID,
            authorization: Annotated[str, Header()],
            idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
        ) -> ProviderReply:
            require_provider(authorization)
            if idempotency_key != str(call_id):
                raise HTTPException(409, "原SIMULATED模型调用标识不一致")
            with provider_lock:
                path = provider_directory / (str(call_id) + ".json")
                if not path.is_file():
                    raise HTTPException(404, "原SIMULATED模型调用不存在")
                reply = ProviderReply.model_validate(json.loads(read_private(path))["reply"])
                queries = provider_directory / (str(call_id) + ".queries")
                count = int(read_private(queries)) if queries.is_file() else 0
                write_private(queries, str(count + 1).encode())
                return reply

        preview_passwords: dict[str, str] = {}
        preview_subjects: dict[str, str] = {}
        admin_rbac_holder: list[AdminRbacService] = []
        preview_resource_actions: dict[UUID, set[str]] = {}
        install_simulated_authorization(
            app,
            environment,
            (preview_passwords, preview_subjects) if settings.preview_accounts else None,
            dynamic_verifier=(
                (
                    lambda username, pw: (
                        admin_rbac_holder[0].verify_dynamic_login(username, pw)
                        if admin_rbac_holder
                        else (None, None)
                    )
                )
                if settings.preview_accounts
                else None
            ),
        )

        if not isinstance(environment.store, PostgresIdentityStore):
            raise TypeError("正式组合需要当前PostgreSQL身份存储")
        identity_store = environment.store
        policy_validity = timedelta(seconds=settings.policy_validity_seconds)
        policy_expiry = datetime.now(UTC) + policy_validity
        if checkpoint is None:
            original_identity = environment.identity
            environment.identity = original_identity.model_copy(
                update={
                    "memberships": tuple(
                        membership.model_copy(update={"valid_until": policy_expiry})
                        for membership in original_identity.memberships
                    ),
                    "grants": tuple(
                        current_grant.model_copy(update={"valid_until": policy_expiry})
                        for current_grant in original_identity.grants
                    ),
                    "policy_version": str(int(original_identity.policy_version) + 1),
                }
            )
            identity_store.put_identity(environment.identity)
        else:
            now = datetime.now(UTC)
            original_identity = environment.identity
            need_membership_refresh = any(
                item.valid_until is not None and item.valid_until <= now
                for item in original_identity.memberships
            )
            need_grant_refresh = any(
                item.revoked_at is None and item.valid_until <= now
                for item in original_identity.grants
            )
            if need_membership_refresh or need_grant_refresh:
                environment.identity = original_identity.model_copy(
                    update={
                        "memberships": tuple(
                            item.model_copy(update={"valid_until": policy_expiry})
                            if item.valid_until is not None and item.valid_until <= now
                            else item
                            for item in original_identity.memberships
                        ),
                        "grants": tuple(
                            item.model_copy(update={"valid_until": policy_expiry})
                            if item.revoked_at is None and item.valid_until <= now
                            else item
                            for item in original_identity.grants
                        ),
                        "policy_version": str(int(original_identity.policy_version) + 1),
                    }
                )
                identity_store.put_identity(environment.identity)
        (membership,) = environment.identity.memberships
        organization_id = membership.organization_id
        environment_id = environment.identity.environment_id
        model_references = (
            checkpoint.model_references if checkpoint is not None
            else SimulatedModelReferences.model_validate(
                {name: uuid4() for name in SimulatedModelReferences.model_fields}
            )
        )
        model_definition = simulated_model_draft(
            environment.identity.principal.principal_id, model_references
        )
        if checkpoint is not None and (
            checkpoint.environment_id != environment_id
            or checkpoint.organization_id != organization_id
        ):
            raise ValueError("恢复材料与当前组织范围不一致")
        saved_browser = (
            json.loads(read_private(private / "browser-session.json"))
            if checkpoint is not None else None
        )
        control_secret = SecretStr(
            saved_browser["control_secret"] if saved_browser is not None
            else secrets.token_urlsafe(32)
        )
        current_run: dict[str, UUID] = dict(checkpoint.current_run) if checkpoint else {}
        current_model: dict[str, UUID] = dict(checkpoint.current_model) if checkpoint else {}
        cursor_keys = restore_cursor_keys(
            checkpoint.cursor_keys if checkpoint is not None else None
        )

        def cursor_codec(consumer: CursorConsumer) -> CursorCodec:
            return CursorCodec(cursor_keys[consumer], 3600)

        wire_authenticated: ContextVar[AuthenticatedIdentity | None] = ContextVar(
            "wire_authenticated", default=None
        )
        worker_authenticated: ContextVar[AuthenticatedIdentity | None] = ContextVar(
            "notification_worker_authenticated", default=None
        )
        worker_identity_lock = RLock()
        worker_grant = ResourceGrant(
            environment_id=environment_id, organization_id=organization_id,
            resource_id=organization_id, action="notification.consume",
            purpose=create_request.purpose, grant_id=uuid4(), approval_ref=uuid4(),
            valid_from=datetime.now(UTC) - timedelta(minutes=1),
            valid_until=policy_expiry, revoked_at=None,
        )
        worker_record = environment.identity.model_copy(update={
            "subject": "simulation-notification-consumer",
            "principal": PrincipalView(
                principal_id=uuid4(), kind=Kind.SERVICE,
                display_name="SIMULATED通知消费服务", status="Active",
            ),
            "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
            "grants": (worker_grant, worker_grant.model_copy(update={
                "action": "notification.deliver", "grant_id": uuid4(), "approval_ref": uuid4(),
            })),
            "service_ownership": ServiceOwnership(
                organization_id=organization_id, department_id=uuid4(),
                responsible_employee_id=environment.identity.principal.principal_id,
                cost_center_id=uuid4(), budget_scope_id=uuid4(), purpose=create_request.purpose,
                valid_from=datetime.now(UTC) - timedelta(minutes=1), valid_until=policy_expiry,
                approval_ref=uuid4(),
            ),
            "delegations": (),
        })
        if checkpoint is None:
            identity_store.put_identity(worker_record)
        else:
            restored_worker = identity_store.read_identity(
                environment.settings.issuer, checkpoint.worker_subject
            )
            if (
                restored_worker is None
                or restored_worker.principal.principal_id != checkpoint.worker_principal_id
                or restored_worker.principal.kind != Kind.SERVICE
                or not restored_worker.enabled
            ):
                raise ValueError("原通知服务主体不可使用")
            worker_record = restored_worker
        if settings.evaluation_worker_subject is not None:
            evaluation_record = identity_store.read_identity(
                environment.settings.issuer, settings.evaluation_worker_subject,
            )
            preview_evaluation_id = uuid5(organization_id, settings.evaluation_worker_subject)
            if checkpoint is None or (enable_preview_evaluation and evaluation_record is None):
                if evaluation_record is not None:
                    raise ValueError("评估服务账号已被其他身份使用")
                ownership = worker_record.service_ownership
                if ownership is None:
                    raise ValueError("评估服务缺少当前环境的责任归属")
                identity_store.put_identity(worker_record.model_copy(update={
                    "subject": settings.evaluation_worker_subject,
                    "principal": PrincipalView(
                        principal_id=(
                            preview_evaluation_id if enable_preview_evaluation else uuid4()
                        ),
                        kind=Kind.SERVICE,
                        display_name="SIMULATED质量评估服务", status="Active",
                    ),
                    "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
                    "service_ownership": ownership.model_copy(update={"approval_ref": uuid4()}),
                    "grants": (),
                    "delegations": (),
                }))
            elif (evaluation_record is None or evaluation_record.principal.kind is not Kind.SERVICE
                  or (enable_preview_evaluation
                      and evaluation_record.principal.principal_id != preview_evaluation_id)
                  or not evaluation_record.enabled):
                raise ValueError("原评估服务身份不可使用")
        if settings.ontology_dispatch_worker_subject is not None:
            dispatch_record = identity_store.read_identity(
                environment.settings.issuer, settings.ontology_dispatch_worker_subject,
            )
            dispatch_worker_id = uuid5(
                organization_id, settings.ontology_dispatch_worker_subject,
            )
            if checkpoint is None and dispatch_record is None:
                ownership = worker_record.service_ownership
                if ownership is None:
                    raise ValueError("写回服务缺少当前环境的责任归属")
                identity_store.put_identity(worker_record.model_copy(update={
                    "subject": settings.ontology_dispatch_worker_subject,
                    "principal": PrincipalView(
                        principal_id=dispatch_worker_id, kind=Kind.SERVICE,
                        display_name="SIMULATED本体动作写回服务", status="Active",
                    ),
                    "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
                    "service_ownership": ownership.model_copy(update={"approval_ref": uuid4()}),
                    "grants": (
                        ResourceGrant(
                            environment_id=environment_id,
                            organization_id=organization_id,
                            resource_id=organization_id,
                            action="ontology.dispatch",
                            purpose=create_request.purpose,
                            grant_id=uuid4(),
                            approval_ref=uuid4(),
                            valid_from=datetime.now(UTC) - timedelta(minutes=1),
                            valid_until=policy_expiry,
                            revoked_at=None,
                        ),
                    ),
                    "delegations": (),
                }))
            elif (
                dispatch_record is None
                or dispatch_record.principal.kind is not Kind.SERVICE
                or not dispatch_record.enabled
            ):
                raise ValueError("原本体写回服务身份不可使用")
        worker_token: SecretStr | None = None
        worker_renew_at = datetime.min.replace(tzinfo=UTC)
        worker_token_generation = 0

        def authenticate_worker() -> AuthenticatedIdentity:
            nonlocal worker_token, worker_renew_at, worker_token_generation
            now = datetime.now(UTC)
            if worker_token is None or now >= worker_renew_at:
                expires = now + timedelta(seconds=settings.worker_token_lifetime_seconds)
                worker_token = SecretStr(environment.token(
                    sub=worker_record.subject, exp=expires.timestamp(),
                ))
                worker_renew_at = now + timedelta(
                    seconds=settings.worker_token_lifetime_seconds / 2
                )
                worker_token_generation += 1
            return identity.authenticate_service_token(worker_token)

        def ensure_grants(resource_id: UUID, actions: tuple[str, ...]) -> None:
            record = environment.store.read_identity(
                environment.identity.issuer, environment.identity.subject
            )
            if record is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "模拟员工身份不可读取")
            current_actions = {
                item.action for item in record.grants
                if item.resource_id == resource_id and item.revoked_at is None
            }
            new_actions = tuple(
                action for action in dict.fromkeys(actions) if action not in current_actions
            )
            for action in actions:
                preview_resource_actions.setdefault(resource_id, set()).add(action)
            if not new_actions:
                return
            current = datetime.now(UTC)
            resource_grants = tuple(
                ResourceGrant(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=resource_id,
                    action=action,
                    purpose=create_request.purpose,
                    grant_id=uuid4(),
                    approval_ref=uuid4(),
                    valid_from=current - timedelta(minutes=1),
                    valid_until=current + policy_validity,
                    revoked_at=None,
                )
                for action in new_actions
            )
            updated = record.model_copy(
                update={
                    "grants": (*record.grants, *resource_grants),
                    "policy_version": str(int(record.policy_version) + len(resource_grants)),
                }
            )
            environment.store.put_identity(updated)
            environment.identity = updated

        def ensure_grant(resource_id: UUID, action: str) -> None:
            ensure_grants(resource_id, (action,))

        def grant(resource_id: UUID, action: str) -> None:
            if checkpoint is not None:
                return
            ensure_grant(resource_id, action)

        def grant_organization_actions(*actions: str) -> None:
            if checkpoint is None:
                ensure_grants(organization_id, actions)

        def authenticate_request(request: Request) -> AuthenticatedIdentity:
            scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
            credentials = (
                HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
            )
            return identity.authenticate(request, credentials)

        def authorize(request: Request, resource_id: UUID, action: str) -> TrustedExecutionContext:
            authenticated = authenticate_request(request)
            wire_authenticated.set(authenticated)
            return identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=resource_id,
                    action=action,
                    purpose=create_request.purpose,
                ),
            )

        def current_session_scope(authenticated: AuthenticatedIdentity) -> SessionScope | None:
            if authenticated.session_digest is None:
                identity.read_current(authenticated, include_grants=False)
                return None
            with identity_store.transaction() as connection:
                selected = identity_store.read_scope_in_transaction(
                    connection, authenticated.session_digest,
                )
                now = datetime.now(UTC)
                record = identity.validate_current(
                    authenticated,
                    lambda issuer, subject: identity_store.read_identity_in_transaction(
                        connection, issuer, subject, restricted_locks=True,
                        include_grants=selected is not None,
                        scope_grant_at=(selected, now) if selected is not None else None,
                    ),
                    lambda issuer, token: identity_store.is_token_revoked_in_transaction(
                        connection, issuer, token,
                    ),
                    lambda digest: identity_store.read_session_in_transaction(
                        connection, digest, restricted_locks=True,
                    ),
                )
                return selected if scope_is_current(selected, record, now) else None

        def runtime_access_request(
            authenticated: AuthenticatedIdentity, resource_id: UUID, action: str,
        ) -> AccessRequest:
            selected = (current_session_scope(authenticated)
                        if authenticated.transport == "SESSION" else None)
            bounds = (environment_id, organization_id, create_request.purpose)
            if selected is not None:
                bounds = (selected.environment_id, selected.organization_id, selected.purpose)
            environment, organization, purpose = bounds
            return AccessRequest(
                environment_id=environment, organization_id=organization,
                resource_id=resource_id, action=action, purpose=purpose,
            )

        def authorize_runtime(
            request: Request, resource_id: UUID, action: str,
        ) -> TrustedExecutionContext:
            authenticated = authenticate_request(request)
            wire_authenticated.set(authenticated)
            return identity.authorize(
                authenticated, runtime_access_request(authenticated, resource_id, action),
            )

        def listing(request: Request) -> tuple[TrustedExecutionContext | None, list[UUID]]:
            authenticated = authenticate_request(request)
            access = runtime_access_request(authenticated, organization_id, "run.read")
            current = identity.read_current(authenticated)
            current_time = datetime.now(UTC)
            run_ids = [
                item.resource_id
                for item in current.grants
                if (
                    item.organization_id == access.organization_id
                    and item.environment_id == access.environment_id
                    and item.action == access.action
                    and item.purpose == access.purpose
                    and item.revoked_at is None
                    and item.valid_from <= current_time < item.valid_until
                )
            ]
            if not run_ids:
                return None, []
            wire_authenticated.set(authenticated)
            context = identity.authorize(
                authenticated, access.model_copy(update={"resource_id": run_ids[0]}),
            )
            return context, run_ids

        runtime_cursor = cursor_codec(CursorConsumer.RUNTIME)
        model_engine = create_engine(
            service.engine.url.set(username="senly_fr07_gateway"), hide_parameters=True
        )
        with model_engine.connect() as connection:
            role = connection.execute(
                text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one()
            if role.rolsuper or role.rolbypassrls:
                raise PermissionError("模型管理需要受限PostgreSQL身份")
        schema_root = Path(__file__).resolve().parents[1] / "design/lld"
        documents = {
            path.name: json.loads(path.read_text())
            for path in schema_root.glob("*.schema.json")
            if path.name != "sample.schema.json"
        }
        model_schemas = SchemaRegistry(
            documents["capabilities.schema.json"],
            [
                *(
                    document
                    for name, document in documents.items()
                    if name != "capabilities.schema.json"
                ),
                PARSE_INPUT_SCHEMA,
                MODEL_EXPORT_INPUT_SCHEMA,
                VERIFICATION_INPUT_DEFINITION,
            ],
        )

        def model_listing(
            request: Request,
        ) -> tuple[TrustedExecutionContext | None, list[UUID], str | None]:
            scheme, token = get_authorization_scheme_param(request.headers.get("Authorization"))
            credentials = (
                HTTPAuthorizationCredentials(scheme=scheme, credentials=token) if token else None
            )
            authenticated = identity.authenticate(request, credentials)
            current = identity.read_current(authenticated)
            selected = (identity_store.read_scope(authenticated.session_digest)
                        if authenticated.session_digest is not None else None)
            if not scope_is_current(selected, current, datetime.now(UTC)):
                selected = None
            scope_version = None
            if selected is not None:
                if (
                    selected.environment_id,
                    selected.organization_id,
                    selected.purpose,
                ) != (environment_id, organization_id, create_request.purpose):
                    raise IdentityFailure(403, "MODEL_SCOPE_DENIED", "模型目录超出当前会话范围")
                scope_version = selected.scope_version
            request.state.model_scope_version = scope_version
            now = datetime.now(UTC)
            models = [
                item.resource_id
                for item in current.grants
                if item.environment_id == environment_id
                and item.organization_id == organization_id
                and item.action == "model.read"
                and item.purpose == create_request.purpose
                and item.revoked_at is None
                and item.valid_from <= now < item.valid_until
            ]
            context = authorize(request, models[0], "model.read") if models else None
            request.state.model_list_context = context
            return context, models, scope_version

        def model_collection_authority(request: Request, action: str) -> TrustedExecutionContext:
            context = authorize(request, organization_id, action)
            request.state.model_command_context = context
            return context

        def model_revalidate(
            request: Request, connection: Connection, model_ids: list[UUID], action: str
        ) -> list[UUID]:
            authenticated = request.state.senly_authenticated_identity
            if not isinstance(authenticated, AuthenticatedIdentity):
                raise TypeError("模型读取缺少实际认证对象")
            context = (
                request.state.model_command_context
                if action == "model.export"
                else request.state.model_list_context
            )
            if not isinstance(context, TrustedExecutionContext):
                raise TypeError("模型读取缺少可信授权上下文")
            require_current_authorization(
                connection,
                identity_store,
                identity,
                context,
                context.resource_id,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )
            if authenticated.session_digest is not None:
                selected = identity_store.read_scope_in_transaction(
                    connection, authenticated.session_digest
                )
                current_version = None if selected is None else selected.scope_version
                if current_version != request.state.model_scope_version:
                    raise IdentityFailure(409, "MODEL_SCOPE_CHANGED", "模型读取的会话范围已经变化")
                if selected is not None and (
                    selected.environment_id,
                    selected.organization_id,
                    selected.purpose,
                    selected.policy_version,
                ) != (
                    context.environment_id,
                    context.organization_id,
                    context.purpose,
                    context.policy_version,
                ):
                    raise IdentityFailure(403, "MODEL_SCOPE_DENIED", "模型读取超出当前会话范围")
            current = identity.validate_current(
                authenticated,
                lambda issuer, subject: identity_store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True
                ),
                lambda issuer, token: identity_store.is_token_revoked_in_transaction(
                    connection, issuer, token
                ),
                lambda digest: identity_store.read_session_in_transaction(
                    connection, digest, restricted_locks=True
                ),
            )
            for model_id in sorted(set(model_ids)):
                identity.authorize_record(
                    current,
                    AccessRequest(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        resource_id=model_id,
                        action="model.read",
                        purpose=context.purpose,
                        delegation_id=context.delegation_id,
                    ),
                    lambda issuer, subject: identity_store.read_identity_in_transaction(
                        connection, issuer, subject, restricted_locks=True
                    ),
                )
            return model_ids

        model_export_application_id, model_export_manifest_id = (
            (checkpoint.model_export_application_id, checkpoint.model_export_manifest_id)
            if checkpoint else (uuid4(), uuid4())
        )
        model_results = ResultStore(
            model_schemas.for_resource("urn:senly:lld:shared:1.0.0"),
            {
                reference: version
                for reference, version in configured.results.schema_versions.items()
                if reference != "urn:senly:simulation:human-answer:1.0.0"
            } | {MODEL_EXPORT_RESULT_REF: "1.0.0", VERIFICATION_RESULT_SCHEMA: "1.0.0"},
        )
        model_manifest = simulated_export_manifest(
            model_export_application_id, model_export_manifest_id, model_results
        )
        model_runs = RunService(
            StreamStore(model_engine, model_results, timedelta(hours=1)),
            model_manifest, mode="SIMULATED",
        )
        model_registry = ModelRegistry(
            model_engine, model_runs, results=model_results,
            export_application_id=model_export_application_id,
            export_manifest_id=model_export_manifest_id,
            export_queue=MODEL_EXPORT_QUEUE, export_node_key=MODEL_EXPORT_NODE_KEY,
            audit=AuditStore(model_schemas),
        )

        def model_worker_revalidate(connection: Connection, authority: Any) -> list[UUID]:
            model_registry.set_scope(
                connection, authority.environment_id, authority.organization_id
            )
            proof = ModelExportAuthorityStore().read(
                connection, authority.environment_id, authority.organization_id, authority.export_id
            )
            if proof is None:
                raise PermissionError("模型导出缺少原身份依据")
            return revalidate_export_authority(connection, identity_store, identity, proof)

        model_export_worker = ModelExportWorker(
            runtime_engine,
            RunService(
                StreamStore(runtime_engine, model_results, timedelta(hours=1)),
                model_manifest, mode="SIMULATED",
            ),
            model_results, model_registry, model_worker_revalidate,
        )

        def model_source_scope(request: Request) -> SessionScope | None:
            authenticated = trusted_request_identity(request)
            if authenticated.transport != "SESSION":
                return None
            return current_session_scope(authenticated)

        def model_source_guard(
            request: Request, connection: Connection, model_ids: list[UUID], action: str
        ) -> list[UUID]:
            model_listing(request)
            if action == "model.read":
                if not model_ids:
                    return []
            return model_revalidate(request, connection, model_ids, action)

        def runtime_direct_decision(
            request: Request, resource_id: UUID, action: str
        ) -> TrustedExecutionContext | IdentityFailure:
            authenticated = authenticate_request(request)
            access = runtime_access_request(authenticated, resource_id, action)
            def read_grant(issuer: str, subject: str) -> IdentityRecord | None:
                return identity_store.read_identity(issuer, subject, grant_for=access)
            record = identity.validate_current(
                authenticated, read_grant, identity_store.is_token_revoked,
                identity_store.read_session,
            )
            return identity.check_authorization(record, access, read_grant)

        model_run_authority = ModelExportRunAuthority(
            runtime_engine, model_registry, identity, model_source_scope,
            model_collection_authority, model_source_guard,
        )
        install_model_registry(
            app,
            model_registry,
            model_schemas,
            authorize,
            model_collection_authority,
            cursor_codec(CursorConsumer.MODEL_DIRECTORY),
            model_listing,
            model_revalidate,
        )
        grant(organization_id, "model.create")
        grant(organization_id, "model.export")
        identity_schemas = model_schemas.for_resource("urn:senly:lld:identity:1.0.0")
        catalog = ResourceApi.model_validate_json(
            (
                schema_root.parents[1] / "services/platform/openapi/identity.resources.json"
            ).read_bytes()
        )
        directory = IdentityDirectory(identity_store, identity, identity_schemas, catalog)
        case_engine = create_engine(
            service.engine.url.set(username="senly_fr30_cases"), hide_parameters=True
        )

        def case_authorize(
            request: Request,
            resource_id: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            authenticated = identity.authenticate(request, credentials)
            wire_authenticated.set(authenticated)
            context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=resource_id,
                    action=action,
                    purpose=create_request.purpose,
                ),
            )
            return authenticated, context

        case_reader = CaseReader(case_engine, environment.store, identity, identity_schemas)
        install_case_reads(app, case_reader, case_authorize)
        case_catalog = ResourceApi.model_validate_json(
            (schema_root.parents[1] / "services/platform/openapi/cases.resources.json").read_bytes()
        )

        def case_collection_authorize(
            request: Request, action: str, credentials: HTTPAuthorizationCredentials | None
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            return case_authorize(request, organization_id, action, credentials)

        install_case_lists(
            app,
            CaseLists(
                case_reader, case_catalog, cursor_codec(CursorConsumer.CASE_LISTS)
            ),
            case_collection_authorize,
        )
        for action in ("case.read", "work_item.read", "handoff.read"):
            grant(organization_id, action)

        def current_scope(request: Request) -> SessionScope:
            if request.headers.get("Authorization"):
                raise IdentityFailure(
                    403, "SESSION_SCOPE_REQUIRED", "管理入口需要当前服务端会话范围"
                )
            scope = current_session_scope(identity.authenticate(request, None))
            if scope is None:
                raise IdentityFailure(
                    403, "SESSION_SCOPE_REQUIRED", "管理入口需要当前组织与岗位选择"
                )
            return scope

        def preview_governance_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            if not settings.preview_accounts or credentials is not None:
                target = organization_id if resource.int == 0 else resource
                return case_authorize(request, target, action, credentials)
            scope = current_scope(request)
            if (
                scope.environment_id != environment_id
                or scope.organization_id != organization_id
                or scope.purpose != create_request.purpose
            ):
                raise IdentityFailure(403, "SCOPE_DENIED", "当前会话范围不允许访问该治理业务")
            authenticated, context = case_authorize(request, organization_id, action, credentials)
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                identity.verify_cookie_write(request, authenticated)
            return authenticated, context

        def management_authorize(
            request: Request, resource: UUID, action: str
        ) -> TrustedExecutionContext:
            scope = current_scope(request)
            authenticated = identity.authenticate(request, None)
            wire_authenticated.set(authenticated)
            return identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=scope.environment_id,
                    organization_id=scope.organization_id,
                    resource_id=resource,
                    action=action,
                    purpose=scope.purpose,
                ),
            )

        def management_collection(request: Request, action: str) -> TrustedExecutionContext:
            return management_authorize(request, current_scope(request).organization_id, action)

        install_identity_directory(
            app,
            directory,
            management_authorize,
            management_collection,
            cursor_codec(CursorConsumer.IDENTITY_DIRECTORY),
            current_scope,
        )
        now = datetime.now(UTC)
        audit_policy = checkpoint.audit_policy if checkpoint is not None else RetentionPolicy(
            environment_id=environment_id,
            organization_id=organization_id,
            retention_policy_id=uuid4(),
            source_ref="urn:senly:simulation:joint:audit-retention:1",
            valid_from=now - timedelta(minutes=1),
            valid_until=now + policy_validity,
        )
        policies = SimulatedRetentionPolicySource((audit_policy,))
        notification_references = checkpoint.notification_references if checkpoint else {
            "allowed_event_policy_ref": uuid4(),
            "overdue_policy_ref": uuid4(),
            "handoff_policy_ref": uuid4(),
            "channel_exception_policy_ref": uuid4(),
        }
        notification_policy_data = (
            (
                "allowed_event_policy_ref", "ALLOWED_EVENT",
                {"allowed_event_types": ["HUMAN_REQUIRED"]},
            ),
            ("overdue_policy_ref", "OVERDUE", {"enabled": False}),
            ("handoff_policy_ref", "HANDOFF", {"enabled": True}),
            ("channel_exception_policy_ref", "CHANNEL_EXCEPTION", {"enabled": False}),
        )
        notification_policies: dict[str, dict[str, Any]] = {}
        policy_engine = create_engine(configured.engine.url, hide_parameters=True)
        resources.callback(policy_engine.dispose)
        with policy_engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {"environment": str(environment_id), "organization": str(organization_id)},
            )
            for reference, kind, definition in notification_policy_data:
                if checkpoint is not None:
                    stored_policy = connection.execute(
                        text(
                            "SELECT kind,version,definition,environment_mode,source_ref,"
                            "valid_from,valid_until,revoked_at,created_by,created_at "
                            "FROM personal.notification_policy WHERE environment_id=:environment "
                            "AND organization_id=:organization AND policy_id=:policy"
                        ),
                        {"environment": environment_id, "organization": organization_id,
                         "policy": notification_references[reference]},
                    ).mappings().one()
                    if (
                        stored_policy["kind"] != kind or stored_policy["version"] != 1
                        or stored_policy["definition"] != definition
                        or stored_policy["environment_mode"] != "SIMULATED"
                        or not stored_policy["valid_from"] <= now < stored_policy["valid_until"]
                        or checkpoint.notification_policies[reference]["kind"] != kind
                        or checkpoint.notification_policies[reference]["version"] != 1
                        or checkpoint.notification_policies[reference]["definition"] != definition
                        or checkpoint.notification_policies[reference]["environment_mode"]
                        != "SIMULATED"
                        or checkpoint.notification_policies[reference]["source_ref"]
                        != stored_policy["source_ref"]
                        or checkpoint.notification_policies[reference]["created_by"]
                        != str(stored_policy["created_by"])
                        or stored_policy["revoked_at"] is not None
                        or datetime.fromisoformat(
                            checkpoint.notification_policies[reference]["valid_from"]
                        ) != stored_policy["valid_from"]
                        or datetime.fromisoformat(
                            checkpoint.notification_policies[reference]["valid_until"]
                        ) != stored_policy["valid_until"]
                        or datetime.fromisoformat(
                            checkpoint.notification_policies[reference]["created_at"]
                        ) != stored_policy["created_at"]
                    ):
                        raise ValueError("原通知政策不可使用")
                    notification_policies[reference] = checkpoint.notification_policies[reference]
                    continue
                connection.execute(
                    text(
                        "INSERT INTO personal.notification_policy "
                        "(environment_id,organization_id,policy_id,kind,version,definition,"
                        "source_ref,valid_from,valid_until,created_by,created_at,environment_mode) "
                        "VALUES (:environment,:organization,:policy,:kind,1,:definition,"
                        ":source,:start,:end,:actor,:now,'SIMULATED')"
                    ).bindparams(bindparam("definition", type_=JSONB)),
                    {
                        "environment": environment_id,
                        "organization": organization_id,
                        "policy": notification_references[reference],
                        "kind": kind,
                        "definition": definition,
                        "source": "urn:senly:simulation:notification-policy:" + kind,
                        "start": now - timedelta(minutes=1),
                        "end": now + policy_validity,
                        "actor": environment.identity.principal.principal_id,
                        "now": now,
                    },
                )
                notification_policies[reference] = {
                    "kind": kind, "version": 1, "definition": definition,
                    "environment_mode": "SIMULATED",
                    "source_ref": "urn:senly:simulation:notification-policy:" + kind,
                    "created_by": str(environment.identity.principal.principal_id),
                    "created_at": now.isoformat(),
                    "valid_from": (now - timedelta(minutes=1)).isoformat(),
                    "valid_until": (now + policy_validity).isoformat(),
                }
        if checkpoint is None:
            (settings.output / "notification-policies.json").write_text(
            json.dumps(
                {
                    "environment_mode": "SIMULATED",
                    "references": {
                        key: str(value) for key, value in notification_references.items()
                    },
                },
                indent=2,
            ) + "\n"
            )
        personal_engine = create_engine(
            service.engine.url.set(username="senly_personal_notification"), hide_parameters=True
        )
        resources.callback(personal_engine.dispose)
        with personal_engine.connect() as connection:
            role = connection.execute(
                text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one()
            if role.rolsuper or role.rolbypassrls:
                raise PermissionError("个人通知需要受限PostgreSQL身份")

        def notification_revalidate(
            connection: Connection, context: TrustedExecutionContext
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "通知操作需要可信登录身份")
            require_current_authorization(
                connection, identity_store, identity, context, context.resource_id, context.action,
                restricted_locks=True, authenticated_identity=authenticated,
            )

        def notification_source_revalidate(
            connection: Connection, context: TrustedExecutionContext, row: Mapping[Any, Any]
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "通知读取需要可信登录身份")
            notification_source_authorize(connection, context, row, authenticated)

        def notification_source_authorize(
            connection: Connection, context: TrustedExecutionContext,
            row: Mapping[Any, Any], authenticated: AuthenticatedIdentity,
        ) -> None:
            kind = row["source_kind"]
            target = row["source_run_id"] if kind in {"RUN", "WAIT"} else row["source_resource_id"]
            action = "run.read" if kind in {"RUN", "WAIT"} else "case.read"
            if not isinstance(target, UUID) or kind not in {"RUN", "WAIT", "CASE"}:
                raise ValueError("通知来源范围无效")
            source_context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    resource_id=target, action=action, purpose=context.purpose,
                ),
            )
            require_current_authorization(
                connection, identity_store, identity, source_context, target, action,
                restricted_locks=True, authenticated_identity=authenticated,
            )
            if kind == "WAIT":
                statement = (
                    "SELECT 1 FROM runtime.wait WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run AND wait_id=:resource"
                )
            elif kind == "RUN":
                statement = (
                    "SELECT 1 FROM runtime.run WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run"
                )
            else:
                statement = (
                    "SELECT 1 FROM cases.business_case WHERE environment_id=:environment "
                    "AND organization_id=:organization AND case_id=:resource"
                )
            found = connection.scalar(
                text(statement),
                {
                    "environment": context.environment_id, "organization": context.organization_id,
                    "run": row["source_run_id"], "resource": row["source_resource_id"],
                },
            )
            if found is None:
                raise IdentityFailure(404, "NOTIFICATION_SOURCE_UNAVAILABLE", "通知原来源不可读取")

        def notification_resource_revalidate(
            connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "通知读取需要可信登录身份")
            resource_context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=resource, action=action, purpose=context.purpose,
                ),
            )
            require_current_authorization(
                connection, identity_store, identity, resource_context, resource, action,
                restricted_locks=True, authenticated_identity=authenticated,
            )

        notification_service = NotificationService(
            personal_engine, AuditStore(identity_schemas), policies,
            SimulatedNotificationPolicyVerifier(personal_engine), notification_revalidate,
            notification_source_revalidate, notification_resource_revalidate,
            NotificationRecipientAuthority(identity_store, identity),
            cursor_codec(CursorConsumer.NOTIFICATIONS),
        )

        def notification_worker_revalidate(
            connection: Connection, context: TrustedExecutionContext
        ) -> None:
            authenticated = worker_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "通知消费需要可信服务身份")
            require_current_authorization(
                connection, identity_store, identity, context, context.resource_id, context.action,
                restricted_locks=True, authenticated_identity=authenticated,
            )

        def notification_worker_source_revalidate(
            connection: Connection, context: TrustedExecutionContext, row: Mapping[Any, Any]
        ) -> None:
            authenticated = worker_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "通知消费需要可信服务身份")
            notification_source_authorize(connection, context, row, authenticated)

        notification_worker_service = NotificationService(
            personal_engine, AuditStore(identity_schemas), policies,
            SimulatedNotificationPolicyVerifier(personal_engine), notification_worker_revalidate,
            notification_worker_source_revalidate, notification_resource_revalidate,
            NotificationRecipientAuthority(identity_store, identity),
            cursor_codec(CursorConsumer.NOTIFICATION_WORKER),
        )
        def bind_delivery(authenticated: AuthenticatedIdentity, action: Callable[[], Any]) -> Any:
            marker = wire_authenticated.set(authenticated)
            try:
                return action()
            finally:
                wire_authenticated.reset(marker)

        grant(organization_id, "notification.create")
        grant(organization_id, "notification.consume")
        grant(organization_id, "notification.acknowledge")
        grant(organization_id, "notification.read_receipts")
        install_organizations(
            app,
            OrganizationService(directory, AuditStore(identity_schemas), policies),
            management_collection,
            current_scope,
            management_authorize,
            verification=PostgresVerificationSource(identity_store.engine, "SIMULATED"),
        )
        export_engine = create_engine(
            identity_store.engine.url.set(username="senly_identity_export"), hide_parameters=True
        )
        resources.callback(export_engine.dispose)
        with export_engine.connect() as connection:
            export_role = connection.execute(
                text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
            ).one()
            if export_role.rolsuper or export_role.rolbypassrls:
                raise PermissionError("身份导出需要受限PostgreSQL身份")
        export_registry = SchemaRegistry(
            documents["shared.schema.json"],
            [document for name, document in documents.items() if name != "shared.schema.json"]
            + [EXPORT_INPUT_SCHEMA, NOTIFICATION_EXPORT_INPUT_SCHEMA],
        )
        export_results = ResultStore(
            export_registry,
            {
                "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
                "urn:senly:lld:shared:1.0.0#/$defs/MessageContent": "1.0.0",
                "urn:senly:lld:shared:1.0.0#/$defs/MessageResult": "1.0.0",
                "urn:senly:lld:tools:1.0.0#/$defs/ActionResult": "1.0.0",
                EXPORT_RESULT_SCHEMA_REF: "1.0.0",
            },
        )
        export_application_id, export_manifest_id = (
            (checkpoint.export_application_id, checkpoint.export_manifest_id)
            if checkpoint else (uuid4(), uuid4())
        )
        export_runs = RunService(
            StreamStore(export_engine, export_results, timedelta(hours=1)),
            simulated_identity_export_manifest(
                export_application_id, export_manifest_id, export_results
            ),
            mode="SIMULATED",
        )
        notification_results = ResultStore(
            export_registry,
            {**export_results.schema_versions, NOTIFICATION_RESULT_REF: "1.0.0"},
        )
        notification_application_id, notification_manifest_id = (
            (checkpoint.notification_application_id, checkpoint.notification_manifest_id)
            if checkpoint else (uuid4(), uuid4())
        )
        notification_runs = RunService(
            StreamStore(personal_engine, notification_results, timedelta(hours=1)),
            simulated_notification_manifest(
                notification_application_id, notification_manifest_id, notification_results
            ),
            mode="SIMULATED",
        )
        notification_worker = NotificationWorker(
            notification_runs, notification_worker_service,
            notification_application_id, notification_manifest_id,
        )
        notification_manual_worker = NotificationWorker(
            notification_runs, notification_service,
            notification_application_id, notification_manifest_id,
        )
        delivery_results = ResultStore(
            export_registry, {**export_results.schema_versions, DELIVERY_RESULT_REF: "1.0.0"},
        )
        delivery_application_id, delivery_manifest_id = (
            (checkpoint.delivery_application_id, checkpoint.delivery_manifest_id)
            if checkpoint else (uuid4(), uuid4())
        )
        delivery_runs = RunService(
            StreamStore(personal_engine, delivery_results, timedelta(hours=1)),
            simulated_workbench_manifest(
                delivery_application_id, delivery_manifest_id, delivery_results
            ),
            mode="SIMULATED",
        )

        def delivery_sender_revalidate(
            connection: Connection, context: TrustedExecutionContext,
            authenticated: AuthenticatedIdentity,
        ) -> None:
            require_current_authorization(
                connection, identity_store, identity, context, context.resource_id, context.action,
                restricted_locks=True, authenticated_identity=authenticated,
            )

        def delivery_ack_authorize(
            connection: Connection, authenticated: AuthenticatedIdentity,
            context: TrustedExecutionContext,
        ) -> TrustedExecutionContext | None:
            def current_record(issuer: str, subject: str) -> IdentityRecord | None:
                return identity_store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True
                )

            record = identity.validate_current(
                authenticated, current_record,
                lambda issuer, token: identity_store.is_token_revoked_in_transaction(
                    connection, issuer, token
                ),
                lambda digest: identity_store.read_session_in_transaction(
                    connection, digest, restricted_locks=True
                ),
            )
            decision = identity.check_authorization(record, AccessRequest(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=context.organization_id, action="notification.acknowledge",
                purpose=context.purpose,
            ), current_record)
            return None if isinstance(decision, IdentityFailure) else decision

        def resume_delivery_session(
            digest: str, scope: SessionScope
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            authenticated = identity.authenticate_session_reference(SecretStr(digest))
            context = identity.authorize(authenticated, AccessRequest(
                environment_id=scope.environment_id, organization_id=scope.organization_id,
                resource_id=scope.organization_id, action="notification.read",
                purpose=scope.purpose,
            ))
            return authenticated, context

        deliveries = WorkbenchDeliveries(
            notification_service, delivery_runs, delivery_application_id, delivery_manifest_id,
            delivery_sender_revalidate, notification_source_authorize, delivery_ack_authorize,
        )
        install_notification_settings(
            app, notification_service, case_authorize, organization_id, deliveries, bind_delivery,
            current_scope,
        )
        notice_export_app = uuid5(notification_application_id, "notification-export")
        notice_export_manifest = uuid5(notice_export_app, "manifest-v1")
        notice_export_results = ResultStore(export_registry, {
            **export_results.schema_versions, NOTIFICATION_EXPORT_RESULT_REF: "1.0.0",
        })
        notice_export_runs = RunService(
            StreamStore(personal_engine, notice_export_results, timedelta(hours=1)),
            NotificationExportManifest(
                notice_export_app, notice_export_manifest, notice_export_results,
            ),
            mode="SIMULATED",
        )
        notice_exports = NotificationExports(
            notification_service, notice_export_runs, notice_export_app, notice_export_manifest,
        )
        install_notification_exports(app, notice_exports, case_authorize, organization_id)
        grant(organization_id, NOTIFICATION_EXPORT_ACTION)
        simulation_notification_leases: dict[UUID, JobLease] = {}
        identity_exports = IdentityDirectoryExport(
            directory, export_runs, export_application_id, export_manifest_id,
            AuditStore(identity_schemas), policies,
        )
        install_identity_exports(
            app, identity_exports, management_authorize, management_collection, current_scope
        )
        for export_action in (
            "organization.export", "identity_mapping.export", "workspace.export",
            "credential_reference.export",
        ):
            grant(organization_id, export_action)

        def work_item_authorize(
            request: Request, credentials: HTTPAuthorizationCredentials | None
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            return case_authorize(request, organization_id, "work_item.create", credentials)

        work_items = CaseWorkItems(case_reader, AuditStore(identity_schemas), policies)
        install_work_item_creation(app, work_items, work_item_authorize)
        work_item_receipts = WorkItemReceipts(work_items)
        install_work_item_receipts(app, work_item_receipts, case_authorize)

        def handoff_authorize(
            request: Request, credentials: HTTPAuthorizationCredentials | None
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            return case_authorize(request, organization_id, "handoff.create", credentials)

        handoff_created_ref: list[Callable[[TrustedExecutionContext, HandoffView], None]] = []
        handoffs = CaseHandoffs(
            case_reader,
            AuditStore(identity_schemas),
            policies,
            on_handoff_created=lambda ctx, view: (
                handoff_created_ref[0](ctx, view) if handoff_created_ref else None
            ),
        )
        install_handoff_creation(app, handoffs, handoff_authorize)
        install_handoff_receipts(app, HandoffReceipts(handoffs), case_authorize)
        case_audit = AuditStore(identity_schemas)
        workbench = CaseWorkbench(case_reader, case_audit, policies)
        work_item_completions = WorkItemCompletions(case_reader, case_audit, policies)
        install_case_api(
            app,
            workbench,
            work_item_completions,
            CaseNotificationCenter(
                case_reader,
                cursor_codec(CursorConsumer.CASE_NOTIFICATIONS),
                case_audit,
                policies,
            ),
            case_authorize,
            organization_id,
        )
        grant(organization_id, "work_item.create")
        grant(organization_id, "work_item.accept")
        grant(organization_id, "work_item.return")
        grant(organization_id, "work_item.complete")
        grant(organization_id, "handoff.create")
        grant(organization_id, "handoff.accept")
        grant(organization_id, "handoff.return")
        grant(organization_id, "notification.read")
        for action in (
            "case.create",
            "case.assign",
            "case.accept",
            "case.return",
            "case.decide",
            "case.dispose",
            "case.stage",
            "case.receive",
            "case.countersign",
            "case.update",
            "case.complete",
            "case.reopen",
        ):
            grant(organization_id, action)
        for resource in catalog.resources:
            grant(organization_id, resource.permission_prefix + ".read")
            if resource.create_schema is not None:
                grant(organization_id, resource.permission_prefix + ".create")
        for action in ("project.read", "project.create", "application.read", "application.create"):
            grant(organization_id, action)

        # 新增领域接线：knowledge、conversation、opportunities、assets 与 model 管理面
        knowledge_engine = create_engine(
            service.engine.url.set(username="senly_fr08_knowledge"), hide_parameters=True
        )
        conversation_engine = create_engine(
            service.engine.url.set(username="senly_fr01_conversation"), hide_parameters=True
        )
        opportunities_engine = create_engine(
            service.engine.url.set(username="senly_fr26_opportunities"), hide_parameters=True
        )
        assets_engine = create_engine(
            service.engine.url.set(username="senly_fr31_assets"), hide_parameters=True
        )
        catalog_engine = create_engine(
            service.engine.url.set(username="senly_fr11_catalog"), hide_parameters=True,
        )
        operations_engine = create_engine(
            service.engine.url.set(username="senly_fr02_operations"), hide_parameters=True
        )
        fulfillment_engine = create_engine(
            service.engine.url.set(username="senly_fr06_fulfillment"), hide_parameters=True
        )
        context_engine = create_engine(
            service.engine.url.set(username="senly_context"), hide_parameters=True
        )
        desktop_engine = create_engine(
            service.engine.url.set(username="senly_desktop"), hide_parameters=True
        )
        data_engine = create_engine(
            service.engine.url.set(username="senly_data"), hide_parameters=True
        )
        semantics_engine = create_engine(
            service.engine.url.set(username="senly_semantics"), hide_parameters=True
        )
        training_engine = create_engine(
            service.engine.url.set(username="senly_training"), hide_parameters=True
        )
        ontology_engine = create_engine(
            service.engine.url.set(username="senly_ontology"), hide_parameters=True
        )
        harness_engine = create_engine(
            service.engine.url.set(username="senly_harness"), hide_parameters=True,
        )
        plugins_engine = create_engine(
            service.engine.url.set(username="senly_plugins"), hide_parameters=True,
        )
        support_engine = create_engine(
            service.engine.url.set(username="senly_support"), hide_parameters=True
        )
        acceptance_engine = create_engine(
            service.engine.url.set(username="senly_acceptance"), hide_parameters=True
        )
        pharmacy_engine = create_engine(
            service.engine.url.set(username="senly_pharmacy"), hide_parameters=True
        )
        suppliers_engine = create_engine(
            service.engine.url.set(username="senly_suppliers"), hide_parameters=True
        )
        adoption_engine = create_engine(
            service.engine.url.set(username="senly_adoption"), hide_parameters=True
        )
        tooling_engine = create_engine(
            service.engine.url.set(username="senly_tooling"), hide_parameters=True
        )
        membership_engine = create_engine(
            service.engine.url.set(username="senly_membership"), hide_parameters=True
        )
        recall_engine = create_engine(
            service.engine.url.set(username="senly_recall"), hide_parameters=True
        )
        replenishment_engine = create_engine(
            service.engine.url.set(username="senly_replenishment"), hide_parameters=True
        )
        followup_engine = create_engine(
            service.engine.url.set(username="senly_followup"), hide_parameters=True
        )
        readiness_engine = create_engine(
            service.engine.url.set(username="senly_readiness"), hide_parameters=True
        )
        for domain_name, domain_engine in (
            ("knowledge", knowledge_engine),
            ("conversation", conversation_engine),
            ("opportunities", opportunities_engine),
            ("assets", assets_engine),
            ("catalog", catalog_engine),
            ("operations", operations_engine),
            ("fulfillment", fulfillment_engine),
            ("context", context_engine),
            ("desktop", desktop_engine),
            ("data", data_engine),
            ("semantics", semantics_engine),
            ("training", training_engine),
            ("ontology", ontology_engine),
            ("harness", harness_engine),
            ("plugins", plugins_engine),
            ("support", support_engine),
            ("acceptance", acceptance_engine),
            ("pharmacy", pharmacy_engine),
            ("suppliers", suppliers_engine),
            ("adoption", adoption_engine),
            ("tooling", tooling_engine),
            ("membership", membership_engine),
            ("recall", recall_engine),
            ("replenishment", replenishment_engine),
            ("followup", followup_engine),
            ("readiness", readiness_engine),
        ):
            resources.callback(domain_engine.dispose)
            with domain_engine.connect() as connection:
                domain_role = connection.execute(
                    text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
                ).one()
                if domain_role.rolsuper or domain_role.rolbypassrls:
                    raise PermissionError(domain_name + " 需要受限PostgreSQL身份")

        def template_authority(*args: object) -> TrustedExecutionContext:
            del args
            raise RuntimeError("领域服务模板授权回调不应在请求外被调用")

        full_knowledge_capabilities = frozenset(
            {
                "knowledge.read",
                "knowledge.write",
                "knowledge.review",
                "knowledge.publish",
                "knowledge.sensitive.read",
            }
        )

        def knowledge_permissions() -> frozenset[str]:
            authenticated = wire_authenticated.get()
            if authenticated is not None and (
                authenticated.principal_id != environment.identity.principal.principal_id
            ):
                if settings.preview_accounts:
                    return frozenset({"knowledge.read", "knowledge.write"})
                return frozenset({"knowledge.read"})
            return full_knowledge_capabilities

        def knowledge_authority(request: Request, action: str) -> TrustedExecutionContext:
            return authorize(request, organization_id, action)

        knowledge_service = KnowledgeService(
            knowledge_engine, template_authority, AuditStore(identity_schemas),
            knowledge_permissions,
        )
        install_knowledge(app, knowledge_service, knowledge_authority, runtime_cursor)

        def conversation_authority(
            request: Request, resource: UUID | None, action: str
        ) -> TrustedExecutionContext:
            del resource
            return authorize(request, organization_id, action)

        def grant_conversation_resources(
            principal_id: UUID, permissions: list[tuple[UUID, str]],
        ) -> None:
            with identity_store.transaction() as conn:
                record = identity_store.read_principal_in_transaction(
                    conn, environment_id, principal_id, restricted_locks=True,
                )
                if record is None:
                    raise LookupError("当前环境没有对应的会话发起人")
                existing = {(item.resource_id, item.action) for item in record.grants
                            if item.organization_id == organization_id
                            and item.purpose == create_request.purpose}
                missing = set(permissions) - existing
                if not missing:
                    return
                current_time = datetime.now(UTC)
                for resource_id, action in sorted(missing):
                    grant_item = ResourceGrant(
                        environment_id=environment_id, organization_id=organization_id,
                        resource_id=resource_id, action=action, purpose=create_request.purpose,
                        grant_id=uuid4(), approval_ref=uuid4(),
                        valid_from=current_time - timedelta(minutes=1),
                        valid_until=current_time + policy_validity, revoked_at=None,
                    )
                    conn.execute(insert(identity_store.grant).values(
                        **grant_item.model_dump(), principal_id=principal_id,
                    ))
                new_policy_version = int(record.policy_version) + 1
                conn.execute(
                    update(identity_store.principal)
                    .where(
                        identity_store.principal.c.environment_id == environment_id,
                        identity_store.principal.c.principal_id
                        == record.principal.principal_id,
                    )
                    .values(policy_version=new_policy_version)
                )
                conn.execute(
                    update(identity_store.scope)
                    .where(
                        identity_store.scope.c.environment_id == environment_id,
                        identity_store.scope.c.principal_id == record.principal.principal_id,
                    )
                    .values(policy_version=new_policy_version)
                )
                if principal_id == environment.identity.principal.principal_id:
                    refreshed = identity_store.read_identity_in_transaction(
                        conn, environment.identity.issuer, record.subject
                    )
                    if refreshed is not None:
                        environment.identity = refreshed

        enable_real_models = os.environ.get("SENLY_DEMO_ENABLE_REAL_MODELS") == "1"
        real_model_settings = (
            RealModelSettings.from_env()
            if (not settings.demo_data or enable_real_models)
            else None
        )
        if real_model_settings is None and enable_real_models:
            fallback_configs = load_default_test_model_configs(
                Path(__file__).resolve().parents[1],
                local_provider_url=f"http://127.0.0.1:{settings.port}/__simulation/provider/",
                simulation_models_only=False,
            )
            chosen_cfg = next(
                (
                    cfg
                    for cfg in fallback_configs
                    if cfg.protocol == "openai_chat" and cfg.capability == "LLM"
                ),
                None,
            )
            if chosen_cfg is not None:
                real_model_settings = RealModelSettings(
                    provider=chosen_cfg.provider,
                    base_url=HttpUrl(chosen_cfg.base_url),
                    model_name=chosen_cfg.model_name,
                    region=chosen_cfg.region,
                    api_key=chosen_cfg.api_key,
                )
        real_conversation_adapter: RealModelConversationAdapter | None = None
        if real_model_settings is not None:
            real_conversation_adapter = RealModelConversationAdapter(
                settings=real_model_settings,
                runtime_engine=service.engine,
                model_engine=model_engine,
                model_registry=model_registry,
                results=service.stream.results,
                verification_results=model_results,
                environment_id=environment_id,
                organization_id=organization_id,
                owner_id=environment.identity.principal.principal_id,
                approval_ref=uuid5(organization_id, "m1-real-model-approval"),
                tokenizer_cache=Path(os.environ["TIKTOKEN_CACHE_DIR"]),
                valid_from=audit_policy.valid_from,
                valid_until=audit_policy.valid_until,
                grant_run_resources=grant_conversation_resources,
                purpose=create_request.purpose,
            )
            resources.callback(real_conversation_adapter.dispose)

        install_conversation(
            app,
            ConversationService(
                conversation_engine,
                template_authority,
                AuditStore(identity_schemas),
                answer_generator=(
                    None
                    if real_conversation_adapter is None
                    else real_conversation_adapter.generate_answer
                ),
            ),
            conversation_authority,
        )

        def opportunities_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            del resource
            return preview_governance_authorize(request, organization_id, action, credentials)

        principal_display_names = {
            environment.identity.principal.principal_id: (
                environment.identity.principal.display_name
            ),
        }

        def opportunity_display_name(identity: AuthenticatedIdentity) -> str:
            return principal_display_names.get(identity.principal_id, str(identity.principal_id))

        readiness_service = install_readiness(
            app,
            engine=readiness_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=opportunities_authorize,
            principal_name=principal_display_names.get,
        )
        grant_organization_actions(
            "use_case.read",
            "use_case.create",
            "use_case.update",
            "use_case.review",
            "use_case.approve",
            "use_case.exit",
            "readiness.read",
            "readiness.create",
            "readiness.update",
            "readiness.review",
            "readiness.approve",
            "readiness.exit",
        )

        install_opportunities(
            app,
            engine=opportunities_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=opportunities_authorize,
            display_name=opportunity_display_name,
            principal_name=principal_display_names.get,
            readiness_reader=readiness_service.read_snapshot,
            readiness_match=(readiness_service.belongs_to_opportunity
                             if settings.preview_accounts else None),
            ensure_tables=False,
        )

        def assets_authorize(
            request: Request, resource: UUID, action: str
        ) -> TrustedExecutionContext:
            return authorize(request, resource, action)

        def assets_collection_authority(
            request: Request, action: str
        ) -> TrustedExecutionContext:
            return authorize(request, organization_id, action)

        def asset_transaction_authority(
            connection: Connection, context: TrustedExecutionContext, resource_id: UUID, action: str
        ) -> TrustedExecutionContext:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "资产操作需要可信身份")
            decision, record = authorize_transaction_resource(
                connection, identity_store, identity, context, resource_id, action,
                restricted_locks=True, authenticated_identity=authenticated,
                read_all_grants=False,
            )
            if (decision.initiator_id, decision.executor_id) != (
                context.initiator_id, context.executor_id
            ):
                raise PermissionError("资产授权与当前主体不一致")
            if authenticated.transport == "SESSION":
                if authenticated.session_digest is None:
                    raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "资产操作缺少会话")
                selected = identity_store.read_scope_in_transaction(
                    connection, authenticated.session_digest
                )
                if (
                    selected is None or not scope_is_current(selected, record, datetime.now(UTC))
                    or selected.organization_id != context.organization_id
                    or selected.environment_id != context.environment_id
                    or selected.purpose != context.purpose
                ):
                    raise PermissionError("资产操作需要当前有效会话范围")
            return decision

        def asset_http_transaction_authority(
            request: Request, connection: Connection, context: TrustedExecutionContext,
            resource_id: UUID, action: str,
        ) -> TrustedExecutionContext:
            if trusted_request_identity(request) != wire_authenticated.get():
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "资产事务身份不一致")
            return asset_transaction_authority(connection, context, resource_id, action)

        assets = AssetService(assets_engine, model_schemas, asset_transaction_authority)

        def role_grant_resource_reader(
            connection: Connection, context: TrustedExecutionContext,
            kind: AuthorizationResourceKind, resource_id: UUID,
        ) -> str:
            scope = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "resource": resource_id,
            }
            if kind == AuthorizationResourceKind.MODEL:
                asset_transaction_authority(connection, context, resource_id, "model.read")
                revision = connection.scalar(
                    text(
                        "SELECT revision FROM model_gateway.model_resource "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND model_id=:resource FOR SHARE"
                    ), scope,
                )
                if revision is None:
                    raise IdentityFailure(404, "MODEL_UNAVAILABLE", "当前范围没有该模型")
                return str(revision)
            if kind == AuthorizationResourceKind.ASSET_REVISION:
                asset_transaction_authority(connection, context, resource_id, "asset_revision.read")
                row = connection.execute(
                    text(
                        "SELECT revision,status FROM assets.revision "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND asset_revision_id=:resource FOR SHARE"
                    ), scope,
                ).one_or_none()
                if row is None or row.status != "Published":
                    raise IdentityFailure(
                        404, "ASSET_REVISION_UNAVAILABLE", "当前范围没有已发布资产"
                    )
                return str(row.revision)
            if kind == AuthorizationResourceKind.SERVICE_IDENTITY:
                asset_transaction_authority(
                    connection, context, resource_id, "service_identity.read"
                )
                connection.execute(
                    text("SELECT identity.lock_directory_shared(:environment,:organization,:kind)"),
                    {**scope, "kind": "service-identities"},
                )
                payload = connection.scalar(
                    select(directory.resource.c.payload).where(
                        directory.resource.c.environment_id == context.environment_id,
                        directory.resource.c.organization_id == context.organization_id,
                        directory.resource.c.resource_kind == "service-identities",
                        directory.resource.c.resource_id == resource_id,
                    )
                )
                if payload is None:
                    raise IdentityFailure(
                        404, "SERVICE_IDENTITY_UNAVAILABLE", "当前范围没有该服务身份"
                    )
                service_view = ServiceIdentityView.model_validate(payload)
                principal = identity_store.read_principal_in_transaction(
                    connection, context.environment_id, service_view.principal_id,
                    restricted_locks=True,
                )
                owner = None if principal is None else principal.service_ownership
                now = datetime.now(UTC)
                if (
                    service_view.status != IdentityLifecycle.Active or principal is None
                    or not principal.enabled or principal.principal.kind != Kind.SERVICE
                    or principal.principal.status != "Active" or owner is None
                    or owner.organization_id != context.organization_id
                    or owner.responsible_employee_id
                    != service_view.definition.responsible_employee_id
                    or owner.department_id != service_view.definition.department_id
                    or owner.cost_center_id != service_view.definition.cost_center_id
                    or owner.budget_scope_id != service_view.definition.budget_scope_id
                    or owner.purpose != context.purpose
                    or owner.approval_ref != service_view.definition.approval_ref
                    or owner.valid_from != service_view.definition.valid_from
                    or owner.valid_until != service_view.definition.valid_until
                    or not owner.valid_from <= now < owner.valid_until
                ):
                    raise IdentityFailure(403, "SERVICE_IDENTITY_DENIED", "当前服务责任范围无效")
                return service_view.version
            raise ValueError("当前模拟角色授权未登记该资源类别的来源读取")

        simulated_role_grants = SimulatedRoleGrants(
            directory, assets, role_grant_resource_reader, AuditStore(identity_schemas), policies
        )

        def grant_simulated_role(
            connection: Connection, context: TrustedExecutionContext,
            authenticated: AuthenticatedIdentity, role_id: UUID, recipient_id: UUID,
            kind: AuthorizationResourceKind, resource_id: UUID, revision: str,
            actions: tuple[str, ...], scope_ref: UUID, valid_from: datetime,
            valid_until: datetime,
        ) -> tuple[ResourceGrant, ...]:
            marker = wire_authenticated.set(authenticated)
            try:
                return simulated_role_grants.grant(
                    connection, context, authenticated, role_id, recipient_id, kind,
                    resource_id, revision, actions, scope_ref, valid_from, valid_until,
                )
            finally:
                wire_authenticated.reset(marker)

        app.state.grant_simulated_role = grant_simulated_role
        def grant_registered_asset_read(
            context: TrustedExecutionContext, resource_id: UUID, action: str
        ) -> None:
            grant_for_principal(
                context.executor_id, resource_id, (action,), preserve_revocation=True,
            )

        install_assets(
            app,
            assets,
            assets_authorize,
            assets_collection_authority,
            cursor_codec(CursorConsumer.ASSETS),
            authorize_in_transaction=asset_http_transaction_authority,
            on_asset_registered=grant_registered_asset_read if settings.preview_accounts else None,
        )
        schema_debug = SchemaDebug(service)

        def current_skill_roles(
            connection: Connection, context: TrustedExecutionContext,
        ) -> frozenset[str]:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise PermissionError("读取 Skill 需要可信身份")
            record = identity.validate_current(
                authenticated,
                lambda issuer, subject: identity_store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True,
                ),
                lambda issuer, token: identity_store.is_token_revoked_in_transaction(
                    connection, issuer, token,
                ),
                lambda digest: identity_store.read_session_in_transaction(
                    connection, digest, restricted_locks=True,
                ),
            )
            if record.principal.principal_id != context.executor_id:
                raise PermissionError("Skill 角色与当前执行主体不一致")
            now = datetime.now(UTC)
            return frozenset(
                str(role) for membership in record.memberships
                if (membership.environment_id, membership.organization_id) == (
                    context.environment_id, context.organization_id,
                ) and membership.valid_from <= now
                and (membership.valid_until is None or now < membership.valid_until)
                for role in membership.role_ids or ()
            )

        schema_debug.workflow_skills = SkillResolver(assets, current_skill_roles)

        def authorize_workflow_tool(
            connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
        ) -> TrustedExecutionContext | None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise PermissionError("工具执行需要可信身份")
            def current_identity(issuer: str, subject: str):
                return identity_store.read_identity_in_transaction(
                    connection, issuer, subject, restricted_locks=True,
                )
            record = identity.check_current(
                authenticated, current_identity,
                lambda issuer, token: identity_store.is_token_revoked_in_transaction(
                    connection, issuer, token,
                ),
                lambda digest: identity_store.read_session_in_transaction(
                    connection, digest, restricted_locks=True,
                ),
            )
            if isinstance(record, IdentityFailure):
                return None
            decision = identity.check_authorization(record, AccessRequest(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=resource, action=action, purpose=context.purpose,
                delegation_id=context.delegation_id,
            ), current_identity)
            if isinstance(decision, IdentityFailure):
                return None
            return asset_transaction_authority(connection, context, resource, action)

        schema_debug.workflow_tools = WorkflowTools(agent_tools, {
            "query_action": WorkflowReadTool(
                lambda args: UUID(str(args["action_id"])), read_action, ActionResult,
            ),
        }, authorize_workflow_tool)
        install_catalog(
            app, catalog_engine, model_schemas, authorize, assets_collection_authority,
            cursor_codec(CursorConsumer.ASSETS),
            authorize_in_transaction=asset_http_transaction_authority,
            evaluation_runtime=service,
            knowledge_dependency=knowledge_service.require_catalog_dependency,
            schema_debug=schema_debug,
            assets=assets,
        )
        install_evaluations(
            app, service, model_schemas, authorize, asset_http_transaction_authority,
            deadline=timedelta(hours=1), cursors=cursor_codec(CursorConsumer.QUALITY),
        )
        access_requests = AccessRequestService(
            directory,
            AuditStore(identity_schemas),
            policies,
            PostgresAccessVerificationSource(identity_store.engine),
            AssetSeparationPolicySource(assets, identity, "SIMULATED"),
        )
        install_access_requests(
            app, access_requests, management_collection, current_scope, management_authorize
        )
        model_verification_authority = ModelVerificationRunAuthority(
            runtime_engine, identity, model_results, model_source_scope, authorize,
            VerificationResultSourceGuard(identity, assets),
        )

        def lookup_original_write(
            request: Request,
            run_context: TrustedExecutionContext,
            wait: WaitResult,
            reason: str,
            key: str,
        ) -> ExternalResolution | OriginalWriteReceipt | None:
            if wait.source_ref is None or not wait.source_ref.startswith("fulfillment_request/"):
                return write_source.query_original(wait)
            query = authorize(request, run_context.organization_id, "fulfillment.submission.query")
            if (
                query.environment_id,
                query.organization_id,
                query.initiator_id,
                query.executor_id,
                query.purpose,
            ) != (
                run_context.environment_id,
                run_context.organization_id,
                run_context.initiator_id,
                run_context.executor_id,
                run_context.purpose,
            ):
                raise PermissionError("原业务查询和运行授权范围不一致")
            authenticated = trusted_request_identity(request)

            def revalidate_query(connection: Connection) -> None:
                require_current_authorization(
                    connection,
                    identity_store,
                    identity,
                    query,
                    query.resource_id,
                    query.action,
                    restricted_locks=True,
                    authenticated_identity=authenticated,
                )

            return reconcile_fulfillment_write(
                fulfillment, service, query, wait, reason, key, revalidate=revalidate_query
            )

        cron_lock = RLock()
        cron_publications: dict[UUID, tuple[PublishedCron, str]] = {}
        configured_cron, configured_events = load_simulated_trigger_bindings(
            private, schema_debug, identity, organization_id,
            provider_executor=lambda principal: simulated_cron_executor(
                environment, identity, principal,
            ),
        )

        def cron_publication(trigger_id: UUID) -> PublishedCron:
            if trigger_id in configured_cron:
                return configured_cron[trigger_id]
            with cron_lock:
                return cron_publications[trigger_id][0]

        def cron_bindings() -> tuple[tuple[UUID, AuthenticatedIdentity], ...]:
            with cron_lock:
                return tuple(
                    (trigger_id, identity.authenticate_service_token(
                        SecretStr(environment.token(sub=subject)),
                    ))
                    for trigger_id, (_, subject) in cron_publications.items()
                )

        cron_scheduler = CronScheduler(service, identity, cron_publication, workflow=schema_debug)
        for trigger_id in configured_cron:
            cron_scheduler.register(trigger_id)
        model_queries = MeteringQueries(model_engine)

        inventory_flow_application_id = uuid5(
            organization_id, "SIMULATED:inventory-approval-app"
        )
        inventory_flow_manifest_id = uuid5(
            organization_id, "SIMULATED:inventory-approval-fulfillment:v1"
        )
        provider.admissions[inventory_flow_manifest_id] = replace(
            admission,
            application_id=inventory_flow_application_id,
            manifest_id=inventory_flow_manifest_id,
            completion_rule_ref=FULFILLMENT_RECEIPT_RULE,
            nodes=(
                NodeDefinition(
                    "inventory-approval",
                    queue="inventory-approval",
                    complete_when_wait_resolved=True,
                ),
                NodeDefinition(
                    "submit-business-document",
                    queue=FULFILLMENT_SUBMISSION_QUEUE,
                    dependencies=("inventory-approval",),
                    action=ActionPublication(
                        uuid5(organization_id, "SIMULATED:submit-business-document:1.0"),
                        uuid5(organization_id, "SIMULATED:fulfillment-document-source"),
                    ),
                ),
            ),
        )
        operations_service_ref: list[Operations] = []
        fulfillment_service_ref: list[Fulfillment] = []

        def grant_for_principal(
            principal_id: UUID, resource_id: UUID, actions: tuple[str, ...],
            *, preserve_revocation: bool = False,
        ) -> None:
            candidate_subjects: list[str] = [environment.identity.subject]
            for subj in preview_subjects.values():
                if subj not in candidate_subjects:
                    candidate_subjects.append(subj)
            with identity_store.transaction() as conn:
                mapping = identity_store.external_identity
                subjects = set(conn.scalars(select(mapping.c.external_subject).where(
                    mapping.c.environment_id == environment_id,
                    mapping.c.principal_id == principal_id,
                    mapping.c.issuer == environment.identity.issuer,
                    mapping.c.external_subject.in_(candidate_subjects),
                )))
                subject = next((item for item in candidate_subjects if item in subjects), None)
                if subject is None:
                    return
                conn.execute(select(identity_store.principal.c.principal_id).where(
                    identity_store.principal.c.environment_id == environment_id,
                    identity_store.principal.c.principal_id == principal_id,
                ).with_for_update()).scalar_one()
                target_record = identity_store.read_identity_in_transaction(
                    conn, environment.identity.issuer, subject, restricted_locks=True
                )
                if target_record is None or target_record.principal.principal_id != principal_id:
                    raise PermissionError("资源创建人的身份映射已经变化")
                current = datetime.now(UTC)
                existing = {
                    (item.resource_id, item.action)
                    for item in target_record.grants
                    if item.revoked_at is None or preserve_revocation
                }
                additions: list[ResourceGrant] = []
                for action in actions:
                    if (resource_id, action) not in existing:
                        additions.append(
                            ResourceGrant(
                                environment_id=environment_id,
                                organization_id=organization_id,
                                resource_id=resource_id,
                                action=action,
                                purpose=create_request.purpose,
                                grant_id=uuid4(),
                                approval_ref=uuid4(),
                                valid_from=current - timedelta(minutes=1),
                                valid_until=current + policy_validity,
                                revoked_at=None,
                            )
                        )
                if not additions:
                    return
                for item in additions:
                    conn.execute(
                        insert(identity_store.grant).values(
                            **item.model_dump(),
                            principal_id=target_record.principal.principal_id,
                        )
                    )
                new_policy_version = int(target_record.policy_version) + 1
                conn.execute(
                    update(identity_store.principal)
                    .where(
                        identity_store.principal.c.environment_id == environment_id,
                        identity_store.principal.c.principal_id
                        == target_record.principal.principal_id,
                    )
                    .values(policy_version=new_policy_version)
                )
                conn.execute(
                    update(identity_store.scope)
                    .where(
                        identity_store.scope.c.environment_id == environment_id,
                        identity_store.scope.c.principal_id
                        == target_record.principal.principal_id,
                    )
                    .values(policy_version=new_policy_version)
                )
                if target_record.subject == environment.identity.subject:
                    refreshed = identity_store.read_identity_in_transaction(
                        conn, environment.identity.issuer, target_record.subject
                    )
                    if refreshed is not None:
                        environment.identity = refreshed

        case_action_set = (
            "case.read",
            "case.assign",
            "case.accept",
            "case.return",
            "case.decide",
            "case.complete",
        )
        work_item_action_set = (
            "work_item.read",
            "work_item.accept",
            "work_item.return",
            "work_item.complete",
        )

        def grant_case_tree(
            case_uuid: UUID,
            read_principals: tuple[UUID, ...] = (),
            actor_principals: tuple[UUID, ...] = (),
        ) -> None:
            with case_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :env, true), "
                        "set_config('senly.organization_id', :org, true)"
                    ),
                    {"env": str(environment_id), "org": str(organization_id)},
                )
                case_row = (
                    conn.execute(
                        text(
                            "SELECT owner_id, created_by FROM cases.business_case "
                            "WHERE environment_id = :env AND organization_id = :org "
                            "AND case_id = :case_id"
                        ),
                        {"env": environment_id, "org": organization_id, "case_id": case_uuid},
                    )
                    .mappings()
                    .one_or_none()
                )
                item_rows = (
                    conn.execute(
                        text(
                            "SELECT work_item_id, owner_id, created_by FROM cases.work_item "
                            "WHERE environment_id = :env AND organization_id = :org "
                            "AND case_id = :case_id"
                        ),
                        {"env": environment_id, "org": organization_id, "case_id": case_uuid},
                    )
                    .mappings()
                    .all()
                )
            gov_id = environment.identity.principal.principal_id
            case_readers: set[UUID] = {gov_id, *read_principals, *actor_principals}
            case_actors: set[UUID] = {gov_id, *actor_principals}
            if case_row is not None:
                if case_row["created_by"] is not None:
                    case_readers.add(cast(UUID, case_row["created_by"]))
                if case_row["owner_id"] is not None:
                    owner_uuid = cast(UUID, case_row["owner_id"])
                    case_readers.add(owner_uuid)
                    case_actors.add(owner_uuid)
            for p_id in case_readers:
                grant_for_principal(p_id, case_uuid, ("case.read",))
            for p_id in case_actors:
                grant_for_principal(p_id, case_uuid, case_action_set)
            for item_row in item_rows:
                wi_id = cast(UUID, item_row["work_item_id"])
                wi_readers = set(case_readers)
                wi_actors = set(case_actors)
                if item_row["created_by"] is not None:
                    wi_readers.add(cast(UUID, item_row["created_by"]))
                if item_row["owner_id"] is not None:
                    wi_owner = cast(UUID, item_row["owner_id"])
                    wi_readers.add(wi_owner)
                    wi_actors.add(wi_owner)
                for p_id in wi_readers:
                    grant_for_principal(p_id, wi_id, ("work_item.read",))
                for p_id in wi_actors:
                    grant_for_principal(p_id, wi_id, work_item_action_set)

        def grant_handoff_participants(
            handoff_uuid: UUID,
            case_uuid: UUID,
            sender_uuid: UUID,
            receiver_uuid: UUID,
        ) -> None:
            gov_id = environment.identity.principal.principal_id
            for p_id in {gov_id, sender_uuid, receiver_uuid}:
                grant_for_principal(p_id, handoff_uuid, ("handoff.read",))
            for p_id in {gov_id, receiver_uuid}:
                grant_for_principal(
                    p_id, handoff_uuid, ("handoff.read", "handoff.accept", "handoff.return")
                )
            grant_case_tree(
                case_uuid,
                read_principals=(sender_uuid,),
                actor_principals=(receiver_uuid,),
            )

        def on_handoff_created_grant(
            context: TrustedExecutionContext,
            view: HandoffView,
        ) -> None:
            del context
            grant_handoff_participants(
                view.handoff_id, view.case_id, view.sender_id, view.receiver_id
            )

        if settings.preview_accounts:
            handoff_created_ref.append(on_handoff_created_grant)

        def advance_case_and_items_to_progress(
            authenticated: AuthenticatedIdentity,
            context: TrustedExecutionContext,
            case_uuid: UUID,
            reason: str,
            default_role: str = "执业药师复核岗位",
        ) -> CaseView:
            case_read_ctx = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=case_uuid,
                    action="case.read",
                    purpose=context.purpose,
                ),
            )
            case_view = cast(
                CaseView,
                workbench.reader.get("cases", case_uuid, authenticated, case_read_ctx),
            )
            if (
                case_view.status == "AwaitingAssignment"
                and case_view.owner_id == authenticated.principal_id
            ):
                assign_ctx = identity.authorize(
                    authenticated,
                    AccessRequest(
                        environment_id=environment_id,
                        organization_id=organization_id,
                        resource_id=case_uuid,
                        action="case.assign",
                        purpose=context.purpose,
                    ),
                )
                case_view = workbench.assign(
                    case_uuid,
                    CaseAssignInput(
                        receiver_id=authenticated.principal_id,
                        receiver_role=default_role,
                        deadline_at=datetime.now(UTC) + timedelta(hours=24),
                        reason=reason,
                    ),
                    f"assign-case-sync-{case_uuid}",
                    case_view.version,
                    authenticated,
                    assign_ctx,
                )
            if (
                case_view.status == "AwaitingReceipt"
                and case_view.owner_id == authenticated.principal_id
            ):
                accept_ctx = identity.authorize(
                    authenticated,
                    AccessRequest(
                        environment_id=environment_id,
                        organization_id=organization_id,
                        resource_id=case_uuid,
                        action="case.accept",
                        purpose=context.purpose,
                    ),
                )
                case_view = workbench.accept(
                    case_uuid,
                    AcceptResourceInput(result_refs=[], reason=reason),
                    f"accept-case-{case_uuid}",
                    case_view.version,
                    authenticated,
                    accept_ctx,
                )
            with case_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :env, true), "
                        "set_config('senly.organization_id', :org, true)"
                    ),
                    {"env": str(environment_id), "org": str(organization_id)},
                )
                item_rows = (
                    conn.execute(
                        text(
                            "SELECT work_item_id, version, status, owner_id FROM cases.work_item "
                            "WHERE environment_id = :env AND organization_id = :org "
                            "AND case_id = :case_id"
                        ),
                        {"env": environment_id, "org": organization_id, "case_id": case_uuid},
                    )
                    .mappings()
                    .all()
                )
            for item_row in item_rows:
                if (
                    item_row["status"] == "AwaitingReceipt"
                    and item_row["owner_id"] == authenticated.principal_id
                ):
                    wi_id = cast(UUID, item_row["work_item_id"])
                    wi_accept_ctx = identity.authorize(
                        authenticated,
                        AccessRequest(
                            environment_id=environment_id,
                            organization_id=organization_id,
                            resource_id=wi_id,
                            action="work_item.accept",
                            purpose=context.purpose,
                        ),
                    )
                    work_item_receipts.accept(
                        wi_id,
                        AcceptResourceInput(result_refs=[], reason=reason),
                        f"accept-wi-{wi_id}",
                        str(item_row["version"]),
                        authenticated,
                        wi_accept_ctx,
                    )
            return case_view

        def complete_case_and_items_terminal(
            authenticated: AuthenticatedIdentity,
            context: TrustedExecutionContext,
            case_uuid: UUID,
            source_ref: str,
            reason: str,
            decision: Literal["confirm", "return_materials", "hold"] = "confirm",
            default_role: str = "执业药师复核岗位",
        ) -> None:
            case_view = advance_case_and_items_to_progress(
                authenticated,
                context,
                case_uuid,
                reason,
                default_role=default_role,
            )
            if case_view.status in {"Completed", "Cancelled"}:
                return
            with case_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :env, true), "
                        "set_config('senly.organization_id', :org, true)"
                    ),
                    {"env": str(environment_id), "org": str(organization_id)},
                )
                item_rows = (
                    conn.execute(
                        text(
                            "SELECT work_item_id, version, status, owner_id FROM cases.work_item "
                            "WHERE environment_id = :env AND organization_id = :org "
                            "AND case_id = :case_id"
                        ),
                        {"env": environment_id, "org": organization_id, "case_id": case_uuid},
                    )
                    .mappings()
                    .all()
                )
            for item_row in item_rows:
                if (
                    item_row["status"] == "InProgress"
                    and item_row["owner_id"] == authenticated.principal_id
                ):
                    wi_id = cast(UUID, item_row["work_item_id"])
                    wi_complete_ctx = identity.authorize(
                        authenticated,
                        AccessRequest(
                            environment_id=environment_id,
                            organization_id=organization_id,
                            resource_id=wi_id,
                            action="work_item.complete",
                            purpose=context.purpose,
                        ),
                    )
                    work_item_completions.complete(
                        wi_id,
                        CompleteResourceInput(
                            result_refs=[ResultRef(root=source_ref)],
                            reason=reason,
                        ),
                        f"complete-wi-{wi_id}",
                        str(item_row["version"]),
                        authenticated,
                        wi_complete_ctx,
                    )
            if (
                case_view.status == "InProgress"
                and case_view.owner_id == authenticated.principal_id
            ):
                decide_ctx = identity.authorize(
                    authenticated,
                    AccessRequest(
                        environment_id=environment_id,
                        organization_id=organization_id,
                        resource_id=case_uuid,
                        action="case.decide",
                        purpose=context.purpose,
                    ),
                )
                case_view = workbench.decide(
                    case_uuid,
                    DecisionInput(
                        decision=decision,
                        reason=reason,
                        verified=True,
                        result_refs=[source_ref],
                    ),
                    f"decide-case-{case_uuid}",
                    case_view.version,
                    authenticated,
                    decide_ctx,
                )
            if (
                case_view.status == "AwaitingAcceptance"
                and case_view.owner_id == authenticated.principal_id
            ):
                complete_ctx = identity.authorize(
                    authenticated,
                    AccessRequest(
                        environment_id=environment_id,
                        organization_id=organization_id,
                        resource_id=case_uuid,
                        action="case.complete",
                        purpose=context.purpose,
                    ),
                )
                workbench.complete(
                    case_uuid,
                    CompleteResourceInput(
                        result_refs=[ResultRef(root=source_ref)],
                        reason=reason,
                    ),
                    f"complete-case-{case_uuid}",
                    case_view.version,
                    authenticated,
                    complete_ctx,
                )

        def approval_runtime_link(
            env_id: UUID, org_id: UUID, approval_id: UUID
        ) -> tuple[UUID, UUID] | None:
            with service.engine.begin() as conn:
                set_scope(conn, RunScope(env_id, org_id, UUID(int=0)))
                row = conn.execute(
                    text(
                        "SELECT run_id, wait_id FROM runtime.wait "
                        "WHERE environment_id=:env AND organization_id=:org "
                        "AND document->>'source_ref'=:source_ref "
                        "ORDER BY (document->>'created_at') DESC NULLS LAST, "
                        "version DESC, wait_id DESC LIMIT 1"
                    ),
                    {
                        "env": env_id,
                        "org": org_id,
                        "source_ref": f"inventory_approval/{approval_id}",
                    },
                ).one_or_none()
            if row is None:
                return None
            return UUID(str(row.run_id)), UUID(str(row.wait_id))

        def wait_decided_handler(
            request: Request,
            wait_context: TrustedExecutionContext,
            wait_id: UUID,
            body: WaitDecisionInput,
            result: WaitDecisionResult,
        ) -> None:
            if not operations_service_ref:
                return
            with service.engine.begin() as conn:
                set_scope(
                    conn,
                    RunScope(
                        wait_context.environment_id,
                        wait_context.organization_id,
                        UUID(int=0),
                    ),
                )
                doc = conn.scalar(
                    text(
                        "SELECT document FROM runtime.wait "
                        "WHERE environment_id=:env AND organization_id=:org "
                        "AND wait_id=:wait_id"
                    ),
                    {
                        "env": wait_context.environment_id,
                        "org": wait_context.organization_id,
                        "wait_id": wait_id,
                    },
                )
            if not isinstance(doc, dict):
                return
            if doc.get("wake_condition_ref") != "inventory-approval-review":
                return
            source_ref = str(doc.get("source_ref") or "")
            if not source_ref.startswith("inventory_approval/"):
                return
            approval_id = UUID(source_ref.split("/", 1)[1])
            ops_service = operations_service_ref[0]
            read_ctx = wait_context.model_copy(
                update={"resource_id": approval_id, "action": "inventory.approval.read"}
            )
            current_approval = ops_service.get_approval(read_ctx, approval_id)
            if current_approval.status != "Pending":
                return
            decision_kind = getattr(getattr(body.decision, "kind", None), "value", None)
            if decision_kind is None:
                decision_kind = str(getattr(body.decision, "kind", ""))
            decision_value: Literal["approve", "reject"] = (
                "reject" if decision_kind == "REJECT" else "approve"
            )
            reason = (
                str(body.evidence_refs[0].root)
                if body.evidence_refs
                else (
                    "R03 人工审批已确认"
                    if decision_value == "approve"
                    else "R03 人工审批已拒绝"
                )
            )
            authenticated_decider = authenticate_request(request)
            decide_ctx = identity.authorize(
                authenticated_decider,
                AccessRequest(
                    environment_id=wait_context.environment_id,
                    organization_id=wait_context.organization_id,
                    resource_id=organization_id,
                    action="inventory.approval.decide",
                    purpose=wait_context.purpose,
                ),
            )
            actor_label = principal_display_names.get(
                authenticated_decider.principal_id,
                str(authenticated_decider.principal_id),
            )
            ops_service.decide_approval(
                decide_ctx,
                approval_id,
                ApprovalDecisionInput(
                    decision=decision_value,
                    reason=reason,
                    authority_ref=f"R03-{str(result.decision_id)[:8].upper()}",
                ),
                current_approval.version,
                f"r03-decide-{wait_id}-{result.decision_id}",
                actor_label,
            )
            with case_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :env, true), "
                        "set_config('senly.organization_id', :org, true)"
                    ),
                    {"env": str(environment_id), "org": str(organization_id)},
                )
                linked_case_id = conn.scalar(
                    text(
                        "SELECT case_id FROM cases.business_case "
                        "WHERE environment_id = :env AND organization_id = :org "
                        "AND business_key = :business_key"
                    ),
                    {
                        "env": environment_id,
                        "org": organization_id,
                        "business_key": f"inventory-approval:{approval_id}",
                    },
                )
            if linked_case_id is not None:
                linked_case_uuid = cast(UUID, linked_case_id)
                grant_case_tree(
                    linked_case_uuid,
                    read_principals=(wait_context.initiator_id,),
                    actor_principals=(authenticated_decider.principal_id,),
                )
                complete_case_and_items_terminal(
                    authenticated_decider,
                    wait_context,
                    linked_case_uuid,
                    f"inventory_approval/{approval_id}",
                    reason,
                    decision="confirm",
                    default_role="供应链审批岗位",
                )

        install_runtime(
            app, service, authorize_runtime, runtime_cursor, listing,
            source_authorities=(model_run_authority, model_verification_authority),
            direct_decision=runtime_direct_decision,
            audit=AuditStore(identity_schemas),
            metering=model_queries,
            original_write_lookup=lookup_original_write,
            webhooks=configured_events,
            cron_worker=CronWorker(cron_scheduler, cron_bindings, 1.0, CatalogCronDispatch(
                organization_id, lambda principal: simulated_cron_executor(
                    environment, identity, principal,
                ),
            )),
            schema_debug=schema_debug,
            published_workflow_assets=lambda request: AssetService(
                service.engine, model_schemas, lambda conn, ctx, resource, action:
                asset_http_transaction_authority(request, conn, ctx, resource, action),
            ),
            on_wait_decided=wait_decided_handler,
        )
        install_action_reads(app, service, authorize, identity, identity_store)

        def domain_display_name(identity: AuthenticatedIdentity) -> str:
            return principal_display_names.get(identity.principal_id, str(identity.principal_id))

        def context_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            target = organization_id if resource.int == 0 else resource
            return case_authorize(request, target, action, credentials)

        def retail_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            if not settings.preview_accounts:
                return context_authorize(request, resource, action, credentials)
            # 预览数据按有效组织范围授权，领域服务继续限制记录及业务状态。
            scope = current_scope(request)
            if (
                scope.environment_id != environment_id
                or scope.organization_id != organization_id
                or scope.purpose != create_request.purpose
            ):
                raise IdentityFailure(403, "SCOPE_DENIED", "当前会话范围不允许访问该业务")
            authenticated, context = case_authorize(request, organization_id, action, credentials)
            if request.method not in {"GET", "HEAD", "OPTIONS"}:
                identity.verify_cookie_write(request, authenticated)
            return authenticated, context

        install_context(
            app,
            engine=context_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=context_authorize,
            guidance_generator=(
                None
                if real_conversation_adapter is None
                else real_conversation_adapter.generate_desktop_guidance
            ),
        )
        grant_organization_actions(
            "context_grant.read",
            "context_grant.write",
            "context_grant.revoke",
            "context.policy.read",
            "context.policy.write",
            "context.target.read",
            "context.terms.read",
            "context.voice.read",
            "context.draft.write",
        )
        install_desktop(
            app,
            engine=desktop_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=context_authorize,
        )
        grant_organization_actions(
            "desktop_session.read",
            "desktop_session.write",
            "desktop_session.revoke",
            "desktop.settings.read",
            "desktop.settings.write",
            "desktop.client_release.read",
        )
        admin_rbac = AdminRbacService(
            engine=identity_store.engine,
            identity_store=identity_store,
            identity_service=identity,
            audit=AuditStore(identity_schemas),
            policies=policies,
            environment_id=environment_id,
            organization_id=organization_id,
            purpose=create_request.purpose,
            primary_record=environment.identity,
            role_actions_by_code={
                "employee": ROLE_ACTIONS[BUSINESS],
                "developer": ROLE_ACTIONS[DEVELOPMENT],
                "governance": frozenset(g.action for g in environment.identity.grants),
            },
            extra_resources_provider=lambda: [
                (rid, frozenset(acts)) for rid, acts in preview_resource_actions.items()
            ],
        )
        admin_rbac_holder.append(admin_rbac)
        install_admin_rbac(
            app,
            service=admin_rbac,
            identity=identity,
            preview_subjects=preview_subjects,
        )
        install_data(
            app,
            engine=data_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=preview_governance_authorize,
            display_name=principal_display_names.get,
        )
        grant_organization_actions(
            "source_connection.read",
            "source_connection.update",
            "source_connection.validate",
            "source_connection.update_quality_rule",
            "data_sync.read",
            "data_sync.write",
            "data_lineage.read",
            "data_lineage.export",
            "data_table.read",
            "data_table.write",
            "data_recovery.read",
            "data_recovery.write",
            "data_product.read", "data_product.create",
            "data_product.update_draft", "data_product.sync",
        )
        semantics_service = install_semantics(
            app,
            engine=semantics_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=preview_governance_authorize,
            display_name=domain_display_name,
        )
        if settings.preview_accounts and checkpoint is not None:
            seed_semantics_data(
                semantics_engine, environment_id, organization_id,
                actor_id=environment.identity.principal.principal_id,
            )
        grant_organization_actions(
            "metric.read",
            "metric.create",
            "metric.update_draft",
            "metric.publish",
            "metric.disable",
            "object_mapping.read",
            "object_mapping.create",
        )
        training_position = "门店运营"
        training_position_ids = {membership.position_id}

        def include_preview_training_position() -> None:
            employee = environment.store.read_identity(
                environment.identity.issuer, preview_subjects[BUSINESS]
            )
            if employee is None:
                raise ValueError("预览岗位学员身份不可读取")
            training_position_ids.update(
                item.position_id for item in employee.memberships
                if item.organization_id == organization_id and item.environment_id == environment_id
            )

        def training_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            del resource
            scope = current_scope(request)
            if (
                scope.environment_id != environment_id
                or scope.organization_id != organization_id
                or scope.position_id not in training_position_ids
            ):
                raise TrainingFailure(403, "COURSE_POSITION_DENIED", "当前岗位没有培训授权")
            authenticated = identity.authenticate(request, credentials)
            if request.method == "POST":
                identity.verify_cookie_write(request, authenticated)
            context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=scope.environment_id,
                    organization_id=scope.organization_id,
                    resource_id=scope.organization_id,
                    action=action,
                    purpose=scope.purpose,
                ),
            )
            return authenticated, context

        install_training(
            app,
            engine=training_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=training_authorize,
            position_of=lambda _actor: training_position,
            tutor_advisor=(
                real_conversation_adapter.explain_training_course
                if real_conversation_adapter is not None else None
            ),
        )
        grant_organization_actions(
            "training.course.read", "training.progress.write",
            "training.attempt.submit", "training.attempt.read",
        )

        def ontology_authorize(
            request: Request, resource: UUID, action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            if action in {
                "ontology.source.synchronize", "action.stage", "source_connection.read",
                "tool.invoke", "action.read",
            }:
                authenticated, context = case_authorize(request, resource, action, credentials)
                if (
                    request.method not in {"GET", "HEAD", "OPTIONS"}
                    and authenticated.transport == "SESSION"
                ):
                    identity.verify_cookie_write(request, authenticated)
            else:
                authenticated, context = preview_governance_authorize(
                    request, resource, action, credentials
                )
            if (
                not settings.preview_accounts
                and request.method not in {"GET", "HEAD", "OPTIONS"}
                and authenticated.transport == "SESSION"
            ):
                identity.verify_cookie_write(request, authenticated)
            return authenticated, context

        ontology_validation = RuleValidationScheduler.simulated(
            ontology_engine, assets, organization_id
        )
        install_ontology(
            app,
            engine=ontology_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=ontology_authorize,
            display_name=principal_display_names.get,
            validation=ontology_validation,
        )
        ontology_service = OntologyService(
            ontology_engine,
            AuditStore(identity_schemas),
            policies,
            principal_name=principal_display_names.get,
            validation=ontology_validation,
        )
        grant_organization_actions(
            "business_object.read",
            "business_object.create",
            "business_object.update_draft",
            "business_object.validate",
            "business_object.publish",
            "business_object.disable",
            "object.read",
            "business_rule.read",
            "business_rule.create",
            "business_rule.update_draft",
            "business_rule.validate",
            "business_rule.publish",
        )
        def draft_support_reply_cb(
            context: TrustedExecutionContext, ticket: TicketView
        ) -> dict[str, Any]:
            if real_conversation_adapter is None:
                raise RuntimeError("真实大模型适配通道未就绪，无法生成客服回复草稿")
            return real_conversation_adapter.draft_support_reply(
                context,
                ticket_number=ticket.ticket_number,
                subject=ticket.subject,
                member_name=ticket.member_name,
                order_facts_version=ticket.order_facts_version,
                order_facts=[
                    {"label": item.label, "value": item.value} for item in ticket.order_facts
                ],
            )

        install_support(
            app,
            engine=support_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=retail_authorize,
            principal_name=principal_display_names.get,
            reply_drafter=(None if real_conversation_adapter is None else draft_support_reply_cb),
        )
        grant_organization_actions(
            "support.ticket.read",
            "support.reply.write",
            "support.reply.read",
            "support.reply.confirm",
        )
        acceptance_service = install_acceptance(
            app,
            engine=acceptance_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=preview_governance_authorize,
            display_name=principal_display_names.get,
        )
        grant_organization_actions(
            "acceptance.read",
            "acceptance.create",
            "acceptance.review",
            "acceptance.record",
            "acceptance.handover",
        )
        setup_db_url = os.environ.get("SENLY_TEST_DATABASE_URL")
        if setup_db_url:
            ddl_engine = create_engine(setup_db_url, hide_parameters=True)
            try:
                with ddl_engine.begin() as ddl_conn:
                    ddl_conn.execute(
                        text(
                            "ALTER TABLE pharmacy.pharmacy_task "
                            "ADD COLUMN IF NOT EXISTS case_id VARCHAR(64)"
                        )
                    )
                    ddl_conn.execute(
                        text(
                            "ALTER TABLE pharmacy.pharmacy_material "
                            "ADD COLUMN IF NOT EXISTS extracted_fields JSONB"
                        )
                    )
            finally:
                ddl_engine.dispose()

        pharmacy_content_runtime: dict[str, Any] = {}

        def read_uploaded_pharmacy_document(
            context: TrustedExecutionContext, document_id: UUID
        ) -> tuple[str, str, str]:
            c_engine = pharmacy_content_runtime.get("engine")
            c_storage = pharmacy_content_runtime.get("storage")
            c_bucket = pharmacy_content_runtime.get("bucket")
            if c_engine is None or c_storage is None or not isinstance(c_bucket, str):
                raise RuntimeError("上传对象存储尚未初始化")
            with c_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :env, true), "
                        "set_config('senly.organization_id', :org, true)"
                    ),
                    {
                        "env": str(context.environment_id),
                        "org": str(context.organization_id),
                    },
                )
                row = (
                    conn.execute(
                        text(
                            "SELECT u.name, oc.object_key, oc.media_type "
                            "FROM content.promotion p "
                            "JOIN content.object_content oc "
                            "USING (environment_id, organization_id, object_id) "
                            "JOIN content.upload_session u "
                            "USING (environment_id, organization_id, upload_id) "
                            "WHERE p.environment_id = :env "
                            "AND p.organization_id = :org "
                            "AND p.document_id = :doc "
                            "AND p.status = 'Verified' "
                            "LIMIT 1"
                        ),
                        {
                            "env": context.environment_id,
                            "org": context.organization_id,
                            "doc": document_id,
                        },
                    )
                    .mappings()
                    .one_or_none()
                )
            if row is None:
                raise RuntimeError(f"未找到已完成核验的上传文档：{document_id}")
            raw_bytes = c_storage.get_object(Bucket=c_bucket, Key=str(row["object_key"]))[
                "Body"
            ].read()
            media_type = str(row["media_type"])
            if media_type in {"text/plain", "text/markdown"}:
                extracted_text = raw_bytes.decode("utf-8")
            elif media_type == "application/pdf":
                pdf_reader = PdfReader(BytesIO(raw_bytes))
                extracted_text = "\n".join(
                    page.extract_text() or "" for page in pdf_reader.pages
                ).strip()
            else:
                raise RuntimeError(f"当前药事复核流程不支持的文件类型：{media_type}")
            if not extracted_text.strip():
                raise RuntimeError("上传文档解析后正文为空，无法执行模型结构化提取")
            return str(row["name"]), media_type, extracted_text

        def extract_pharmacy_material_cb(
            context: TrustedExecutionContext,
            subject: str,
            material_kind: str,
            filename: str,
            document_text: str,
        ) -> dict[str, Any]:
            if real_conversation_adapter is None:
                raise RuntimeError("真实大模型适配通道未就绪，无法提取处方字段与缺口")
            extraction = real_conversation_adapter.extract_pharmacy_material(
                context,
                subject=subject,
                material_kind=material_kind,
                filename=filename,
                document_text=document_text,
            )
            return {
                "patient_name": extraction.patient_name,
                "diagnosis": extraction.diagnosis,
                "medications": extraction.medications,
                "prescriber": extraction.prescriber,
                "prescription_date": extraction.prescription_date,
                "gaps": extraction.gaps,
                "risk_level": extraction.risk_level,
                "summary": extraction.summary,
                "model_run_id": str(extraction.model_run_id),
                "model_call_id": str(extraction.model_call_id),
                "model_version": extraction.model_version,
                "provider_request_id": extraction.provider_request_id,
                "input_tokens": extraction.input_tokens,
                "output_tokens": extraction.output_tokens,
                "total_tokens": extraction.total_tokens,
            }

        def default_pharmacy_pharmacist() -> tuple[UUID, str]:
            return (
                environment.identity.principal.principal_id,
                environment.identity.principal.display_name,
            )

        def on_pharmacy_task_created(
            context: TrustedExecutionContext,
            task: TaskView,
            material: MaterialView,
        ) -> str | None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                return None
            pharmacist_uuid = UUID(task.pharmacist_id)
            task_uuid = UUID(task.task_id)
            material_uuid = UUID(material.material_id)
            principals = {context.initiator_id, context.executor_id, pharmacist_uuid}
            for principal_target in sorted(principals):
                grant_for_principal(principal_target, task_uuid, ("pharmacy_task.read",))
                grant_for_principal(
                    principal_target,
                    material_uuid,
                    ("pharmacy_material.read", "pharmacy_review.read"),
                )
            grant_for_principal(context.executor_id, organization_id, ("case.create",))
            case_ctx = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=organization_id,
                    action="case.create",
                    purpose=context.purpose,
                ),
            )
            case_view = workbench.create(
                CaseOpenRequest(
                    mode="reminder",
                    title=f"药事处方复核 {task.task_number} · {task.subject}"[:200],
                    business_key=f"pharmacy-review:{task.task_id}",
                    owner_id=pharmacist_uuid,
                    priority="High" if material.conflict != "未发现版本冲突" else "Normal",
                    deadline_at=datetime.now(UTC) + timedelta(hours=24),
                    receiver_role="执业药师复核岗位",
                    source_refs=[
                        f"pharmacy_task/{task.task_id}",
                        f"pharmacy_material/{material.material_id}",
                    ],
                    source_case_ref=task.task_number,
                    profile=ReminderProfile(
                        mode="reminder",
                        rule_ref=f"pharmacy_material/{material.material_id}",
                        trigger_key=task.task_number,
                        priority_reason=material.conflict,
                    ),
                    work_items=[
                        CaseWorkItemSpec(
                            owner_id=pharmacist_uuid,
                            title=f"P05 药师专业复核 {task.task_number}（{task.subject}）"[:200],
                            required=True,
                            deadline_at=datetime.now(UTC) + timedelta(hours=24),
                        )
                    ],
                ),
                f"case-pharmacy-{task.task_id}",
                authenticated,
                case_ctx,
            )
            grant_case_tree(
                case_view.case_id,
                read_principals=(context.initiator_id,),
                actor_principals=(context.executor_id, pharmacist_uuid),
            )
            if case_view.status == "AwaitingAssignment":
                assign_ctx = identity.authorize(
                    authenticated,
                    AccessRequest(
                        environment_id=environment_id,
                        organization_id=organization_id,
                        resource_id=case_view.case_id,
                        action="case.assign",
                        purpose=context.purpose,
                    ),
                )
                case_view = workbench.assign(
                    case_view.case_id,
                    CaseAssignInput(
                        receiver_id=pharmacist_uuid,
                        receiver_role="执业药师复核岗位",
                        deadline_at=datetime.now(UTC) + timedelta(hours=24),
                        reason=f"系统分派执业药师复核 {task.task_number}",
                    ),
                    f"assign-case-{task.task_id}",
                    case_view.version,
                    authenticated,
                    assign_ctx,
                )
            return str(case_view.case_id)

        def on_pharmacy_review_created(
            context: TrustedExecutionContext,
            task: TaskView,
            material: MaterialView,
            review: ReviewView,
        ) -> None:
            del material
            authenticated = wire_authenticated.get()
            if authenticated is None or not task.case_id:
                return
            advance_case_and_items_to_progress(
                authenticated,
                context,
                UUID(task.case_id),
                f"药师提交复核意见：{review.conclusion} / {review.decision}",
                default_role="执业药师复核岗位",
            )

        def on_pharmacy_task_archived(
            context: TrustedExecutionContext,
            task: TaskView,
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None or not task.case_id:
                return
            complete_case_and_items_terminal(
                authenticated,
                context,
                UUID(task.case_id),
                f"pharmacy_task/{task.task_id}",
                f"药师复核记录已持久化归档：{task.task_number}",
                decision="confirm",
                default_role="执业药师复核岗位",
            )

        pharmacy_service = install_pharmacy(
            app,
            engine=pharmacy_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=context_authorize,
            display_name=domain_display_name,
            principal_name=principal_display_names.get,
            content_reader=read_uploaded_pharmacy_document,
            material_extractor=extract_pharmacy_material_cb,
            default_pharmacist=default_pharmacy_pharmacist,
            on_task_created=on_pharmacy_task_created,
            on_review_created=on_pharmacy_review_created,
            on_task_archived=on_pharmacy_task_archived,
        )
        grant_organization_actions(
            "pharmacy_task.read",
            "pharmacy_task.create",
            "pharmacy_material.read",
            "pharmacy_material.create",
            "pharmacy_review.read",
            "pharmacy_review.create",
        )

        def on_supplier_review_created(
            context: TrustedExecutionContext,
            profile: SupplierProfileView,
            material: SupplierMaterialView,
            review: SupplierReviewView,
        ) -> None:
            if review.decision != SupplierReviewDecision.RETURN_FOR_SUPPLEMENT.value:
                return
            authenticated = wire_authenticated.get()
            if authenticated is None:
                return
            grant_for_principal(context.executor_id, organization_id, ("case.create",))
            case_ctx = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=organization_id,
                    action="case.create",
                    purpose=context.purpose,
                ),
            )
            case_view = workbench.create(
                CaseOpenRequest(
                    mode="reminder",
                    title=(
                        f"供应商证照补件 {profile.archive_number} · {profile.supplier_name}"[:200]
                    ),
                    business_key=f"supplier-supplement:{review.review_id}",
                    owner_id=environment.identity.principal.principal_id,
                    priority="High",
                    deadline_at=datetime.now(UTC) + timedelta(hours=48),
                    receiver_role="采购质量复核岗位",
                    source_refs=[
                        f"supplier_profile/{profile.supplier_id}",
                        f"supplier_material/{material.material_id}",
                    ],
                    source_case_ref=profile.archive_number,
                    profile=ReminderProfile(
                        mode="reminder",
                        rule_ref=f"supplier_material/{material.material_id}",
                        trigger_key=profile.archive_number,
                        priority_reason=review.basis,
                    ),
                    work_items=[
                        CaseWorkItemSpec(
                            owner_id=environment.identity.principal.principal_id,
                            title=(
                                f"补充供应商证照 {material.material_type}"
                                f"（{material.material_version}）"[:200]
                            ),
                            required=True,
                            deadline_at=datetime.now(UTC) + timedelta(hours=48),
                        )
                    ],
                ),
                f"case-supplier-{review.review_id}",
                authenticated,
                case_ctx,
            )
            grant_case_tree(
                case_view.case_id,
                read_principals=(context.initiator_id,),
                actor_principals=(context.executor_id, environment.identity.principal.principal_id),
            )

        install_suppliers(
            app,
            engine=suppliers_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=retail_authorize,
            display_name=domain_display_name,
            principal_name=principal_display_names.get,
            on_review_created=on_supplier_review_created,
        )
        grant_organization_actions(
            "supplier_profile.read",
            "supplier_profile.create",
            "supplier_material.read",
            "supplier_material.create",
            "supplier_review.create",
            "supplier_submission.read",
            "supplier_submission.create",
        )

        def generate_membership_copy_cb(
            context: TrustedExecutionContext, campaign: CampaignView, instruction: str
        ) -> dict[str, Any]:
            if real_conversation_adapter is None:
                raise RuntimeError("真实大模型适配通道未就绪，无法生成会员文案")
            return real_conversation_adapter.draft_membership_copy(
                context,
                title=campaign.title,
                purpose=campaign.purpose,
                channel=campaign.channel,
                segment_condition=campaign.segment_condition,
                unsubscribe_rule=campaign.unsubscribe_rule,
                instruction=instruction,
            )

        install_membership(
            app,
            engine=membership_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=retail_authorize,
            principal_name=principal_display_names.get,
            copy_generator=(
                None if real_conversation_adapter is None else generate_membership_copy_cb
            ),
        )
        grant_organization_actions(
            "membership.campaign.read",
            "membership.campaign.write",
            "membership.campaign.review",
            "membership.outreach.create",
            "membership.outreach.read",
            "membership.consent.write",
        )

        def on_recall_tasks_assigned(
            context: TrustedExecutionContext,
            notice: NoticeView,
            tasks: list[StoreTaskView],
        ) -> dict[str, str]:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                return {}
            grant_for_principal(context.executor_id, organization_id, ("case.create",))
            case_ctx = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=organization_id,
                    action="case.create",
                    purpose=context.purpose,
                ),
            )
            result_map: dict[str, str] = {}
            for item in tasks:
                case_view = workbench.create(
                    CaseOpenRequest(
                        mode="reminder",
                        title=f"批次召回处置 {notice.recall_number} · {item.store_name}"[:200],
                        business_key=f"recall-task:{item.task_id}",
                        owner_id=environment.identity.principal.principal_id,
                        priority="High",
                        deadline_at=datetime.now(UTC) + timedelta(hours=24),
                        receiver_role="门店召回处置岗位",
                        source_refs=[
                            f"recall_notice/{notice.recall_id}",
                            f"recall_task/{item.task_id}",
                        ],
                        source_case_ref=notice.recall_number,
                        profile=ReminderProfile(
                            mode="reminder",
                            rule_ref=f"recall_notice/{notice.recall_id}",
                            trigger_key=notice.recall_number,
                            priority_reason=item.requirement,
                        ),
                        work_items=[
                            CaseWorkItemSpec(
                                owner_id=environment.identity.principal.principal_id,
                                title=(
                                    f"处置批次 {notice.batch_number}"
                                    f"（{item.store_name} {item.target_qty}件）"[:200]
                                ),
                                required=True,
                                deadline_at=datetime.now(UTC) + timedelta(hours=24),
                            )
                        ],
                    ),
                    f"case-recall-{item.task_id}",
                    authenticated,
                    case_ctx,
                )
                grant_case_tree(
                    case_view.case_id,
                    read_principals=(context.initiator_id,),
                    actor_principals=(
                        context.executor_id,
                        environment.identity.principal.principal_id,
                    ),
                )
                result_map[item.task_id] = str(case_view.case_id)
            return result_map

        install_recall(
            app,
            engine=recall_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=retail_authorize,
            principal_name=principal_display_names.get,
            scope_analyzer=(
                real_conversation_adapter.analyze_recall_notice
                if real_conversation_adapter is not None else None
            ),
            on_tasks_assigned=on_recall_tasks_assigned,
        )
        grant_organization_actions(
            "recall.notice.read",
            "recall.notice.write",
            "recall.scope.confirm",
            "recall.task.assign",
            "recall.disposal.record",
        )

        def organize_followup_cb(
            context: TrustedExecutionContext, task: FollowupView, raw_notes: str
        ) -> dict[str, Any]:
            if real_conversation_adapter is None:
                raise RuntimeError("真实大模型适配通道未就绪，无法整理随访事实")
            return real_conversation_adapter.organize_followup_facts(
                context,
                followup_number=task.followup_number,
                subject=task.subject,
                source_doc_ref=task.source_doc_ref,
                raw_notes=raw_notes,
            )

        def on_followup_handoff(
            context: TrustedExecutionContext, task: FollowupView, reason: str
        ) -> str | None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                return None
            grant_for_principal(context.executor_id, organization_id, ("case.create",))
            case_ctx = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=organization_id,
                    action="case.create",
                    purpose=context.purpose,
                ),
            )
            case_view = workbench.create(
                CaseOpenRequest(
                    mode="reminder",
                    title=f"慢病随访跟进 {task.followup_number} · {task.patient_name}"[:200],
                    business_key=f"followup-handoff:{task.followup_id}:v{task.version}",
                    owner_id=environment.identity.principal.principal_id,
                    priority="Normal",
                    deadline_at=datetime.now(UTC) + timedelta(hours=24),
                    receiver_role="健康随访服务岗位",
                    source_refs=[f"followup_task/{task.followup_id}"],
                    source_case_ref=task.followup_number,
                    profile=ReminderProfile(
                        mode="reminder",
                        rule_ref=f"followup_task/{task.followup_id}",
                        trigger_key=task.followup_number,
                        priority_reason=reason,
                    ),
                    work_items=[
                        CaseWorkItemSpec(
                            owner_id=environment.identity.principal.principal_id,
                            title=reason[:200],
                            required=True,
                            deadline_at=datetime.now(UTC) + timedelta(hours=24),
                        )
                    ],
                ),
                f"case-followup-{task.followup_id}-v{task.version}",
                authenticated,
                case_ctx,
            )
            grant_case_tree(
                case_view.case_id,
                read_principals=(context.initiator_id,),
                actor_principals=(
                    context.executor_id,
                    environment.identity.principal.principal_id,
                ),
            )
            return str(case_view.case_id)

        install_followup(
            app,
            engine=followup_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=retail_authorize,
            principal_name=principal_display_names.get,
            fact_organizer=(None if real_conversation_adapter is None else organize_followup_cb),
            on_followup_handoff=on_followup_handoff,
        )
        grant_organization_actions(
            "followup.task.read",
            "followup.task.write",
            "followup.task.review",
            "followup.task.outreach",
            "followup.consent.write",
        )
        def read_adoption_handover(
            context: TrustedExecutionContext, use_case_id: UUID, scope_ref: UUID
        ) -> str:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "采用范围核查需要可信身份")

            def read_context(action: str) -> TrustedExecutionContext:
                return identity.authorize(authenticated, AccessRequest(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    resource_id=context.organization_id, action=action, purpose=context.purpose,
                ))

            use_case = readiness_service.get_use_case(read_context("use_case.read"), use_case_id)
            if (
                use_case.scope_ref != scope_ref or use_case.readiness_ref is None
                or use_case.definition.acceptance_scope_ref is None
                or use_case.status not in {"Admitted", "Piloting", "Operating"}
            ):
                raise AdoptionFailure(
                    409, "ADOPTION_SCOPE_UNAVAILABLE", "采用范围缺少获准用例及验收依据",
                )
            current = readiness_service.get_readiness(
                read_context("readiness.read"), use_case.readiness_ref
            )
            if not current.effective or current.decision.value != "APPROVED":
                raise AdoptionFailure(409, "ADOPTION_SCOPE_UNAVAILABLE", "当前用例就绪决定尚未生效")
            handover_id = acceptance_service.read_current_handover_for_scene(
                read_context("acceptance.read"), use_case.opportunity_id,
                use_case.definition.acceptance_scope_ref,
            )
            if handover_id is None:
                raise AdoptionFailure(
                    409, "ADOPTION_HANDOVER_REQUIRED", "当前范围缺少独立运营接收回执",
                )
            return handover_id

        install_adoption(
            app,
            engine=adoption_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=preview_governance_authorize,
            handover_reader=(read_adoption_handover if settings.preview_accounts else None),
        )
        grant_organization_actions(
            "adoption.read",
            "adoption.manage",
            "adoption.record",
            "adoption.verify",
            "adoption.confirm",
            "adoption.read_tasks",
            "value_record.read",
            "value_record.record",
            "value_record.verify",
            "value_record.finance_confirm",
            "support_item.read",
            "support_item.record",
            "support_item.verify",
            "support_item.confirm",
            "expansion_review.read",
            "expansion_review.manage",
            "tool.read",
        )

        def operations_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            del resource
            if action.startswith(("metric.", "analysis.issue.")):
                return preview_governance_authorize(request, organization_id, action, credentials)
            return case_authorize(request, organization_id, action, credentials)

        def read_inventory_rule_summary(
            context: TrustedExecutionContext, rule_code: str
        ) -> str | None:
            rule_ctx = context.model_copy(
                update={"resource_id": organization_id, "action": "business_rule.read"}
            )
            page = ontology_service.list_rules(
                rule_ctx, status=None, query=rule_code, cursor=None, limit=10
            )
            for item in page.items:
                if item.name == rule_code and item.status == ObjectStatus.PUBLISHED.value:
                    return (
                        f"规则 {item.name}（v{item.version}）：{item.description}；"
                        f"输入：{item.inputs_text}；输出：{item.outputs_text}"
                    )
            return None

        def recommend_with_real_model(
            context: TrustedExecutionContext,
            fact: InventoryFact,
            base_quantity: Decimal,
            reason: str | None,
        ) -> tuple[Decimal, str]:
            if real_conversation_adapter is not None:
                rule_summary = read_inventory_rule_summary(context, fact.rule_version)
                rec = real_conversation_adapter.generate_inventory_recommendation(
                    context,
                    fact,
                    base_quantity,
                    rule_summary=rule_summary,
                    reason=reason,
                )
                return rec.quantity, rec.basis
            return (
                base_quantity,
                f"按 {fact.rule_version}：安全库存 {decimal_text(fact.safety_stock)}{fact.unit}"
                f" − 当前可用 {decimal_text(fact.current_stock)}{fact.unit}；"
                f"近 7 天日均销售 {decimal_text(fact.daily_sales)}{fact.unit}。",
            )

        importing_historical_inventory_approval: ContextVar[bool] = ContextVar(
            "importing_historical_inventory_approval", default=False
        )

        def on_inventory_approval_created(
            context: TrustedExecutionContext,
            approval: ApprovalView,
            fact: InventoryFact,
        ) -> tuple[UUID, UUID] | None:
            if importing_historical_inventory_approval.get():
                return None
            grant_for_principal(
                context.initiator_id,
                inventory_flow_application_id,
                ("application.run",),
            )
            run_ctx = context.model_copy(
                update={
                    "resource_id": inventory_flow_application_id,
                    "action": "application.run",
                }
            )
            created_run = service.create(
                run_ctx,
                CreateRunRequest(
                    application_id=inventory_flow_application_id,
                    manifest_id=inventory_flow_manifest_id,
                    input=RunInput1(
                        text=(
                            f"库存调拨审批 {approval.approval_number}："
                            f"{fact.product_name} {approval.quantity}{approval.unit}"
                        ),
                        variables={},
                        resource_ids=[],
                    ),
                    purpose=create_request.purpose,
                    deadline_at=max(
                        approval.valid_until, datetime.now(UTC) + timedelta(minutes=10)
                    ),
                ),
                f"inv-approval-run-{approval.approval_id}",
            )
            run_id = created_run.run_id
            wait_id = uuid5(approval.approval_id, "inventory-approval-wait")
            scope = RunScope(environment_id, organization_id, run_id)
            with service.engine.begin() as conn:
                set_scope(conn, scope)
                existing_wait = conn.scalar(
                    text(
                        "SELECT 1 FROM runtime.wait WHERE environment_id=:env "
                        "AND organization_id=:org AND run_id=:run AND wait_id=:wait_id"
                    ),
                    {
                        "env": environment_id,
                        "org": organization_id,
                        "run": run_id,
                        "wait_id": wait_id,
                    },
                )
            if existing_wait is None:
                service.activate(scope, int(created_run.version), authorized=True)
                lease = service.claim_step(
                    scope,
                    "inventory-approval",
                    worker_record.principal.principal_id,
                    120,
                )
                if lease is None:
                    raise RuntimeError("无法认领库存审批步骤租约")
                wait_doc = WaitResult.model_validate(
                    {
                        "schema_version": "1.0.0",
                        "environment_id": environment_id,
                        "organization_id": organization_id,
                        "run_id": run_id,
                        "step_id": lease.step_id,
                        "wait_id": wait_id,
                        "version": "1",
                        "kind": WaitKind.HUMAN,
                        "status": RunWaitStatus.Pending,
                        "object_id": approval.approval_id,
                        "object_version": approval.version,
                        "parameter_hash": approval.parameter_digest,
                        "responsible_principal_id": approval.approver_id,
                        "responsible_role": "供应链审批岗位",
                        "expires_at": approval.valid_until,
                        "wake_condition_ref": "inventory-approval-review",
                        "question": {
                            "question_type": "CONFIRM_ACTION",
                            "prompt_text": (
                                f"审批库存调拨申请 {approval.approval_number}："
                                f"{fact.product_name}（{fact.store_name}）"
                                f"调拨 {approval.quantity} {approval.unit}，"
                                f"金额 ¥{approval.amount}，理由：{approval.reason}"
                            ),
                            "object_ref": str(approval.approval_id),
                            "parameter_hash": approval.parameter_digest,
                            "expires_at": approval.valid_until,
                        },
                        "answer_schema": None,
                        "source_ref": f"inventory_approval/{approval.approval_id}",
                        "decision_ref": None,
                        "resolution_ref": None,
                        "evidence_refs": [],
                    }
                )
                service.persist_wait(lease, wait_doc, lease.run_version)

            grant_for_principal(context.initiator_id, run_id, ("run.read",))
            grant_for_principal(approval.approver_id, run_id, ("run.read",))
            grant_for_principal(approval.approver_id, wait_id, ("wait.decide",))

            authenticated = wire_authenticated.get()
            if authenticated is not None:
                grant_for_principal(context.executor_id, organization_id, ("case.create",))
                case_ctx = identity.authorize(
                    authenticated,
                    AccessRequest(
                        environment_id=environment_id,
                        organization_id=organization_id,
                        resource_id=organization_id,
                        action="case.create",
                        purpose=context.purpose,
                    ),
                )
                case_view = workbench.create(
                    CaseOpenRequest(
                        mode="reminder",
                        title=f"库存调拨审批 {approval.approval_number} · {fact.product_name}",
                        business_key=f"inventory-approval:{approval.approval_id}",
                        owner_id=approval.approver_id,
                        priority="High",
                        deadline_at=approval.valid_until,
                        receiver_role="供应链审批岗位",
                        source_refs=[
                            f"inventory_approval/{approval.approval_id}",
                            f"runtime_run/{run_id}",
                        ],
                        source_case_ref=fact.case_number,
                        profile=ReminderProfile(
                            mode="reminder",
                            rule_ref=f"inventory_approval/{approval.approval_id}",
                            trigger_key=approval.approval_number,
                            priority_reason=approval.reason,
                        ),
                        work_items=[
                            CaseWorkItemSpec(
                                owner_id=approval.approver_id,
                                title=(
                                    f"R03 人工审批 {approval.approval_number}"
                                    f"（{fact.product_name} {approval.quantity}{approval.unit}）"
                                ),
                                required=True,
                                deadline_at=approval.valid_until,
                            )
                        ],
                    ),
                    f"case-inv-approval-{approval.approval_id}",
                    authenticated,
                    case_ctx,
                )
                with case_engine.begin() as conn:
                    conn.execute(
                        text(
                            "SELECT set_config('senly.environment_id',:env,true),"
                            "set_config('senly.organization_id',:org,true)"
                        ),
                        {"env": str(environment_id), "org": str(organization_id)},
                    )
                    conn.execute(
                        text(
                            "INSERT INTO cases.case_run"
                            "(environment_id,organization_id,case_id,run_id,created_at,created_by) "
                            "VALUES(:env,:org,:case_id,:run_id,:created_at,:created_by) "
                            "ON CONFLICT DO NOTHING"
                        ),
                        {
                            "env": environment_id,
                            "org": organization_id,
                            "case_id": case_view.case_id,
                            "run_id": run_id,
                            "created_at": datetime.now(UTC),
                            "created_by": context.executor_id,
                        },
                    )
                grant_case_tree(
                    case_view.case_id,
                    read_principals=(context.initiator_id,),
                    actor_principals=(context.executor_id, approval.approver_id),
                )
                if case_view.status == "AwaitingAssignment":
                    assign_ctx = identity.authorize(
                        authenticated,
                        AccessRequest(
                            environment_id=environment_id,
                            organization_id=organization_id,
                            resource_id=case_view.case_id,
                            action="case.assign",
                            purpose=context.purpose,
                        ),
                    )
                    workbench.assign(
                        case_view.case_id,
                        CaseAssignInput(
                            receiver_id=approval.approver_id,
                            receiver_role="供应链审批岗位",
                            deadline_at=approval.valid_until,
                            reason=f"系统分派 R03 库存调拨审批 {approval.approval_number}",
                        ),
                        f"assign-case-inv-{approval.approval_id}",
                        case_view.version,
                        authenticated,
                        assign_ctx,
                    )
            return run_id, wait_id

        with operations_engine.begin() as ops_conn:
            ops_conn.execute(
                text(
                    "SELECT set_config('senly.environment_id', :env, true), "
                    "set_config('senly.organization_id', :org, true)"
                ),
                {"env": str(environment_id), "org": str(organization_id)},
            )
            max_approval_seq = ops_conn.scalar(
                text(
                    "SELECT COALESCE("
                    "MAX(NULLIF(substring(approval_number FROM '([0-9]+)$'), '')::int), 248"
                    ") FROM operations.approval_application "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": str(environment_id), "org": str(organization_id)},
            )
        initial_approval_seq = max(0, int(max_approval_seq or 248) - 248)

        def read_simulated_metric_definitions(
            context: TrustedExecutionContext, snapshot: MetricSnapshot, codes: tuple[str, ...]
        ) -> dict[str, SemanticMetricView]:
            definitions = semantics_service.read_published_metrics(context, codes)
            for aggregate in snapshot.metrics:
                if aggregate.code not in codes:
                    continue
                definition = definitions.get(aggregate.code)
                if definition is None:
                    raise OperationsFailure(
                        409, "METRIC_DEFINITION_UNPUBLISHED", "当前指标没有生效定义"
                    )
                if (
                    definition.formula.replace("−", "-") != aggregate.formula.replace("−", "-")
                    or definition.unit != aggregate.unit
                    or definition.source_ref != "SRC-SALES"
                    or definition.source_version != f"erp-sales-{snapshot.metric_version}"
                    or definition.timezone != "Asia/Shanghai"
                    or definition.time_boundary != "自然日 00:00:00 至 23:59:59"
                    or definition.currency != "CNY"
                ):
                    raise OperationsFailure(
                        409, "METRIC_DEFINITION_INCOMPATIBLE", "当前来源没有获准指标的计算口径"
                    )
            return definitions

        def explain_metric_cb(
            context: TrustedExecutionContext, report_context: dict[str, Any]
        ) -> dict[str, Any]:
            if real_conversation_adapter is None:
                raise RuntimeError("真实大模型适配通道未就绪，无法生成经营指标解读")
            return real_conversation_adapter.explain_metric_report(context, report_context)

        def on_analysis_issue_created(
            context: TrustedExecutionContext, issue_view: AnalysisIssueView
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                return
            grant_for_principal(context.executor_id, organization_id, ("case.create",))
            case_ctx = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=organization_id,
                    action="case.create",
                    purpose=context.purpose,
                ),
            )
            due_dt = datetime.combine(
                issue_view.due_date, datetime.max.time().replace(microsecond=0), tzinfo=UTC
            )
            case_view = workbench.create(
                CaseOpenRequest(
                    mode="reminder",
                    title=f"经营异常核查 {issue_view.issue_number} · {issue_view.name}"[:200],
                    business_key=f"analysis-issue:{issue_view.issue_id}",
                    owner_id=issue_view.owner_id,
                    priority="Normal",
                    deadline_at=due_dt,
                    receiver_role="运营分析负责岗位",
                    source_refs=[
                        f"analysis_issue/{issue_view.issue_id}",
                        f"metric_query/{issue_view.query_id}",
                    ],
                    source_case_ref=issue_view.issue_number,
                    profile=ReminderProfile(
                        mode="reminder",
                        rule_ref=f"analysis_issue/{issue_view.issue_id}",
                        trigger_key=issue_view.metric_code,
                        priority_reason=issue_view.hypothesis,
                    ),
                    work_items=[
                        CaseWorkItemSpec(
                            owner_id=issue_view.owner_id,
                            title=(
                                f"核查指标 {issue_view.metric_code}（{issue_view.scope}）"[:200]
                            ),
                            required=True,
                            deadline_at=due_dt,
                        )
                    ],
                ),
                f"case-issue-{issue_view.issue_id}",
                authenticated,
                case_ctx,
            )
            grant_case_tree(
                case_view.case_id,
                read_principals=(context.initiator_id,),
                actor_principals=(
                    context.executor_id,
                    issue_view.owner_id,
                    environment.identity.principal.principal_id,
                ),
            )

        simulated_inventory = SimulatedInventorySource()
        operations_service = install_operations(
            app,
            engine=operations_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            metric_source=SimulatedMetricSource(),
            inventory_source=simulated_inventory,
            approval_authority=SimulationApprovalAuthority(
                environment.identity.principal.principal_id,
                environment.identity.principal.display_name,
                initial_submissions=initial_approval_seq,
            ),
            authorize=operations_authorize,
            display_name=domain_display_name,
            principal_name=principal_display_names.get,
            recommendation_advisor=recommend_with_real_model,
            on_approval_created=on_inventory_approval_created,
            approval_runtime_link=approval_runtime_link,
            metric_explainer=(None if real_conversation_adapter is None else explain_metric_cb),
            metric_definitions=(read_simulated_metric_definitions
                                if settings.preview_accounts else None),
            on_issue_created=on_analysis_issue_created,
        )
        operations_service_ref.append(operations_service)

        def explain_replenishment_cb(
            context: TrustedExecutionContext, plan_context: dict[str, Any]
        ) -> dict[str, Any]:
            if real_conversation_adapter is None:
                raise RuntimeError("真实大模型适配通道未就绪，无法生成补货方案解释")
            return real_conversation_adapter.explain_replenishment_plan(context, plan_context)

        def read_replenishment_fulfillment(
            context: TrustedExecutionContext, approval_id: UUID
        ) -> str | None:
            authenticated = wire_authenticated.get()
            if authenticated is None or authenticated.principal_id != context.executor_id:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "当前履约读取需要有效身份")
            read_context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=context.organization_id,
                    action="fulfillment.record.read",
                    purpose=context.purpose,
                ),
            )
            return fulfillment_service_ref[0].read_fulfillment_id_for_approval(
                read_context, approval_id
            )

        def on_replenishment_adopted(
            context: TrustedExecutionContext, plan_view: PlanView, body: PlanAdoptInput
        ) -> tuple[str, str | None]:
            if body.approval_id is None:
                raise ReplenishmentFailure(
                    409, "REPLENISHMENT_APPROVAL_REQUIRED", "请提交原审批并选择对应审批记录"
                )
            authenticated = wire_authenticated.get()
            if authenticated is None or authenticated.principal_id != context.executor_id:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "当前审批读取需要有效身份")
            approval_context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=context.organization_id,
                    action="inventory.approval.read",
                    purpose=context.purpose,
                ),
            )
            approval = operations_service.get_approval(approval_context, body.approval_id)
            inventory_context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=context.organization_id,
                    action="inventory.read",
                    purpose=context.purpose,
                ),
            )
            case = operations_service.get_exception(inventory_context, approval.case_id)
            if (
                approval.status not in {ApprovalStatus.PENDING.value, ApprovalStatus.APPROVED.value}
                or approval.timeliness not in {
                    TimelinessState.AWAITING_DECISION.value, TimelinessState.VALID.value,
                }
                or approval.valid_until <= datetime.now(UTC)
                or (case.case_number, case.sku, case.store_id, approval.unit)
                != (plan_view.case_number, plan_view.sku, plan_view.store_id, plan_view.unit)
                or Decimal(approval.quantity) != plan_view.recommended_qty
                or Decimal(approval.unit_price) != Decimal(plan_view.unit_price_cny)
                or Decimal(approval.amount) != Decimal(plan_view.estimated_cost_cny)
            ):
                raise ReplenishmentFailure(
                    409, "REPLENISHMENT_APPROVAL_MISMATCH", "原审批与当前补货方案或时效不符"
                )
            return str(approval.approval_id), read_replenishment_fulfillment(
                context, approval.approval_id
            )

        install_replenishment(
            app,
            engine=replenishment_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=retail_authorize,
            plan_advisor=(None if real_conversation_adapter is None else explain_replenishment_cb),
            on_plan_adopted=on_replenishment_adopted,
            read_plan_fulfillment=read_replenishment_fulfillment,
        )
        grant_organization_actions(
            "replenishment.plan.read",
            "replenishment.plan.write",
            "replenishment.plan.adopt",
        )

        def fulfillment_authorize(
            request: Request,
            resource: UUID,
            action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            del resource
            return case_authorize(request, organization_id, action, credentials)

        def submit_fulfillment_for_run(
            domain: Fulfillment,
            request: Request,
            context: TrustedExecutionContext,
            body: SubmissionCreateInput,
            key: str,
        ) -> SubmissionView:
            if body.run_ref is None:
                raise FulfillmentFailure(422, "SUBMISSION_RUN_REQUIRED", "需要当前建单任务")
            scope, step_id, deadline_at, publication = fulfillment_submission_run(
                service, context, body.run_ref
            )
            run_context = authorize(request, scope.run_id, "run.read")
            authenticated = trusted_request_identity(request)

            def revalidate(connection: Connection) -> None:
                for authorized in (context, run_context):
                    require_current_authorization(
                        connection, identity_store, identity, authorized,
                        authorized.resource_id, authorized.action,
                        restricted_locks=True, authenticated_identity=authenticated,
                    )

            def before_dispatch(source_connection: Connection, submission: SubmissionView) -> None:
                if publication is None or submission.request_id is None:
                    raise FulfillmentFailure(
                        409, "SUBMISSION_PUBLICATION_REQUIRED", "建单步骤缺少已发布的动作版本"
                    )
                with service.engine.begin() as runtime_connection:
                    run = service.stream.locked_run(runtime_connection, scope)
                    revalidate(runtime_connection)
                    if run["status"] != "Running" or deadline_at <= datetime.now(UTC):
                        raise FulfillmentFailure(
                            409, "SUBMISSION_RUN_INACTIVE", "建单任务当前不可执行"
                        )
                record_dispatch(
                    source_connection,
                    scope,
                    publication,
                    step_id=step_id,
                    action_id=UUID(submission.request_id),
                    business_key=submission.idempotency_key,
                    parameter_hash=submission.parameter_digest,
                    approval_ref=UUID(submission.approval_id),
                    source_request_id=submission.request_number,
                )

            result = domain.create_submission(
                context, body, key, body.run_ref, before_dispatch=before_dispatch,
            )
            if result.state is SubmissionState.UNKNOWN:
                wait_id, created = persist_fulfillment_unknown(
                    domain, service, context, scope, step_id, deadline_at, result,
                    worker_id=worker_record.principal.principal_id,
                    revalidate=revalidate,
                )
                if created:
                    grant(wait_id, "wait.reconcile")
                    grant(UUID(cast(str, result.request_id)), "result.read")
            elif result.state is SubmissionState.ACCEPTED and result.run_ref == body.run_ref:
                request_id = persist_fulfillment_acceptance(
                    service, scope, step_id, result,
                    worker_id=worker_record.principal.principal_id,
                    revalidate=revalidate,
                )
                if request_id is not None:
                    grant(request_id, "result.read")
            return result

        def on_submission_accepted(
            context: TrustedExecutionContext, submission: SubmissionView
        ) -> None:
            if submission.state is not SubmissionState.ACCEPTED or submission.document is None:
                return
            if not fulfillment_service_ref:
                return
            ff = fulfillment_service_ref[0]
            doc = submission.document
            read_ff_ctx = context.model_copy(
                update={"resource_id": organization_id, "action": "fulfillment.record.read"}
            )
            existing_ff = ff.list_fulfillments(
                read_ff_ctx, status=None, query=doc.document_number, cursor=None, limit=10
            )
            if any(item.document_number == doc.document_number for item in existing_ff.items):
                return
            create_ctx = context.model_copy(
                update={"resource_id": organization_id, "action": "fulfillment.record.create"}
            )
            fv = ff.create_fulfillment(
                create_ctx,
                FulfillmentCreateInput(
                    document_number=doc.document_number,
                    warehouse="广州中心仓",
                    ordered_quantity=Decimal(submission.quantity),
                    expected_arrival=doc.issued_at + timedelta(hours=24),
                    source_system="SIMULATED-WMS",
                    responsible_id=str(context.executor_id),
                    responsible_name=principal_display_names.get(
                        context.executor_id, "测试业务员工"
                    ),
                ),
                f"sim-wms-reg-{doc.document_number}",
            )
            if int(fv.source_version) < 1:
                ingest_ctx = context.model_copy(
                    update={
                        "resource_id": UUID(fv.fulfillment_id),
                        "action": "fulfillment.record.ingest",
                    }
                )
                ff.ingest_event(
                    ingest_ctx,
                    UUID(fv.fulfillment_id),
                    SourceEventInput(
                        source_event_id=f"WMS-SHIP-{doc.document_number}",
                        source_version=1,
                        kind="shipped",
                        shipped_quantity=Decimal(submission.quantity),
                        received_quantity=None,
                        occurred_at=doc.issued_at,
                        detail="SIMULATED-WMS 广州中心仓已拣货出库并开始配送",
                        source_system="SIMULATED-WMS",
                        quality_state="Pending",
                        quality_note=None,
                        payload={
                            "document_number": doc.document_number,
                            "warehouse": "广州中心仓",
                        },
                    ),
                    f"sim-wms-ship-{doc.document_number}",
                )
                ops_ctx = context.model_copy(
                    update={"resource_id": UUID(submission.case_id), "action": "inventory.read"}
                )
                operations_service.sync_exception_status(
                    ops_ctx, UUID(submission.case_id), InventoryStatus.SOURCE_ACCEPTED
                )

        def on_fulfillment_updated(
            context: TrustedExecutionContext, fv: FulfillmentView
        ) -> None:
            if fv.case_id is None:
                return
            next_status = {
                FulfillmentStatus.COMPLETED: InventoryStatus.COMPLETED,
                FulfillmentStatus.PARTIALLY_RECEIVED: InventoryStatus.PARTIALLY_FULFILLED,
                FulfillmentStatus.DIFFERENCED: InventoryStatus.PARTIALLY_FULFILLED,
                FulfillmentStatus.RECEIVED: InventoryStatus.SOURCE_ACCEPTED,
            }.get(fv.status)
            if next_status is None:
                return
            ops_ctx = context.model_copy(
                update={"resource_id": UUID(fv.case_id), "action": "inventory.read"}
            )
            operations_service.sync_exception_status(
                ops_ctx, UUID(fv.case_id), next_status
            )

        document_source = SimulatedDocumentSource()
        fulfillment = install_fulfillment(
            app,
            engine=fulfillment_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authority=OperationsSubmissionAuthority(fulfillment_engine),
            source=document_source,
            run_states=DatabaseRunStateReader(),
            authorize=fulfillment_authorize,
            submit_for_run=submit_fulfillment_for_run,
            display_name=domain_display_name,
            principal_name=principal_display_names.get,
            on_submission_accepted=on_submission_accepted,
            on_fulfillment_updated=on_fulfillment_updated,
        )
        fulfillment_service_ref.append(fulfillment)

        def budget_authorize(
            connection: Connection,
            context: TrustedExecutionContext,
            resource: UUID,
            action: str,
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "预算事务需要可信登录身份")
            require_current_authorization(
                connection,
                identity_store,
                identity,
                context,
                resource,
                action,
                restricted_locks=True,
                authenticated_identity=authenticated,
            )

        budgets = BudgetApprovalService(model_engine, budget_authorize)

        def access_grant_source(request: Request, action: str) -> SourceAccess:
            header = request.headers.get("Authorization")
            if header is not None:
                scheme, token = get_authorization_scheme_param(header)
                if scheme.lower() != "bearer" or not token:
                    raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "请求需要有效身份")
                authenticated, context = case_authorize(
                    request, organization_id, action,
                    HTTPAuthorizationCredentials(scheme=scheme, credentials=token),
                )
                return SourceAccess(context, authenticated, None)
            access = authorize_browser_access_grant(request, identity=identity, action=action)
            wire_authenticated.set(access.identity)
            return access

        def read_access_grant_budget(
            connection: Connection, context: TrustedExecutionContext, budget_id: UUID
        ) -> BudgetScopeView:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "预算事务需要可信登录身份")
            budget_context = identity.authorize(
                authenticated,
                AccessRequest(
                    environment_id=context.environment_id,
                    organization_id=context.organization_id,
                    resource_id=budget_id,
                    action="budget_scope.read",
                    purpose=context.purpose,
                    delegation_id=context.delegation_id,
                ),
            )
            return budgets.scope_in_transaction(connection, budget_context, budget_id)

        grant_verify_app = uuid5(organization_id, "access-grant-verification")
        grant_verify_manifest = uuid5(grant_verify_app, "manifest-v1")
        grant_verification = AccessGrantVerificationScheduler(
            RunService(
                StreamStore(tooling_engine, model_results, timedelta(hours=1)),
                SimulatedAccessGrantVerificationManifest(grant_verify_app, grant_verify_manifest),
                mode="SIMULATED",
            ),
            grant_verify_app,
            grant_verify_manifest,
        )
        access_grants = AccessGrantService(
            tooling_engine,
            AccessGrantAuthority(directory, assets, read_access_grant_budget),
            AuditStore(identity_schemas),
            policies,
            grant_verification,
        )
        access_grant_consumer = AccessGrantConsumer(access_grants)
        external_tls = (
            create_default_context(cafile=str(settings.external_ca_file))
            if settings.external_ca_file is not None
            else create_default_context()
        )
        tooling_service = install_tooling(
            app,
            engine=tooling_engine,
            audit=AuditStore(identity_schemas),
            policies=policies,
            authorize=context_authorize,
            openapi_provider=app.openapi,
            display_name=domain_display_name,
            grant_consumer=access_grant_consumer,
            approved_external_read_urls=settings.tool_read_endpoint,
            approved_external_mcp_urls=settings.tool_mcp_endpoint,
            external_ssl_context=external_tls,
        )

        developer_governance_actions = (
            "harness.read", "harness.profile.write", "harness.hook.manage",
            "harness.eval.manage", "plugin.market.read", "plugin.package.create",
            "plugin.package.inspect", "plugin.package.scan", "plugin.installation.read",
            "plugin.mcp.read", "plugin.credential.read",
        )
        reviewer_governance_actions = (
            "harness.hook.mandatory.manage", "harness.sandbox.reclaim", "harness.eval.review",
            "harness.profile.publish", "harness.profile.bind", "plugin.package.approve",
            "plugin.installation.write", "plugin.disable.global", "plugin.disable.organization",
            "plugin.mcp.review", "plugin.credential.write", "plugin.credential.test",
            "ontology.lineage.revalidate",
        )

        def upgrade_authorize(
            request: Request, resource: UUID, action: str,
            credentials: HTTPAuthorizationCredentials | None,
        ) -> tuple[AuthenticatedIdentity, TrustedExecutionContext]:
            authenticated, context = preview_governance_authorize(
                request, resource, action, credentials,
            )
            if authenticated.transport == "SESSION" and request.method not in {
                "GET", "HEAD", "OPTIONS",
            }:
                identity.verify_cookie_write(request, authenticated)
            return authenticated, context

        def harness_authorize(request: Request, key: UUID, action: str) -> TrustedExecutionContext:
            return upgrade_authorize(request, key, action, None)[1]

        def plugin_authorize(
            request: Request, credentials: HTTPAuthorizationCredentials | None,
            key: UUID, action: str,
        ) -> PackageActor:
            authenticated, context = upgrade_authorize(request, key, action, credentials)
            current = identity.read_current(authenticated)
            active_actions = {
                grant.action for grant in current.grants
                if (grant.environment_id, grant.organization_id) == (
                    context.environment_id, context.organization_id,
                ) and grant.revoked_at is None
                and grant.valid_from <= context.checked_at < grant.valid_until
            }
            positions = frozenset(
                item.position_id for item in current.memberships
                if (item.environment_id, item.organization_id) == (
                    context.environment_id, context.organization_id,
                ) and item.valid_from <= context.checked_at
                and (item.valid_until is None or context.checked_at < item.valid_until)
            )
            if authenticated.transport == "SESSION":
                positions = frozenset({current_scope(request).position_id})
            return PackageActor(
                context=context, position_ids=positions,
                can_develop="plugin.package.create" in active_actions,
                can_review="plugin.package.approve" in active_actions,
            )

        plugin_key_path = private / "plugin-signing-key"
        plugin_vault_path = private / "plugin-vault-key"
        if not settings.resume:
            write_private(plugin_key_path, Ed25519PrivateKey.generate().private_bytes_raw())
            write_private(plugin_vault_path, os.urandom(32))
        definitions = DefinitionService(assets, model_schemas)

        def resolve_plugin_materials(
            context: TrustedExecutionContext, revision_id: UUID, manifest: ManifestInput,
        ) -> PackageMaterials:
            with scoped_transaction(assets_engine, context) as connection:
                access = asset_transaction_authority(
                    connection, context, revision_id, "asset_revision.read",
                )
            published = assets.read_published(access, revision_id, "SKILL")
            file = definitions.skill_file(
                access, published.revision.asset_id, published.revision.revision,
                manifest.entrypoint,
            )
            names = {item.root for item in manifest.mcp_tool_refs}
            declarations = []
            if names:
                gateway = app.state.mcp_gateway
                for registered in gateway.list_services(context):
                    if (
                        registered.status != "Active"
                        or registered.endpoint not in settings.tool_mcp_endpoint
                    ):
                        continue
                    discovered = asyncio.run(gateway.discover_snapshot(
                        context, registered.service_id, {},
                    ))
                    declarations.extend(tool for tool in discovered.tools if tool.name in names)
                if len(declarations) != len(names) or {tool.name for tool in declarations} != names:
                    raise IdentityFailure(
                        422, "PLUGIN_MCP_REFERENCE_UNAVAILABLE",
                        "插件工具需要唯一的已登记 MCP 能力",
                    )
            return PackageMaterials(
                file.content if file is not None else None, tuple(declarations),
            )

        def harness_can_read_evaluation(
            request: Request, context: TrustedExecutionContext,
            evaluation_id: UUID, application_id: UUID,
        ) -> bool:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                authorization = request.headers.get("Authorization", "")
                scheme, _, token = authorization.partition(" ")
                credentials = (
                    HTTPAuthorizationCredentials(scheme=scheme, credentials=token)
                    if scheme and token else None
                )
                authenticated = identity.authenticate(request, credentials)
            current = identity.read_current(authenticated)
            for resource, action in (
                (evaluation_id, "evaluation.read"),
                (application_id, "application.read"),
            ):
                decision = identity.check_authorization(
                    current,
                    AccessRequest(
                        environment_id=context.environment_id,
                        organization_id=context.organization_id,
                        resource_id=resource,
                        action=action,
                        purpose=context.purpose,
                        delegation_id=context.delegation_id,
                    ),
                    identity.store.read_identity,
                )
                if not isinstance(decision, TrustedExecutionContext):
                    if settings.preview_accounts:
                        fallback = identity.check_authorization(
                            current,
                            AccessRequest(
                                environment_id=context.environment_id,
                                organization_id=context.organization_id,
                                resource_id=context.organization_id,
                                action=action,
                                purpose=context.purpose,
                                delegation_id=context.delegation_id,
                            ),
                            identity.store.read_identity,
                        )
                        if isinstance(fallback, TrustedExecutionContext):
                            continue
                    return False
            return True

        harness_store = HarnessStore(harness_engine)
        service.harness = RuntimeHarness(
            service.stream, HookLedger(AuditStore(identity_schemas)),
            audit_policy.retention_policy_id,
        )
        sandbox_root = settings.output / "harness-sandboxes"
        sandbox_root.mkdir(mode=0o700, exist_ok=settings.resume)
        app.include_router(harness_routes(
            harness_store, harness_authorize,
            sandbox_executor=SimulatedSandboxJobs(
                harness_engine, SimulatedIsolation(sandbox_root),
                mode="SIMULATED",
            ),
            review_assets=assets,
            can_read_evaluation=harness_can_read_evaluation,
        ))
        packages = PluginPackages(
            plugins_engine, Ed25519PrivateKey.from_private_bytes(read_private(plugin_key_path)),
            resolve_plugin_materials, frozenset(settings.tool_mcp_endpoint),
        )
        installations = PluginInstallations(
            packages, AuditStore(identity_schemas),
            lambda _connection, _context: audit_policy.retention_policy_id,
        )

        def pin_positions(context: TrustedExecutionContext) -> frozenset[UUID]:
            authenticated = wire_authenticated.get()
            if authenticated is None or authenticated.principal_id != context.executor_id:
                raise PermissionError("插件准入需要可信的当前执行身份")
            record = identity.read_current(authenticated, include_grants=False)
            return frozenset(
                member.position_id for member in record.memberships
                if (member.environment_id, member.organization_id) == (
                    context.environment_id, context.organization_id,
                ) and member.valid_from <= context.checked_at
                and (member.valid_until is None or context.checked_at < member.valid_until)
            )

        service.plugins = PluginRuntimeGate(installations, pin_positions)
        credential_bindings = CredentialBindings(
            packages, SecretVault(read_private(plugin_vault_path)), "SIMULATED-PLUGIN-KEY",
            frozenset(settings.plugin_idp_endpoint),
        )
        broker = OAuthBroker(frozenset(settings.plugin_idp_endpoint), external_tls)
        mcp_drifts = McpDrifts(installations)
        mcp_gateway = app.state.mcp_gateway

        async def employee_assertion(context: TrustedExecutionContext) -> SecretStr:
            authenticated = wire_authenticated.get()
            if authenticated is None or authenticated.principal_id != context.initiator_id:
                raise IdentityFailure(403, "OBO_DELEGATION_DENIED", "员工委托身份不可用")
            record = identity.read_current(authenticated, include_grants=False)
            current = identity.authorize(authenticated, AccessRequest(
                environment_id=context.environment_id, organization_id=context.organization_id,
                resource_id=context.resource_id, action=context.action, purpose=context.purpose,
            ))
            if record.principal.kind != Kind.EMPLOYEE or current.executor_id != context.executor_id:
                raise IdentityFailure(403, "OBO_DELEGATION_DENIED", "员工委托权限已变化")
            return SecretStr(environment.token(
                sub=authenticated.subject,
                exp=(datetime.now(UTC) + timedelta(seconds=30)).timestamp(),
            ))

        async def test_plugin_credential(
            actor: PackageActor, plugin_id: UUID, audience: str, scope: str,
        ) -> None:
            if audience not in settings.tool_mcp_endpoint:
                raise IdentityFailure(422, "PLUGIN_AUDIENCE_NOT_ALLOWED", "测试目标必须为获准端点")
            service_id = mcp_drifts.approved_destination(actor.context, plugin_id, audience)
            binding, secret = credential_bindings.read_for_execution(
                tooling_engine, actor.context, plugin_id,
            )

            async def verify_connection(token: SecretStr) -> None:
                await mcp_gateway.test_delegated_connection(actor.context, service_id, token)

            await broker.execute(
                binding, secret, audience, frozenset({scope}),
                lambda: employee_assertion(actor.context), verify_connection,
            )

        async def governed_mcp_call(context, service_id, endpoint, mode, send):
            stored = mcp_drifts.baseline(context, service_id)
            if stored is None:
                return None
            installation_id = stored["installation_id"]
            with scoped_transaction(plugins_engine, context) as connection:
                current = installations.require_active(connection, context, installation_id)
            await mcp_drifts.verify_remote(
                context, service_id, lambda: mcp_gateway.discover_snapshot(context, service_id, {}),
                block_call=True,
            )
            binding, secret = credential_bindings.read_for_execution(
                tooling_engine, context, current.plugin_id,
            )

            async def final_dispatch(token: SecretStr):
                with installations.hold_outbound(context, installation_id, current.version):
                    return await send(token)

            delegated_scope = "mcp.write" if mode.value == "Write" else "mcp.read"
            return await broker.execute(
                binding, secret, endpoint, frozenset({delegated_scope}),
                lambda: employee_assertion(context), final_dispatch,
            )

        def resolve_plugin_organization_name(context: TrustedExecutionContext) -> str | None:
            with identity_store.transaction() as connection:
                payload = connection.scalar(
                    select(directory.resource.c.payload).where(
                        directory.resource.c.environment_id == context.environment_id,
                        directory.resource.c.organization_id == context.organization_id,
                        directory.resource.c.resource_kind == "organizations",
                        directory.resource.c.resource_id == context.organization_id,
                    )
                )
            if isinstance(payload, dict):
                definition = payload.get("definition")
                if isinstance(definition, dict):
                    name = definition.get("name")
                    if isinstance(name, str) and name.strip():
                        return name.strip()
            return None

        mcp_gateway.governed_call = governed_mcp_call
        app.include_router(plugin_routes(
            plugin_authorize, packages, installations, credential_bindings,
            gateway=mcp_gateway, test_credential=test_plugin_credential,
            resolve_organization_name=resolve_plugin_organization_name,
        ))

        from senly.ontology.dispatch import OntologyDispatch
        from starlette.responses import Response as StarletteResponse

        ontology_dispatch = OntologyDispatch(service, tooling_service)
        app.state.ontology_dispatch = ontology_dispatch
        app.state.ontology_dispatch_background = (
            settings.ontology_dispatch_worker_subject is not None
        )

        def grant_for_subject(
            subject: str, resource_id: UUID, actions: tuple[str, ...],
            *, preserve_revocation: bool = False,
        ) -> None:
            grant_subject_resources(subject, [(resource_id, action) for action in actions],
                                    preserve_revocation=preserve_revocation)

        def grant_subject_resources(
            subject: str, permissions: list[tuple[UUID, str]], *, preserve_revocation: bool = False,
        ) -> None:
            for resource_id, action in permissions:
                preview_resource_actions.setdefault(resource_id, set()).add(action)
            resolved_subject = preview_subjects.get(subject, subject)
            with identity_store.transaction() as conn:
                record = identity_store.read_identity_in_transaction(
                    conn, environment.identity.issuer, resolved_subject, restricted_locks=True
                )
                if record is None:
                    return
                current = datetime.now(UTC)
                existing = {
                    (item.resource_id, item.action)
                    for item in record.grants
                    if item.revoked_at is None or preserve_revocation
                }
                additions: list[ResourceGrant] = []
                for resource_id, action in dict.fromkeys(permissions):
                    if (resource_id, action) not in existing:
                        additions.append(
                            ResourceGrant(
                                environment_id=environment_id,
                                organization_id=organization_id,
                                resource_id=resource_id,
                                action=action,
                                purpose=create_request.purpose,
                                grant_id=uuid4(),
                                approval_ref=uuid4(),
                                valid_from=current - timedelta(minutes=1),
                                valid_until=current + policy_validity,
                                revoked_at=None,
                            )
                        )
                if not additions:
                    return
                for item in additions:
                    conn.execute(
                        insert(identity_store.grant).values(
                            **item.model_dump(), principal_id=record.principal.principal_id
                        )
                    )
                new_policy_version = int(record.policy_version) + 1
                conn.execute(
                    update(identity_store.principal)
                    .where(
                        identity_store.principal.c.environment_id == environment_id,
                        identity_store.principal.c.principal_id == record.principal.principal_id,
                    )
                    .values(policy_version=new_policy_version)
                )
                conn.execute(
                    update(identity_store.scope)
                    .where(
                        identity_store.scope.c.environment_id == environment_id,
                        identity_store.scope.c.principal_id == record.principal.principal_id,
                    )
                    .values(policy_version=new_policy_version)
                )
                if resolved_subject == environment.identity.subject:
                    refreshed = identity_store.read_identity_in_transaction(
                        conn, environment.identity.issuer, resolved_subject
                    )
                    if refreshed is not None:
                        environment.identity = refreshed

        def delegate_evaluation_for_worker(
            initiator_subject: str, evaluation_id: UUID, run_id: UUID
        ) -> None:
            if settings.evaluation_worker_subject is None:
                return
            worker_subject = settings.evaluation_worker_subject
            eval_actions = (
                "evaluation.execute", "evaluation.run", "application.read",
                "project.read", "asset_revision.read", "asset_content.read", "run.read",
            )
            with identity_store.transaction() as conn:
                initiator = identity_store.read_identity_in_transaction(
                    conn, environment.identity.issuer, initiator_subject, restricted_locks=True
                )
                worker_rec = identity_store.read_identity_in_transaction(
                    conn, environment.identity.issuer, worker_subject, restricted_locks=True
                )
                if initiator is None or worker_rec is None:
                    return
                now = datetime.now(UTC)
                allowed_set = set(eval_actions)
                resource_ids = tuple(dict.fromkeys([
                    evaluation_id,
                    run_id,
                    *(
                        item.resource_id for item in initiator.grants
                        if item.revoked_at is None and item.action in allowed_set
                    ),
                ]))
                existing_worker = {
                    (item.resource_id, item.action)
                    for item in worker_rec.grants
                    if item.revoked_at is None
                }
                for rid in resource_ids:
                    for act in eval_actions:
                        if (rid, act) not in existing_worker and (
                            rid in {evaluation_id, run_id}
                            or any(
                                g.resource_id == rid and g.action == act and g.revoked_at is None
                                for g in initiator.grants
                            )
                        ):
                            conn.execute(
                                insert(identity_store.grant).values(
                                    **ResourceGrant(
                                        environment_id=environment_id,
                                        organization_id=organization_id,
                                        resource_id=rid,
                                        action=act,
                                        purpose=create_request.purpose,
                                        grant_id=uuid4(),
                                        approval_ref=uuid4(),
                                        valid_from=now - timedelta(minutes=1),
                                        valid_until=now + policy_validity,
                                        revoked_at=None,
                                    ).model_dump(),
                                    principal_id=worker_rec.principal.principal_id,
                                )
                            )
                ownership = worker_rec.service_ownership or initiator.service_ownership
                delegation = ServiceDelegation(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    delegation_id=uuid4(),
                    executor_id=worker_rec.principal.principal_id,
                    initiator_id=initiator.principal.principal_id,
                    initiator_issuer=initiator.issuer,
                    initiator_subject=initiator.subject,
                    initiator_authentication_version=initiator.authentication_version,
                    executor_authentication_version=worker_rec.authentication_version,
                    department_id=ownership.department_id if ownership else uuid4(),
                    responsible_employee_id=initiator.principal.principal_id,
                    cost_center_id=ownership.cost_center_id if ownership else uuid4(),
                    budget_scope_id=ownership.budget_scope_id if ownership else uuid4(),
                    purpose=create_request.purpose,
                    resource_ids=resource_ids,
                    actions=eval_actions,
                    valid_from=now - timedelta(minutes=1),
                    valid_until=now + policy_validity,
                    revoked_at=None,
                    approval_ref=uuid4(),
                )
                updated_delegations = [
                    *[d.model_dump(mode="json") for d in worker_rec.delegations],
                    delegation.model_dump(mode="json"),
                ]
                conn.execute(
                    update(identity_store.principal)
                    .where(
                        identity_store.principal.c.environment_id == environment_id,
                        identity_store.principal.c.principal_id
                        == worker_rec.principal.principal_id,
                    )
                    .values(
                        policy_version=int(worker_rec.policy_version) + 1,
                        delegations=updated_delegations,
                    )
                )

        @app.middleware("http")
        async def grant_creator_owned_resources(request: Request, call_next: Any) -> Any:
            response = await call_next(request)
            if not settings.preview_accounts:
                return response
            if request.method != "POST" or response.status_code not in (201, 202):
                return response
            path = request.url.path
            watched = (
                path == "/api/v1/projects"
                or path == "/api/v1/applications"
                or path == "/api/v1/model-access"
                or path == "/api/v1/asset-contents"
                or path == "/api/v1/asset-revisions"
                or path == "/api/v1/runs"
                or path == "/api/v1/evaluations"
                or (
                    path.startswith("/api/v1/applications/")
                    and (path.endswith("/debug-runs") or path.endswith("/submit"))
                )
            )
            if not watched:
                return response
            authenticated = authenticate_request(request)
            chunks: list[bytes] = []
            async for chunk in response.body_iterator:
                chunks.append(chunk)
            raw_body = b"".join(chunks)
            payload = json.loads(raw_body.decode("utf-8"))
            if isinstance(payload, dict):
                if path == "/api/v1/projects" and payload.get("project_id"):
                    grant_for_subject(
                        authenticated.subject,
                        UUID(payload["project_id"]),
                        ("project.read", "project.update_draft"),
                    )
                elif path == "/api/v1/asset-contents" and payload.get("content_id"):
                    content_id = UUID(payload["content_id"])
                    grant_for_subject(
                        authenticated.subject,
                        content_id,
                        ("asset_content.read",),
                    )
                    grant_for_subject(
                        "senly.developer",
                        content_id,
                        ("asset_content.read",),
                    )
                elif path == "/api/v1/asset-revisions" and payload.get("asset_revision_id"):
                    rev_id = UUID(payload["asset_revision_id"])
                    grant_for_subject(
                        authenticated.subject,
                        rev_id,
                        (
                            "asset_revision.read", "asset_revision.validate",
                            "asset_revision.submit", "asset_revision.review",
                            "asset_revision.publish",
                        ),
                    )
                    grant_for_subject(
                        "senly.developer",
                        rev_id,
                        ("asset_revision.read",),
                    )
                    if payload.get("asset_id"):
                        asset_id = UUID(payload["asset_id"])
                        grant_for_subject(
                            authenticated.subject,
                            asset_id,
                            ("asset_revision.read",),
                        )
                        grant_for_subject(
                            "senly.developer",
                            asset_id,
                            ("asset_revision.read",),
                        )
                elif path == "/api/v1/applications" and payload.get("application_id"):
                    grant_for_subject(
                        authenticated.subject,
                        UUID(payload["application_id"]),
                        (
                            "application.read", "application.update_draft",
                            "application.debug", "application.submit",
                            "application.publish", "application.run",
                        ),
                    )
                elif path == "/api/v1/model-access" and payload.get("access_id"):
                    access_uuid = UUID(payload["access_id"])
                    grant_for_subject(
                        authenticated.subject,
                        access_uuid,
                        ("model.access.read", "model.access.revoke"),
                    )
                    grant_for_subject(
                        "senly.governance",
                        access_uuid,
                        ("model.access.read", "model.access.approve", "model.access.revoke"),
                    )
                elif path.endswith("/submit") and payload.get("application_id"):
                    manifest_raw = payload.get("evaluation_manifest_id")
                    if manifest_raw:
                        grant_for_subject(
                            authenticated.subject,
                            UUID(manifest_raw),
                            ("evaluation.run",),
                        )
                    grant_for_subject(
                        "senly.developer",
                        UUID(payload["application_id"]),
                        ("application.read", "application.review"),
                    )
                    if payload.get("project_id"):
                        grant_for_subject(
                            "senly.developer",
                            UUID(payload["project_id"]),
                            ("project.read",),
                        )
                    defn = payload.get("definition")
                    if isinstance(defn, dict):
                        for dep in defn.get("dependency_versions", []):
                            if isinstance(dep, dict) and dep.get("resource_id"):
                                grant_for_subject(
                                    "senly.developer",
                                    UUID(dep["resource_id"]),
                                    ("asset_revision.read",),
                                )
                        for key in ("input_schema_ref", "output_schema_ref"):
                            if defn.get(key):
                                grant_for_subject(
                                    "senly.developer",
                                    UUID(defn[key]),
                                    ("asset_content.read",),
                                )
                        if defn.get("workflow_revision_ref"):
                            grant_for_subject(
                                "senly.developer",
                                UUID(defn["workflow_revision_ref"]),
                                ("asset_revision.read",),
                            )
                        policy_defn = defn.get("inference_policy")
                        if isinstance(policy_defn, dict):
                            for model_key in ("primary_model", "standby_model"):
                                model_ref = policy_defn.get(model_key)
                                if isinstance(model_ref, dict) and model_ref.get("resource_id"):
                                    grant_for_subject(
                                        "senly.developer",
                                        UUID(str(model_ref["resource_id"])),
                                        ("model.read",),
                                    )
                elif path == "/api/v1/evaluations" and payload.get("evaluation_id"):
                    eval_id = UUID(payload["evaluation_id"])
                    run_id = UUID(payload["run_id"])
                    grant_for_subject(
                        authenticated.subject,
                        eval_id,
                        (
                            "evaluation.read", "evaluation.read_snapshot",
                            "evaluation.read_samples", "evaluation.execute",
                        ),
                    )
                    grant_for_subject(
                        authenticated.subject,
                        run_id,
                        ("run.read",),
                    )
                    grant_for_subject(
                        "senly.developer",
                        eval_id,
                        ("evaluation.read", "evaluation.read_snapshot", "evaluation.read_samples"),
                    )
                    delegate_evaluation_for_worker(authenticated.subject, eval_id, run_id)
                elif (
                    path == "/api/v1/runs"
                    or (path.endswith("/debug-runs")
                        and payload.get("execution_state") != "Running")
                ) and payload.get("run_id"):
                    run_uuid = UUID(payload["run_id"])
                    permissions = [
                        (run_uuid, action) for action in ("run.read", "result.read", "usage.read")
                    ]
                    with runtime_engine.begin() as step_conn:
                        set_scope(
                            step_conn, RunScope(environment_id, organization_id, run_uuid)
                        )
                        step_ids = step_conn.execute(
                            text(
                                "SELECT step_id FROM runtime.step "
                                "WHERE environment_id=:env AND organization_id=:org "
                                "AND run_id=:run"
                            ),
                            {"env": environment_id, "org": organization_id, "run": run_uuid},
                        ).scalars().all()
                    permissions.extend((sid, "result.read") for sid in step_ids)
                    with model_engine.begin() as model_conn:
                        model_conn.execute(
                            text(
                                "SELECT set_config('senly.environment_id',:env,true),"
                                "set_config('senly.organization_id',:org,true)"
                            ),
                            {"env": str(environment_id), "org": str(organization_id)},
                        )
                        call_ids = model_conn.execute(
                            text(
                                "SELECT call_id FROM metering.model_call "
                                "WHERE environment_id=:env AND organization_id=:org "
                                "AND run_id=:run"
                            ),
                            {"env": environment_id, "org": organization_id, "run": run_uuid},
                        ).scalars().all()
                    permissions.extend((cid, "usage.read") for cid in call_ids)
                    grant_subject_resources(authenticated.subject, permissions)
            return StarletteResponse(
                content=raw_body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        @app.get("/__simulation/tools/echo", include_in_schema=False)
        def simulation_tool_echo(query: str = "", tag: str = "m2") -> dict[str, Any]:
            return {
                "ok": True,
                "query": query,
                "tag": tag,
                "source": "senly-local-http-readonly",
            }

        def invoke_workflow_tool(
            actor: TrustedExecutionContext,
            lease: JobLease,
            tool_id: str,
            arguments: dict[str, Any],
        ) -> WorkflowToolCallResult:
            read_ctx = actor.model_copy(
                update={"resource_id": UUID(int=0), "action": "tool.read"}
            )
            detail = tooling_service.tool_detail(read_ctx, tool_id)
            if detail.mode is not ToolMode.READ:
                raise AssetFailure(
                    422, "DEBUG_WORKFLOW_TOOL_UNAVAILABLE", "当前工作流仅允许调用只读工具",
                )
            invoke_ctx = actor.model_copy(
                update={"resource_id": UUID(int=0), "action": "tool.invoke"}
            )
            authenticated = wire_authenticated.get()
            actor_name = (
                domain_display_name(authenticated)
                if authenticated is not None
                else str(actor.executor_id)
            )
            call_view = asyncio.run(
                tooling_service.call_tool(
                    invoke_ctx,
                    tool_id,
                    ToolCallInput(
                        arguments=dict(arguments),
                        idempotency_key=f"wf-{lease.run_id}-{lease.step_id}-{lease.fence}",
                    ),
                    {},
                    actor_name=actor_name,
                    authenticated=authenticated,
                )
            )
            response_payload = (
                cast(dict[str, Any], call_view.response)
                if isinstance(call_view.response, dict)
                else {"value": call_view.response}
            )
            return WorkflowToolCallResult(
                call_id=call_view.call_id,
                tool_id=call_view.tool_id,
                outcome=call_view.outcome.value,
                http_status=call_view.http_status,
                duration_ms=call_view.duration_ms,
                response=response_payload,
                is_error=call_view.is_error,
            )

        schema_debug.tool_invoker = invoke_workflow_tool
        install_access_grants(
            app,
            access_grants,
            access_grant_source,
            cursor_codec(CursorConsumer.ACCESS_GRANTS),
        )
        grant(organization_id, "access_grant.read")

        def model_review_authorize(
            connection: Connection, context: TrustedExecutionContext, resource_id: UUID, action: str
        ) -> None:
            current = asset_transaction_authority(connection, context, resource_id, action)
            if current.model_copy(update={"checked_at": context.checked_at}) != context:
                raise PermissionError("模型复核期间授权已变化")

        model_access = ModelAccessService(model_engine, AuditStore(identity_schemas))
        model_credentials = CredentialRotationService(model_engine, AuditStore(identity_schemas))
        def read_model_usage(request: Request, call_id: UUID) -> ModelCallView:
            direct = runtime_direct_decision(request, call_id, "usage.read")
            if isinstance(direct, TrustedExecutionContext):
                return model_queries.call(direct, call_id)
            original = model_verification_authority.original_usage(request, call_id, model_queries)
            if original is not None:
                return original
            raise direct

        def verification_worker_identity(
            proof: VerificationAuthorization,
        ) -> tuple[AuthenticatedIdentity, UUID]:
            authenticated = identity.authenticate_service_token(SecretStr(environment.token(
                sub=MODEL_VERIFICATION_SUBJECT,
            )))
            return authenticated, uuid5(authenticated.principal_id, str(proof.principal_id))

        verification_runtime = None
        verification_canceller = None
        cancellation_subject = "simulation-model-verification-cancellation"

        def authorize_verification_cancellation(
            connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
        ) -> None:
            authenticated = wire_authenticated.get()
            if authenticated is None:
                raise PermissionError("模型验证取消需要独立服务认证")
            require_current_authorization(
                connection, identity_store, identity, context, resource, action,
                restricted_locks=True, authenticated_identity=authenticated,
            )

        def reconcile_verification_cancellation(
            run_id: UUID, verification_id: UUID, model_id: UUID, purpose: str,
        ) -> None:
            if verification_canceller is None:
                raise ValueError("模型验证取消未配置")
            authenticated = identity.authenticate_service_token(
                SecretStr(environment.token(sub=cancellation_subject))
            )
            context = identity.authorize(authenticated, AccessRequest(
                environment_id=environment_id, organization_id=organization_id,
                resource_id=model_id, action="model.verification.reconcile", purpose=purpose,
            ))
            marker = wire_authenticated.set(authenticated)
            try:
                verification_canceller.reconcile(context, run_id, verification_id)
            finally:
                wire_authenticated.reset(marker)

        default_test_model_bundles = (
            build_default_test_model_resources(
                load_default_test_model_configs(
                    Path(__file__).resolve().parents[1],
                    local_provider_url=f"http://127.0.0.1:{settings.port}/__simulation/provider/",
                    simulation_models_only=settings.demo_data and not enable_real_models,
                ),
                environment_id=environment_id,
                organization_id=organization_id,
                valid_from=audit_policy.valid_from,
                valid_until=audit_policy.valid_until,
            )
            if settings.preview_accounts
            else []
        )
        if settings.model_verification:
            reconcile_engine = create_engine(
                model_engine.url.set(username="senly_fr07_reconcile"), hide_parameters=True,
            )
            resources.callback(reconcile_engine.dispose)
            verification_canceller = VerificationCancellationReconciler(
                reconcile_engine, model_registry, authorize_verification_cancellation,
            )
            combined_endpoints = {
                **{item.endpoint_ref: item.endpoint for item in default_test_model_bundles},
                **(
                    {real_conversation_adapter.endpoint_ref: real_conversation_adapter.endpoint}
                    if real_conversation_adapter is not None
                    else {}
                ),
            }
            combined_secrets = tuple(
                item.secret_version for item in default_test_model_bundles
            ) + (
                (real_conversation_adapter.secret_version,)
                if real_conversation_adapter is not None
                else ()
            )
            combined_tokenizers = {
                **{item.endpoint_ref: item.tokenizer for item in default_test_model_bundles},
                **(
                    {real_conversation_adapter.endpoint_ref: real_conversation_adapter.tokenizer}
                    if real_conversation_adapter is not None
                    else {}
                ),
            }
            verification_runtime = SimulationModelVerification(
                model_registry, model_results, assets,
                Context(context_engine, AuditStore(identity_schemas), policies),
                model_access, model_credentials, identity, wire_authenticated,
                verification_worker_identity, asset_transaction_authority,
                endpoint=ProviderEndpoint(
                    environment_id=environment_id, organization_id=organization_id,
                    endpoint_ref=model_references.endpoint_ref, mode="SIMULATED",
                    provider=model_definition.definition.provider,
                    region=model_definition.definition.region,
                    base_url=HttpUrl(f"http://127.0.0.1:{settings.port}/__simulation/provider/"),
                    credential_purpose="cp01.model_verify", timeout_ms=5000,
                    max_response_bytes=100_000,
                ),
                tokenizer_cache=Path(os.environ["TIKTOKEN_CACHE_DIR"]),
                credential_ref=model_references.credential_ref,
                provider_credential=provider_credential,
                valid_from=audit_policy.valid_from, valid_until=audit_policy.valid_until,
                extra_endpoints=combined_endpoints or None,
                extra_secrets=combined_secrets,
                extra_tokenizers=combined_tokenizers or None,
            )
            schema_debug.model_gateway = verification_runtime.gateway

            @contextmanager
            def bind_debug_model_identity(authenticated: AuthenticatedIdentity) -> Generator[None]:
                marker = wire_authenticated.set(authenticated)
                try:
                    yield
                finally:
                    wire_authenticated.reset(marker)

            schema_debug.bind_model_identity = bind_debug_model_identity

        def reconcile_model_receipt(
            request: Request, call_id: UUID, expected_version: str, key: str,
        ) -> ModelCallView:
            if verification_runtime is None:
                raise ValueError("模型验证查单未配置")
            model_collection_authority(request, "usage.read")
            return verification_runtime.gateway.reconcile_original_receipt(
                call_id, expected_version, key,
                lambda connection: model_verification_authority.original_receipt_access(
                    request, call_id, model_queries, connection,
                ),
            )

        install_model_management(
            app,
            model_registry,
            budgets,
            model_queries,
            model_access,
            model_credentials,
            authorize,
            model_collection_authority,
            verification_start=None if verification_runtime is None else verification_runtime.start,
            verification_reviews=ModelVerificationReviewService(
                model_engine, model_registry, model_schemas, model_review_authorize
            ),
            usage_call_read=read_model_usage,
            usage_original_receipt=(
                None if verification_runtime is None else reconcile_model_receipt
            ),
        )

        for action in (
            "knowledge.read",
            "knowledge.write",
            "knowledge.review",
            "knowledge.publish",
            "knowledge.sensitive.read",
            "conversation.read",
            "conversation.write",
            "knowledge.download",
            "service_request.read",
            "service_request.write",
            "service_request.manage",
            "opportunity.read",
            "opportunity.manage",
            "asset_content.read",
            "asset_content.create",
            "asset_revision.read",
            "asset_revision.create",
            "asset_revision.validate",
            "asset_revision.submit",
            "asset_revision.review",
            "asset_revision.publish",
            "asset_revision.disable",
            "skill.read",
            "skill.create",
            "skill.update",
            "skill.validate",
            "skill.publish",
            "skill.deliver",
            "skill.export",
            "context_profile.read",
            "context_profile.create",
            "context_profile.update",
            "context_profile.publish",
            "context_profile.deliver",
            "context_profile.export",
            "artifact.read",
            "artifact.create",
            "artifact.validate",
            "artifact.review",
            "artifact.publish",
            "artifact.export",
            "artifact.deliver",
            "asset_delivery.read",
            "asset_delivery.receive",
            "budget_scope.read",
            "budget_scope.create",
            "budget_scope.request",
            "budget_adjustment.approve",
            "usage.read",
            "model.access.read",
            "model.access.approve",
            "model.access.request",
            "model.access.revoke",
            "metric.read",
            "analysis.issue.create",
            "analysis.issue.read",
            "inventory.sync",
            "inventory.read",
            "inventory.recommendation.read",
            "inventory.recommendation.write",
            "inventory.approval.read",
            "inventory.approval.create",
            "inventory.approval.decide",
            "inventory.approval.cancel",
            "fulfillment.submission.read",
            "fulfillment.submission.submit",
            "fulfillment.submission.query",
            "fulfillment.record.read",
            "fulfillment.record.create",
            "fulfillment.record.ingest",
            "fulfillment.record.receive",
            "fulfillment.difference.create",
            "fulfillment.partial.read",
            "fulfillment.partial.record",
            "fulfillment.acceptance.read",
            "fulfillment.acceptance.confirm",
            "fulfillment.duplicate.read",
            "fulfillment.duplicate.check",
        ):
            grant(organization_id, action)
        grant(create_request.application_id, "application.run")
        content_configuration: dict[str, UUID] | None = None
        object_directory: Path | None = None
        if settings.upload_docx_executable is not None:
            if settings.upload_font_manifest is None:
                raise ValueError("上传组合缺少字体清单")
            content_engine = create_engine(
                service.engine.url.set(username="senly_fr31_content"), hide_parameters=True
            )
            resources.callback(content_engine.dispose)
            with content_engine.connect() as connection:
                role = connection.execute(
                    text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
                ).one()
                if role.rolsuper or role.rolbypassrls:
                    raise PermissionError("上传组合需要受限PostgreSQL身份")
            setup_engine = create_engine(
                os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True
            )
            resources.callback(setup_engine.dispose)
            objects = private / "objects"
            object_directory = objects
            scratch = private / "uploads"
            if checkpoint is None:
                objects.mkdir(mode=0o700)
                scratch.mkdir(mode=0o700)
            elif (
                checkpoint.object_directory != objects
                or not objects.is_dir()
                or not scratch.is_dir()
            ):
                raise ValueError("原对象服务目录不可使用")
            storage = resources.enter_context(
                start_simulated_object_storage(
                    objects, schema_root.parent.parent, restore=checkpoint is not None
                )
            )
            content_configuration = checkpoint.content_configuration if checkpoint else {
                "application_id": uuid4(),
                "manifest_id": uuid4(),
                "policy_id": uuid4(),
                "source_id": uuid4(),
                "license_ref": uuid4(),
                "retention_policy_id": uuid4(),
            }
            if content_configuration is None:
                raise ValueError("恢复内容组合缺少原配置")
            application_id = content_configuration["application_id"]
            manifest_id = content_configuration["manifest_id"]
            grant(organization_id, "content.create")
            grant(organization_id, "content.complete")
            grant(application_id, "application.run")
            content, registration = assemble_simulated_content(
                setup_engine,
                SimulatedContentConfig(
                    engine=content_engine,
                    storage=storage.client,
                    bucket=storage.bucket,
                    public_origin=web_origin,
                    environment_id=environment_id,
                    organization_id=organization_id,
                    policy_id=content_configuration["policy_id"],
                    policy_version=1,
                    authority=SimulatedSourceAuthority(
                        source_id=content_configuration["source_id"],
                        source_version="SIMULATED-joint-upload-v1",
                        license_ref=content_configuration["license_ref"],
                        retention_policy_id=content_configuration["retention_policy_id"],
                        acl_version=1,
                        purpose=create_request.purpose,
                        max_bytes=10_000_000,
                        max_pages=100,
                    ),
                    application_id=application_id,
                    manifest_id=manifest_id,
                    queue=PARSE_QUEUE,
                    node_key=PARSE_NODE_KEY,
                    run_lifetime_seconds=3600,
                    lifetime_seconds=900,
                    scratch_directory=scratch,
                    docx_executable=settings.upload_docx_executable,
                    font_manifest=settings.upload_font_manifest,
                ),
                identity_store,
                identity,
                principal_id=environment.identity.principal.principal_id,
                schema_registry=model_schemas,
                validity=policy_validity,
                restore=checkpoint is not None,
            )

            def content_authorize(request: Request, action: str) -> ContentActor:
                context = authorize(request, organization_id, action)
                return ContentActor(context, trusted_request_identity(request))

            def parse_authorize(request: Request) -> ContentActor:
                context = authorize(request, application_id, "application.run")
                return ContentActor(context, trusted_request_identity(request))

            content.install(app, identity_schemas, content_authorize, parse_authorize)
            pharmacy_content_runtime.update(
                {
                    "engine": content_engine,
                    "storage": storage.client,
                    "bucket": storage.bucket,
                    "application_id": application_id,
                    "source_id": content_configuration["source_id"],
                    "source_version": "SIMULATED-joint-upload-v1",
                    "acl_version": 1,
                    "needs_checkpoint": False,
                }
            )
            if checkpoint is None:
                (settings.output / "content-fixture.json").write_text(
                json.dumps(
                    {
                        "environment_mode": "SIMULATED",
                        "dataset_version": "SIMULATED-joint-upload-v1",
                        "database_role": "senly_fr31_content",
                        "application_id": str(application_id),
                        "manifest_id": str(manifest_id),
                        "source_registration": registration,
                    },
                    indent=2,
                )
                + "\n"
                )
        else:
            content_engine = create_engine(
                service.engine.url.set(username="senly_fr31_content"), hide_parameters=True
            )
            resources.callback(content_engine.dispose)
            with content_engine.connect() as connection:
                role = connection.execute(
                    text("SELECT rolsuper,rolbypassrls FROM pg_roles WHERE rolname=current_user")
                ).one()
                if role.rolsuper or role.rolbypassrls:
                    raise PermissionError("上传组合需要受限PostgreSQL身份")
            setup_engine = create_engine(
                os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True
            )
            resources.callback(setup_engine.dispose)
            objects = private / "objects"
            object_directory = objects
            scratch = private / "uploads"
            content_restore = (
                checkpoint is not None
                and checkpoint.content_configuration is not None
                and checkpoint.object_directory == objects
                and objects.is_dir()
                and scratch.is_dir()
            )
            if not content_restore:
                objects.mkdir(mode=0o700, exist_ok=True)
                scratch.mkdir(mode=0o700, exist_ok=True)
            content_configuration = (
                checkpoint.content_configuration
                if checkpoint is not None and checkpoint.content_configuration is not None
                else {
                    "application_id": uuid4(),
                    "manifest_id": uuid4(),
                    "policy_id": uuid4(),
                    "source_id": uuid4(),
                    "license_ref": uuid4(),
                    "retention_policy_id": uuid4(),
                }
            )
            storage = resources.enter_context(
                start_simulated_object_storage(
                    objects, schema_root.parent.parent, restore=content_restore
                )
            )
            application_id = content_configuration["application_id"]
            manifest_id = content_configuration["manifest_id"]
            policy_id = content_configuration["policy_id"]
            grant(organization_id, "content.create")
            grant(organization_id, "content.complete")
            grant(application_id, "application.run")
            ensure_grant(organization_id, "content.create")
            ensure_grant(organization_id, "content.complete")
            ensure_grant(application_id, "application.run")
            allowed_pharmacy_media = ["text/plain", "text/markdown", "application/pdf"]
            content_params = {
                "environment_id": str(environment_id),
                "organization_id": str(organization_id),
                "source_id": str(content_configuration["source_id"]),
                "source_version": "SIMULATED-pharmacy-upload-v1",
                "source_ref": "SIMULATED-pharmacy-upload",
                "license_ref": str(content_configuration["license_ref"]),
                "retention_policy_id": str(content_configuration["retention_policy_id"]),
                "acl_version": 1,
                "principal_id": str(environment.identity.principal.principal_id),
                "purpose": create_request.purpose,
                "policy_id": str(policy_id),
                "policy_version": 1,
                "allowed_media_types": json.dumps(allowed_pharmacy_media),
                "max_bytes": 10_000_000,
                "max_pages": 100,
                "retention_days": 30,
                "seconds": policy_validity.total_seconds(),
            }
            with setup_engine.begin() as content_conn:
                content_conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :environment_id, true), "
                        "set_config('senly.organization_id', :organization_id, true)"
                    ),
                    content_params,
                )
                content_conn.execute(
                    text(
                        "INSERT INTO content.source_revision "
                        "(environment_id,organization_id,source_id,source_version,source_ref,"
                        "owner_id,created_at) VALUES (:environment_id,:organization_id,"
                        ":source_id,:source_version,:source_ref,:principal_id,now()) "
                        "ON CONFLICT DO NOTHING"
                    ),
                    content_params,
                )
                content_conn.execute(
                    text(
                        "INSERT INTO content.source_current "
                        "(environment_id,organization_id,source_id,source_version,acl_version,"
                        "revision,active) VALUES (:environment_id,:organization_id,:source_id,"
                        ":source_version,:acl_version,1,true) ON CONFLICT DO NOTHING"
                    ),
                    content_params,
                )
                content_conn.execute(
                    text(
                        "INSERT INTO content.source_license "
                        "(environment_id,organization_id,license_ref,source_id,source_version,"
                        "purpose,evidence_ref,valid_from,valid_until) VALUES "
                        "(:environment_id,:organization_id,:license_ref,:source_id,:source_version,"
                        ":purpose,'SIMULATED-FR31-license',now()-interval '1 second',"
                        "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
                    ),
                    content_params,
                )
                content_conn.execute(
                    text(
                        "INSERT INTO content.retention_rule "
                        "(environment_id,organization_id,retention_policy_id,purpose,retention_days,"
                        "evidence_ref,valid_from,valid_until) VALUES "
                        "(:environment_id,:organization_id,:retention_policy_id,:purpose,"
                        ":retention_days,'SIMULATED-FR31-retention',now()-interval '1 second',"
                        "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
                    ),
                    content_params,
                )
                content_conn.execute(
                    text(
                        "INSERT INTO content.source_acl "
                        "(environment_id,organization_id,source_id,source_version,acl_version,"
                        "principal_id,purpose,valid_from,valid_until) VALUES "
                        "(:environment_id,:organization_id,:source_id,:source_version,:acl_version,"
                        ":principal_id,:purpose,now()-interval '1 second',"
                        "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
                    ),
                    content_params,
                )
                content_conn.execute(
                    text(
                        "INSERT INTO content.source_policy "
                        "(environment_id,organization_id,policy_id,version,source_id,source_version,"
                        "license_ref,retention_policy_id,acl_version,purpose,allowed_media_types,"
                        "max_bytes,max_pages,valid_from,valid_until) VALUES "
                        "(:environment_id,:organization_id,:policy_id,:policy_version,:source_id,"
                        ":source_version,:license_ref,:retention_policy_id,:acl_version,:purpose,"
                        "CAST(:allowed_media_types AS jsonb),:max_bytes,:max_pages,"
                        "now()-interval '1 second',now()+make_interval(secs=>:seconds)) "
                        "ON CONFLICT DO NOTHING"
                    ),
                    content_params,
                )
            content_registry = model_schemas.for_resource("urn:senly:lld:shared:1.0.0")
            content_registry.require_schema_references(
                [str(PARSE_INPUT_SCHEMA["$id"]), "urn:senly:lld:runtime:1.0.0#/$defs/StepResult"]
            )
            content_results = ResultStore(
                content_registry,
                {"urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0"},
            )
            content_runs = RunService(
                StreamStore(content_engine, content_results, timedelta(hours=1)),
                simulated_parse_manifest(application_id, manifest_id, authorize_parse_document),
                mode="SIMULATED",
            )
            uploads_service = UploadService(
                content_engine,
                storage.client,
                storage.bucket,
                policy_id,
                900,
                web_origin,
                identity_store,
                identity,
            )
            completion_service = UploadCompletionService(
                uploads_service,
                content_runs,
                application_id,
                manifest_id,
                PARSE_QUEUE,
                PARSE_NODE_KEY,
                3600,
                scratch,
                {
                    "text/plain": inspect_text,
                    "text/markdown": inspect_markdown,
                    "application/pdf": inspect_pdf,
                },
                {},
            )

            def content_authorize(request: Request, action: str) -> ContentActor:
                context = authorize(request, organization_id, action)
                return ContentActor(context, trusted_request_identity(request))

            def parse_authorize(request: Request) -> ContentActor:
                context = authorize(request, application_id, "application.run")
                return ContentActor(context, trusted_request_identity(request))

            install_uploads(app, uploads_service, identity_schemas, content_authorize, scratch)
            install_completion(
                app, completion_service, identity_schemas, content_authorize, parse_authorize
            )
            pharmacy_content_runtime.update(
                {
                    "engine": content_engine,
                    "storage": storage.client,
                    "bucket": storage.bucket,
                    "application_id": application_id,
                    "source_id": content_configuration["source_id"],
                    "source_version": "SIMULATED-pharmacy-upload-v1",
                    "acl_version": 1,
                    "setup_engine": setup_engine,
                    "needs_checkpoint": checkpoint is not None
                    and checkpoint.content_configuration is None,
                }
            )
        browser_refreshed = False
        if saved_browser is None:
            browser = identity.create_browser_session(
                environment.identity.issuer,
                environment.identity.subject,
                datetime.now(UTC),
                None,
            )
        else:
            cookies = {item["name"]: item["value"] for item in saved_browser["cookies"]}
            session_cookie = SecretStr(cookies["senly_session"])
            csrf_cookie = SecretStr(cookies["senly_csrf"])
            digest = hashlib.sha256(session_cookie.get_secret_value().encode()).hexdigest()
            record = identity_store.read_session(digest)
            if (
                record is not None
                and record.revoked_at is None
                and record.expires_at > datetime.now(UTC)
            ):
                authenticated = identity.authenticate_session_reference(SecretStr(digest))
                if authenticated.principal_id not in {
                    environment.identity.principal.principal_id,
                    checkpoint.secondary_principal_id if checkpoint else None,
                }:
                    raise ValueError("原浏览器Session不可使用")
                browser = BrowserSession(
                    session_cookie=session_cookie, csrf_cookie=csrf_cookie, record=record
                )
            else:
                browser = identity.create_browser_session(
                    environment.identity.issuer,
                    environment.identity.subject,
                    datetime.now(UTC),
                    None,
                )
                browser_refreshed = True
        active_browser = {"current": browser}
        secondary = environment.identity.model_copy(
            update={
                "subject": str(uuid4()),
                "principal": environment.identity.principal.model_copy(
                    update={
                        "principal_id": uuid4(),
                        "display_name": "模拟第二员工",
                    }
                ),
                "grants": tuple(
                    item.model_copy(update={"grant_id": uuid4()})
                    for item in environment.identity.grants
                    if item.action == "knowledge.read"
                ),
                "memberships": tuple(
                    item.model_copy(update={"membership_id": uuid4()})
                    for item in environment.identity.memberships
                ),
            }
        )
        if checkpoint is None:
            environment.store.put_identity(secondary)
        else:
            restored_secondary = identity_store.read_identity(
                environment.settings.issuer, checkpoint.secondary_subject
            )
            if (
                restored_secondary is None
                or restored_secondary.principal.principal_id != checkpoint.secondary_principal_id
            ):
                raise ValueError("原第二员工身份不一致")
            secondary = restored_secondary

        def save_browser() -> None:
            current = active_browser["current"]
            content = {
                "control_secret": control_secret.get_secret_value(),
                "cookies": [
                    {
                        "name": "senly_session",
                        "value": current.session_cookie.get_secret_value(),
                        "url": web_origin,
                        "secure": True,
                        "httpOnly": True,
                        "sameSite": "Lax",
                    },
                    {
                        "name": "senly_csrf",
                        "value": current.csrf_cookie.get_secret_value(),
                        "url": web_origin,
                        "secure": True,
                        "httpOnly": False,
                        "sameSite": "Lax",
                    },
                ],
            }
            write_private(
                private / "browser-session.json", (json.dumps(content, indent=2) + "\n").encode()
            )

        if browser_refreshed:
            save_browser()

        def save_checkpoint() -> None:
            checkpoint = SimulationCheckpoint(
                configuration=settings.model_dump(mode="json", exclude={"resume"}),
                identity_material=capture_environment(environment),
                provider_credential=provider_credential,
                environment_id=environment_id,
                organization_id=organization_id,
                web_origin=web_origin,
                worker_subject=worker_record.subject,
                worker_principal_id=worker_record.principal.principal_id,
                secondary_subject=secondary.subject,
                secondary_principal_id=secondary.principal.principal_id,
                create_request=create_request,
                business_manifest=business_manifest,
                current_run=dict(current_run),
                current_model=dict(current_model),
                model_references=model_references,
                audit_policy=audit_policy,
                notification_references=notification_references,
                notification_policies=notification_policies,
                export_application_id=export_application_id,
                export_manifest_id=export_manifest_id,
                notification_application_id=notification_application_id,
                notification_manifest_id=notification_manifest_id,
                delivery_application_id=delivery_application_id,
                delivery_manifest_id=delivery_manifest_id,
                model_export_application_id=model_export_application_id,
                model_export_manifest_id=model_export_manifest_id,
                cursor_keys=cursor_keys,
                object_directory=object_directory,
                content_configuration=content_configuration,
            )
            write_private(private / "composition-checkpoint.json", checkpoint.private_json())

        environment.authorization_codes_changed = save_checkpoint

        def create_model() -> None:
            client = TestClient(app, base_url=web_origin)
            try:
                current = active_browser["current"]
                client.cookies.set("senly_session", current.session_cookie.get_secret_value())
                response = client.post(
                    "/api/v1/models",
                    json=model_definition.model_dump(mode="json"),
                    headers={
                        "Idempotency-Key": SIMULATED_MODEL_DATA_VERSION,
                        "Origin": web_origin,
                        "X-CSRF-Token": current.csrf_cookie.get_secret_value(),
                    },
                )
            finally:
                client.close()
            if response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED正常模型登记未通过，状态码" + str(response.status_code)
                )
            model = response.json()
            if (
                model["status"] != "Draft"
                or model["verification_state"] != "NOT_RUN"
                or model["active_configuration"] is not None
            ):
                raise ValueError("SIMULATED目录资料需要保持未验证的Draft状态")
            model_id = UUID(model["model_id"])
            grant(model_id, "model.read")
            grant(model_id, "model.update")
            current_model["model_id"] = model_id
            (settings.output / "model-fixture.json").write_text(
                json.dumps(
                    {
                        "environment_mode": "SIMULATED",
                        "data_version": SIMULATED_MODEL_DATA_VERSION,
                        "model_id": str(model_id),
                        "references": model_references.model_dump(mode="json"),
                        "reference_verification_state": "NOT_RUN",
                        "model_state": "Draft",
                    },
                    indent=2,
                )
                + "\n"
            )

        def prepare_project_directory(*, project_count: int = 13) -> dict[str, str | int]:
            owner = str(environment.identity.principal.principal_id)
            environment_ref = uuid5(organization_id, "SIMULATED 开发项目范围")
            budget_ref = uuid5(organization_id, "SIMULATED 开发项目预算引用")
            objective_ref = uuid5(organization_id, "SIMULATED 项目服务目标引用")
            project_ids: list[UUID] = []
            headers = {"Authorization": "Bearer " + environment.token()}
            client = TestClient(app, base_url=web_origin)
            try:
                for index in range(1, project_count + 1):
                    response = client.post("/api/v1/projects", json={
                        "name": f"SIMULATED 开发目录 {index:02d}", "owner_id": owner,
                        "definition": {
                            "purpose": create_request.purpose, "scope_ref": str(environment_ref),
                            "processing_region": "SIMULATED-ENV01",
                            "budget_scope_id": str(budget_ref),
                            "service_objective_ref": str(objective_ref), "onboarding_ref": None,
                            "business_domain_label": "经营分析" if index == 1 else "门店运营",
                            "development_team": "SIMULATED 开发团队", "description": "目录联调项目",
                        },
                    }, headers={**headers, "Idempotency-Key": str(uuid4())})
                    response.raise_for_status()
                    project_id = UUID(response.json()["project_id"])
                    project_ids.append(project_id)
                    grant(project_id, "project.read")
                model_id = current_model["model_id"]
                model = client.get(f"/api/v1/models/{model_id}", headers=headers)
                model.raise_for_status()
                revision = model.json()["revision"]
                application = client.post("/api/v1/applications", json={
                    "project_id": str(project_ids[0]), "name": "SIMULATED 经营日报流程",
                    "owner_id": owner,
                    "definition": {
                        "kind": "Workflow", "purpose": create_request.purpose,
                        "configuration_revision_id": str(uuid4()),
                        "input_schema_ref": str(uuid4()), "output_schema_ref": str(uuid4()),
                        "dependency_versions": [
                            {"resource_id": str(model_id), "version": revision},
                        ],
                        "required_permissions": ["model.read"], "budget_scope_id": str(budget_ref),
                        "processing_region": "SIMULATED-ENV01", "channel_config_refs": [],
                        "service_objective_ref": str(objective_ref),
                        "sdk_compatibility_ref": str(uuid4()),
                    },
                }, headers={**headers, "Idempotency-Key": str(uuid4())})
                application.raise_for_status()
                application_id = UUID(application.json()["application_id"])
                grant(application_id, "application.read")
                grant(application_id, "application.update_draft")
                grant(application_id, "application.export")
            finally:
                client.close()
            return {
                "project_id": str(project_ids[0]), "application_id": str(application_id),
                "dependency_id": str(model_id), "dependency_version": revision,
            }

        def prepare_project_dependencies() -> dict[str, str | int]:
            source = prepare_project_directory()
            owner = str(environment.identity.principal.principal_id)
            grant(organization_id, "tool.write")
            with TestClient(app, base_url=web_origin) as client:
                def register(path: str, body: dict[str, object]) -> dict[str, Any]:
                    response = client.post(path, json=body, headers={
                        "Authorization": "Bearer " + environment.token(),
                        "Idempotency-Key": str(uuid4()),
                    })
                    response.raise_for_status()
                    return cast(dict[str, Any], response.json())

                profile = register("/api/v1/context-profiles", {
                    "name": "SIMULATED 日报核查上下文", "owner_id": owner,
                    "revision": "1", "import_ref": None,
                    "definition": {
                        **{name: str(uuid5(organization_id, f"SIMULATED 日报范围 {name}"))
                           for name in (
                            "access_scope_ref", "source_use_policy_ref", "freshness_policy_ref",
                            "retention_policy_id", "citation_policy_ref", "sensitive_policy_ref",
                            "task_state_policy_ref", "budget_scope_id",
                        )},
                        "purpose": create_request.purpose, "allowed_roles": ["研发工程师"],
                        "resource_versions": [], "memory_policy_ref": None,
                        "max_context_tokens": 32000, "output_reserved_tokens": 4000,
                    },
                })
                grant(UUID(profile["profile_id"]), "context_profile.read")
                skill = register("/api/v1/skills", {
                    "name": "SIMULATED 日报核查 Skill", "owner_id": owner,
                    "revision": "1", "import_ref": None,
                    "definition": {
                        **{name: str(uuid5(organization_id, f"SIMULATED 日报引用 {name}"))
                           for name in (
                            "instruction_ref", "input_schema_ref", "output_schema_ref",
                            "precondition_ref", "workflow_ref", "human_decision_ref",
                            "budget_scope_id", "completion_rule",
                            "exception_rule_ref", "output_template_ref",
                        )},
                        "purpose": create_request.purpose, "allowed_roles": ["研发工程师"],
                        "context_profile_ref": profile["profile_id"],
                        "tool_versions": [], "model_versions": [], "knowledge_manifest": None,
                        "required_permissions": [], "supporting_files": [],
                        "business_evidence_refs": [], "sample_refs": [],
                    },
                })
                grant(UUID(skill["skill_id"]), "skill.read")
                grant(UUID(skill["skill_id"]), "skill.update")
                document = register("/api/v1/knowledge/documents", {
                    "scope": "ENTERPRISE", "title": "SIMULATED 日报核查规范",
                    "category": "经营分析", "body": "核对日报内的汇总时点和来源。",
                })
                tool = register("/api/v1/tooling/tools", {
                    "name": "SIMULATED 日报读取工具", "category": "经营分析",
                    "system": "SIMULATED 报表", "protocol": "REST", "operation": "查询日报",
                    "mode": "Read", "scope": "当前组织", "resource_scope": "经营日报",
                    "credential_ref": "SIMULATED-REPORT-READ",
                    "input_schema": {"type": "object", "properties": {}},
                })
            return {
                **source, "skill_id": skill["skill_id"], "skill_version": skill["revision"],
                "doc_id": document["doc_id"], "doc_version": document["doc_version"],
                "tool_id": tool["resource_identity"]["resource_id"],
                "tool_version": tool["revision"], "credential_ref": tool["credential_ref"],
            }

        def prepare_project_schemas() -> dict[str, str | int]:
            result = prepare_project_directory()

            def headers() -> dict[str, str]:
                return {
                    "Authorization": "Bearer " + environment.token(),
                    "Idempotency-Key": str(uuid4()),
                }

            with TestClient(app, base_url=web_origin) as client:
                def register(
                    document: dict[str, object], *,
                    readable: bool = True, kind: str = "APPLICATION_SCHEMA",
                ) -> str:
                    content = {"schema": document} if kind == "APPLICATION_SCHEMA" else document
                    response = client.post("/api/v1/asset-contents", json={
                        "kind": kind, "schema_version": "1.0.0",
                        "content": content,
                    }, headers=headers())
                    response.raise_for_status()
                    content_id = UUID(response.json()["content_id"])
                    if readable:
                        grant(content_id, "asset_content.read")
                    return str(content_id)

                input_ref = register({
                    "type": "object", "required": ["store_code"],
                    "properties": {
                        "store_code": {"type": "string", "description": "统计门店的登记编号"},
                        "period": {"type": "string", "enum": ["day", "week"]},
                    },
                })
                output_ref = register({
                    "type": "object", "required": ["total"],
                    "properties": {
                        "total": {"type": "number", "description": "统计周期内的合计"},
                        "issues": {"type": "array", "items": {"type": "string"}},
                    },
                })
                reply_ref = register({
                    "type": "object", "required": ["text"],
                    "properties": {"text": {"type": "string", "description": "面向门店的回复"}},
                })
                changed_input_ref = register({
                    "type": "object", "required": ["business_date"],
                    "properties": {
                        "business_date": {"type": "string", "format": "date"},
                    },
                })
                private_ref = register({
                    "type": "object", "properties": {"restricted_result": {"type": "string"}},
                }, readable=False)
                owner = environment.identity.principal.principal_id
                now = datetime.now(UTC)
                other_ref = register({
                    "kind": "PERMISSION_SET", "name": "SIMULATED 模型读取权限说明",
                    "owner_id": str(owner), "role_id": str(organization_id),
                    "grantable_scope_ref": str(organization_id),
                    "source_policy_ref": str(organization_id),
                    "entries": [{
                        "resource_kind": "MODEL", "resource_id": result["dependency_id"],
                        "resource_revision": result["dependency_version"],
                        "actions": ["model.read"],
                        "scope_ref": str(organization_id), "purpose": create_request.purpose,
                        "valid_from": now.isoformat(),
                        "expires_at": (now + timedelta(hours=1)).isoformat(),
                        "source_permission_ref": None,
                    }],
                }, kind="PERMISSION_SET")
                app_path = f"/api/v1/applications/{result['application_id']}"
                application = client.get(app_path, headers=headers())
                application.raise_for_status()
                original = application.json()
                definition = {
                    **original["definition"],
                    "input_schema_ref": input_ref, "output_schema_ref": output_ref,
                }
                updated = client.patch(app_path, json={"definition": definition}, headers={
                    **headers(), "If-Match": '"1"',
                })
                updated.raise_for_status()
                grant(UUID(str(result["application_id"])), "application.debug")
                grant(UUID(str(result["application_id"])), "run.cancel")
                restricted = client.post("/api/v1/applications", json={
                    "project_id": result["project_id"], "name": "SIMULATED 受限输出",
                    "owner_id": original["owner_id"],
                    "definition": {**definition, "output_schema_ref": private_ref},
                }, headers=headers())
                restricted.raise_for_status()
                restricted_id = UUID(restricted.json()["application_id"])
                grant(restricted_id, "application.read")
            return {
                **result, "input_ref": input_ref, "output_ref": output_ref, "reply_ref": reply_ref,
                "changed_input_ref": changed_input_ref, "private_ref": private_ref,
                "other_ref": other_ref,
                "restricted_application_id": str(restricted_id),
            }

        def create_run(run_request: CreateRunRequest = create_request) -> dict[str, str | int]:
            client = TestClient(app, base_url=web_origin)
            try:
                current = active_browser["current"]
                client.cookies.set("senly_session", current.session_cookie.get_secret_value())
                response = client.post(
                    "/api/v1/runs",
                    json=run_request.model_dump(mode="json", exclude_unset=True),
                    headers={
                        "Idempotency-Key": str(uuid4()),
                        "Origin": web_origin,
                        "X-CSRF-Token": current.csrf_cookie.get_secret_value(),
                    },
                )
            finally:
                client.close()
            if response.status_code != 202:
                raise RuntimeError("SIMULATED正常创建Run未通过，状态码" + str(response.status_code))
            run_id = UUID(response.json()["run_id"])
            grant(run_id, "run.read")
            grant(run_id, "run.cancel")
            if agent_questions_published and run_request.manifest_id == admission.manifest_id:
                grant(run_id, "wait.create")
            scope = RunScope(environment_id, organization_id, run_id)
            with service.engine.begin() as connection:
                snapshot = service.stream.snapshot(connection, scope)
            for pointer in snapshot.resources:
                grant(pointer.object_id, "result.read")
            message_id = uuid4()
            grant(message_id, "result.read")
            MessageWriter(service.stream).append(
                scope, message_id, 0, "SIMULATED同源累计正文", int(snapshot.run.version)
            )
            current_run.update(run_id=run_id, message_id=message_id)
            metadata = {
                "dataset_version": "SIMULATED-joint-20261112-v6",
                "created_at": datetime.now(UTC).isoformat(),
                "environment_mode": "SIMULATED",
                "policy_validity_seconds": settings.policy_validity_seconds,
                "web_origin": web_origin,
                "backend_origin": f"http://{settings.host}:{settings.port}",
                "run_id": str(run_id),
                "message_id": str(message_id),
                "environment_id": str(environment_id),
                "organization_id": str(organization_id),
                "principal_id": str(environment.identity.principal.principal_id),
                "secondary_principal_id": str(secondary.principal.principal_id),
                "model_id": str(current_model["model_id"]),
                "purpose": create_request.purpose,
                "runtime_database_role": runtime_database_role,
            }
            (settings.output / "joint-state.json").write_text(json.dumps(metadata, indent=2) + "\n")
            if (private / "composition-checkpoint.json").exists():
                save_checkpoint()
            return metadata

        def append_message(value: str, cursor_retention: timedelta | None = None) -> None:
            scope = RunScope(environment_id, organization_id, current_run["run_id"])
            message_id = current_run["message_id"]
            with service.engine.begin() as connection:
                snapshot = service.stream.snapshot(connection, scope)
                pointer = next(item for item in snapshot.resources if item.object_id == message_id)
                message = service.results.read(connection, scope, UUID(pointer.result_ref))
            next_part_index = message.content["next_part_index"]
            if not isinstance(next_part_index, int) or isinstance(next_part_index, bool):
                raise TypeError("消息增量位置格式无效")
            writer_stream = (
                service.stream
                if cursor_retention is None
                else StreamStore(service.engine, service.results, cursor_retention)
            )
            MessageWriter(writer_stream).append(
                scope, message_id, next_part_index, value, int(snapshot.run.version)
            )

        def select_seed_scope() -> None:
            client = TestClient(app, base_url=web_origin)
            try:
                browser_session = active_browser["current"]
                client.cookies.set(
                    "senly_session", browser_session.session_cookie.get_secret_value()
                )
                current = client.get("/api/v1/session")
                if current.status_code != 200:
                    raise RuntimeError("SIMULATED资产会话读取失败")
                view = current.json()
                selected = view["current_scope"]
                if selected is not None:
                    if (
                        selected["environment_id"] != str(environment_id)
                        or selected["organization_id"] != str(organization_id)
                        or selected["purpose"] != create_request.purpose
                    ):
                        raise PermissionError("SIMULATED资产会话范围不一致")
                    return
                memberships = [
                    item for item in view["memberships"]
                    if item["organization_id"] == str(organization_id)
                ]
                if not memberships:
                    raise PermissionError("SIMULATED资产需要有效组织任职")
                membership = memberships[0]
                response = client.post(
                    "/api/v1/session/scope",
                    json={
                        "environment_id": str(environment_id),
                        "organization_id": str(organization_id),
                        "membership_id": membership["membership_id"],
                        "position_id": membership["position_id"],
                        "purpose": create_request.purpose,
                        "policy_version": view["policy_version"],
                        "expected_scope_version": None,
                    },
                    headers={
                        "Idempotency-Key": "SIMULATED-asset-scope-" + str(uuid4()),
                        "Origin": web_origin,
                        "X-CSRF-Token": browser_session.csrf_cookie.get_secret_value(),
                    },
                )
                if response.status_code != 200:
                    raise RuntimeError("SIMULATED资产会话范围选择失败")
            finally:
                client.close()

        def seed_post(
            path: str, body: dict[str, Any], key: str, version: str | None = None
        ) -> Any:
            client = TestClient(app, base_url=web_origin)
            try:
                current = active_browser["current"]
                client.cookies.set("senly_session", current.session_cookie.get_secret_value())
                headers = {
                    "Idempotency-Key": key,
                    "Origin": web_origin,
                    "X-CSRF-Token": current.csrf_cookie.get_secret_value(),
                }
                if version is not None:
                    headers["If-Match"] = '"' + version + '"'
                response = client.post(
                    path,
                    json=body,
                    headers=headers,
                )
            finally:
                client.close()
            return response

        def seed_patch(path: str, body: dict[str, Any], key: str, version: str) -> Any:
            client = TestClient(app, base_url=web_origin)
            try:
                current = active_browser["current"]
                client.cookies.set("senly_session", current.session_cookie.get_secret_value())
                response = client.patch(
                    path,
                    json=body,
                    headers={
                        "Idempotency-Key": key,
                        "If-Match": '"' + version + '"',
                        "Origin": web_origin,
                        "X-CSRF-Token": current.csrf_cookie.get_secret_value(),
                    },
                )
            finally:
                client.close()
            return response

        def publish_simulated_asset(
            body: dict[str, Any], key: str, dependencies: list[dict[str, str]],
            on_content: Callable[[dict[str, Any]], None] | None = None,
            grant_fn: Callable[[UUID, str], None] = grant,
        ) -> dict[str, Any]:
            select_seed_scope()
            content = seed_post("/api/v1/asset-contents", body, key + ":content")
            if content.status_code != 201:
                raise RuntimeError("SIMULATED资产正文登记失败，状态码" + str(content.status_code))
            if on_content is not None:
                on_content(cast(dict[str, Any], content.json()))
            content_id = UUID(content.json()["content_id"])
            grant_fn(content_id, "asset_content.read")
            select_seed_scope()
            revision = seed_post(
                "/api/v1/asset-revisions",
                {"asset_id": None, "revision": "1", "kind": body["kind"],
                 "schema_version": "1.0.0", "content_ref": str(content_id)},
                key + ":revision",
            )
            if revision.status_code != 201:
                raise RuntimeError("SIMULATED资产版本登记失败，状态码" + str(revision.status_code))
            for dep in dependencies:
                grant_fn(UUID(dep["resource_id"]), "asset_revision.read")
            return publish_simulated_revision(revision.json(), key, dependencies, grant_fn=grant_fn)

        def publish_simulated_revision(
            revision: dict[str, Any], key: str, dependencies: list[dict[str, str]],
            grant_fn: Callable[[UUID, str], None] = grant,
        ) -> dict[str, Any]:
            def read_revision(path: str) -> dict[str, Any]:
                select_seed_scope()
                client = TestClient(app, base_url=web_origin)
                try:
                    current = active_browser["current"]
                    client.cookies.set("senly_session", current.session_cookie.get_secret_value())
                    response = client.get(path)
                finally:
                    client.close()
                if response.status_code != 200:
                    raise RuntimeError("SIMULATED资产回读失败，状态码" + str(response.status_code))
                return cast(dict[str, Any], response.json())

            if revision.get("status") == "Published":
                return revision
            revision_id = UUID(revision["asset_revision_id"])
            for action in (
                "asset_revision.read", "asset_revision.validate", "asset_revision.submit",
                "asset_revision.review", "asset_revision.publish",
            ):
                grant_fn(revision_id, action)
            path = "/api/v1/asset-revisions/" + str(revision_id)
            select_seed_scope()
            validation = seed_post(
                path + "/validate", {"revision": "1", "dependency_versions": dependencies},
                key + ":validate", revision["version"],
            )
            if validation.status_code != 200 or not validation.json()["passed"]:
                raise RuntimeError(
                    f"SIMULATED资产校验未通过: {validation.status_code} {validation.text}"
                )
            evaluation_ref = validation.json()["validation_id"]
            submitted = seed_post(
                path + "/submit",
                {"revision": "1", "reason": "SIMULATED资产提交审核",
                 "evaluation_ref": evaluation_ref, "dependency_versions": dependencies},
                key + ":submit", read_revision(path)["version"],
            )
            if submitted.status_code != 202:
                raise RuntimeError("SIMULATED资产提交失败，状态码" + str(submitted.status_code))
            reviewed = seed_post(
                path + "/review",
                {"revision": "1", "reason": "SIMULATED资产审核",
                 "evaluation_ref": evaluation_ref, "decision": "APPROVE",
                 "evidence_refs": [str(evaluation_ref)]},
                key + ":review", submitted.json()["version"],
            )
            if reviewed.status_code != 200 or reviewed.json()["review_state"] != "Approved":
                raise RuntimeError("SIMULATED资产审核未通过")
            published = seed_post(
                path + "/publish",
                {"revision": "1", "reason": "SIMULATED资产发布",
                 "review_ref": reviewed.json()["review_ref"],
                 "evaluation_ref": evaluation_ref, "dependency_versions": dependencies},
                key + ":publish", reviewed.json()["version"],
            )
            if published.status_code != 200 or published.json()["status"] != "Published":
                raise RuntimeError("SIMULATED资产发布未通过")
            current = read_revision(path)
            if current != published.json():
                raise ValueError("SIMULATED资产发布与回读结果不一致")
            return current

        app.state.publish_simulated_asset = publish_simulated_asset

        def prepare_project_agent_skills(
            budget_id: UUID, *, inventory_starter: bool = False,
        ) -> dict[str, str | int]:
            actor = environment.identity
            role = uuid5(organization_id, "SIMULATED-agent-skill-role")
            actor = actor.model_copy(update={
                "policy_version": str(int(actor.policy_version) + 1),
                "memberships": tuple(membership.model_copy(update={
                    "role_ids": list(dict.fromkeys([*(membership.role_ids or []), role])),
                }) if membership.organization_id == organization_id else membership
                    for membership in actor.memberships),
            })
            environment.store.put_identity(actor)
            environment.identity = actor
            common = {"purpose": create_request.purpose, "allowed_roles": [str(role)],
                      "budget_scope_id": str(budget_id)}
            definition = {
                **common,
                **{name: str(uuid5(role, name)) for name in (
                    "access_scope_ref", "source_use_policy_ref", "freshness_policy_ref",
                    "retention_policy_id", "citation_policy_ref", "sensitive_policy_ref",
                    "task_state_policy_ref",
                )},
                "resource_versions": [], "memory_policy_ref": None,
                "max_context_tokens": 32000, "output_reserved_tokens": 4000,
            }
            if inventory_starter:
                select_seed_scope()
                context_key = "SIMULATED-inventory-context"
                response = seed_post("/api/v1/context-profiles", {
                    "name": "SIMULATED 库存异常处置上下文",
                    "owner_id": str(actor.principal.principal_id), "revision": "1",
                    "definition": definition, "import_ref": None,
                }, context_key)
                response.raise_for_status()
                profile = publish_simulated_revision(response.json(), context_key, [])
            else:
                profile = publish_simulated_asset({
                    "kind": "CONTEXT_PROFILE", "schema_version": "1.0.0", "content": definition,
                }, "SIMULATED-agent-context", [])
            profile_id = UUID(profile["asset_id"])
            grant(profile_id, "context_profile.read")
            grant(profile_id, "asset_revision.read")
            select_seed_scope()
            skill_key = "SIMULATED-agent-skill"
            skill_name = "SIMULATED 日报核查"
            if inventory_starter:
                skill_key = "SIMULATED-inventory-governance-skill"
                skill_name = "SIMULATED 库存异常处置"
            created = seed_post("/api/v1/skills", {
                "name": skill_name, "owner_id": str(actor.principal.principal_id),
                "revision": "1", "import_ref": None, "definition": {
                    **common,
                    **{name: str(uuid5(role, name)) for name in (
                        "instruction_ref", "input_schema_ref", "output_schema_ref",
                        "precondition_ref", "workflow_ref", "human_decision_ref",
                        "completion_rule", "exception_rule_ref", "output_template_ref",
                    )},
                    "context_profile_ref": str(profile_id), "required_permissions": [
                        "context_profile.read",
                    ], "tool_versions": [], "model_versions": [], "knowledge_manifest": None,
                    "supporting_files": [], "business_evidence_refs": [], "sample_refs": [],
                },
            }, skill_key)
            created.raise_for_status()
            skill = created.json()
            skill_id = UUID(skill["skill_id"])
            grant(skill_id, "skill.read")
            grant(skill_id, "asset_revision.read")
            if inventory_starter and skill["status"] == "Draft":
                grant(skill_id, "skill.update")
                authenticated = identity.authenticate_session_reference(
                    SecretStr(active_browser["current"].record.session_digest),
                )
                access = identity.authorize(authenticated, AccessRequest(
                    environment_id=environment_id, organization_id=organization_id,
                    resource_id=skill_id, action="skill.update", purpose=create_request.purpose,
                ))
                starter_file = (
                    schema_root.parents[1]
                    / "services/platform/src/senly/plugins/starter_pack/SKILL.md"
                )
                definitions.save_package_files(
                    access, skill_id, [package_file(
                        path="SKILL.md", resource_id=skill_id, resource_version=skill["revision"],
                        media_type="text/markdown", content=starter_file.read_text(),
                    )], None, None, expected_revision=skill["revision"],
                )
            published = publish_simulated_revision(skill, skill_key, [
                {"resource_id": str(profile_id), "version": profile["revision"]},
            ])
            return {
                "skill_id": str(skill_id), "skill_revision_id": published["asset_revision_id"],
                "skill_version": published["revision"], "profile_id": str(profile_id),
                "profile_version": profile["revision"],
            }

        def seed_governance_starter() -> dict[str, str]:
            ensure_grants(
                organization_id,
                developer_governance_actions + (
                    "mcp.read", "mcp.write", "mcp.invoke",
                    "project.create", "asset_content.create", "asset_revision.create",
                    "application.create", "ontology.role.store-operator",
                    "ontology.role.finance-auditor",
                ),
            )
            authenticated = identity.authenticate_session_reference(
                SecretStr(active_browser["current"].record.session_digest),
            )

            def gov_ctx(resource_id: UUID, action: str) -> TrustedExecutionContext:
                return identity.authorize(authenticated, AccessRequest(
                    environment_id=environment_id, organization_id=organization_id,
                    resource_id=resource_id, action=action, purpose=create_request.purpose,
                ))

            super_record = identity_store.read_identity(environment.settings.issuer, SUPER)
            if super_record is None:
                raise ValueError("治理启动模板需要超级管理员预览身份")

            def super_ctx(resource_id: UUID, action: str) -> TrustedExecutionContext:
                return identity.authorize_record(
                    super_record,
                    AccessRequest(
                        environment_id=environment_id, organization_id=organization_id,
                        resource_id=resource_id, action=action, purpose=create_request.purpose,
                    ),
                    identity_store.read_identity,
                )

            def reload_super() -> None:
                nonlocal super_record
                refreshed = identity_store.read_identity(environment.settings.issuer, SUPER)
                if refreshed is not None:
                    super_record = refreshed

            context = gov_ctx(organization_id, "business_object.publish")
            with scoped_transaction(data_engine, context) as connection:
                inv_source_id = connection.execute(text("""
                    SELECT resource_id FROM data.source_connection
                    WHERE source_id='SRC-INV' AND status='NORMAL' AND validation_state='PASSED'
                """)).scalar_one()
            pack = inventory_exception_pack()
            imported = OntologyGovernance(ontology_engine).import_pack(
                context, pack, {"inventory": inv_source_id},
            )
            if len(imported) != (
                len(pack.object_types) + len(pack.link_types)
                + len(pack.interfaces) + len(pack.action_types)
            ):
                raise ValueError("库存异常本体包回读不完整")

            logical_key = uuid5(organization_id, "inventory-exception-governance")
            stock_batch_def = next(
                item for item in imported if getattr(item, "code", None) == "StockBatch"
            )
            store_a_id = uuid5(logical_key, "store-a")
            store_b_id = uuid5(logical_key, "store-b")
            store_a_batch_id = uuid5(logical_key, "batch-store-a")
            store_b_batch_id = uuid5(logical_key, "batch-store-b")
            markings_service = SecurityMarkings(
                ontology_engine, OntologyGovernance(ontology_engine),
            )
            markings_service.save(
                context,
                SecurityMarkingRule.model_validate({
                    "marking_id": uuid5(logical_key, "marking-unit-cost"),
                    "environment_id": environment_id,
                    "organization_id": organization_id,
                    "target_scope": "PROPERTY",
                    "target_ref": "StockBatch.unit_cost",
                    "allowed_roles": ["finance-auditor"],
                    "deny_policy": "REDACT_FIELD",
                    "version": "1",
                }),
                None,
            )
            markings_service.save(
                context,
                SecurityMarkingRule.model_validate({
                    "marking_id": uuid5(logical_key, "marking-available-qty"),
                    "environment_id": environment_id,
                    "organization_id": organization_id,
                    "target_scope": "PROPERTY",
                    "target_ref": "StockBatch.available_qty",
                    "allowed_roles": ["store-operator", "finance-auditor"],
                    "deny_policy": "REDACT_FIELD",
                    "version": "1",
                }),
                None,
            )
            grant(inv_source_id, "ontology.source.synchronize")
            sync_ctx = gov_ctx(inv_source_id, "ontology.source.synchronize")
            ontology_graph = OntologyGraph(ontology_engine)
            sample_time = datetime.now(UTC) - timedelta(minutes=5)
            ontology_graph.synchronize(
                sync_ctx, inv_source_id, store_a_batch_id,
                SourceObjectInput(
                    object_type_id=stock_batch_def.object_type_id,
                    source_version="1",
                    store_scope_id=store_a_id,
                    legal_scope_id=None,
                    properties={
                        "batch_id": str(store_a_batch_id),
                        "product_code": "RX-AMOX-500",
                        "expires_on": "2027-06-30",
                        "available_qty": "120",
                        "unit_cost": "18.50",
                    },
                    valid_from=sample_time,
                ),
            )
            ontology_graph.synchronize(
                sync_ctx, inv_source_id, store_b_batch_id,
                SourceObjectInput(
                    object_type_id=stock_batch_def.object_type_id,
                    source_version="1",
                    store_scope_id=store_b_id,
                    legal_scope_id=None,
                    properties={
                        "batch_id": str(store_b_batch_id),
                        "product_code": "RX-CEF-250",
                        "expires_on": "2027-07-15",
                        "available_qty": "65",
                        "unit_cost": "24.00",
                    },
                    valid_from=sample_time,
                ),
            )
            grant_subject_resources(BUSINESS, [
                (organization_id, "ontology.role.store-operator"),
                (store_a_id, "ontology.store.read"),
            ])
            grant_subject_resources(ADMIN, [
                (organization_id, "ontology.role.finance-auditor"),
                (store_a_id, "ontology.store.read"),
                (store_b_id, "ontology.store.read"),
            ])
            grant_subject_resources(SUPER, [
                (organization_id, "ontology.role.finance-auditor"),
                (store_a_id, "ontology.store.read"),
                (store_b_id, "ontology.store.read"),
                (inv_source_id, "ontology.source.synchronize"),
            ])
            reload_super()

            sandbox_id = uuid5(logical_key, "sandbox")
            profile_id = uuid5(logical_key, "profile/v1")
            mandatory_hook_id = uuid5(logical_key, "hook/mandatory-shadow-export")
            with scoped_transaction(harness_engine, context) as connection:
                executor_file = (
                    schema_root.parents[1]
                    / "services/platform/src/senly/harness/isolation_job.py"
                )
                connection.execute(sandboxes.insert().values(
                    environment_id=environment_id, sandbox_profile_id=sandbox_id,
                    code="inventory-exception", runtime_kind="OSS07_GVISOR_PY312",
                    image_digest=hashlib.sha256(executor_file.read_bytes()).hexdigest(),
                    cpu_millicores=1000, memory_mib=512, network_policy="EGRESS_DENY",
                    timeout_sec=60,
                ))
                connection.execute(profiles.insert().values(
                    environment_id=environment_id, organization_id=organization_id,
                    profile_id=profile_id, code="inventory-exception",
                    name="SIMULATED 库存异常处置", revision="v1", status="Draft",
                    offline_gate_status="Pending", canary_pct=0, max_turns=6,
                    max_tool_calls=12, max_wall_sec=300, no_progress_limit=2,
                    context_token_budget=32000, sandbox_profile_id=sandbox_id,
                    created_by=context.executor_id,
                ))
                connection.execute(harness_hooks.insert().values(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    policy_id=mandatory_hook_id,
                    code="mandatory-deny-shadow-export",
                    name="企业强制拦截未登记导出工具",
                    mount_point="PreToolUse",
                    priority=10,
                    scope="ENTERPRISE_MANDATORY",
                    mandatory=True,
                    decision="Deny",
                    ast_json={
                        "op": "cmp",
                        "field": "tool.name",
                        "comparator": "eq",
                        "value": "inventory_shadow_export",
                    },
                    enabled=True,
                    version=1,
                    updated_at=datetime.now(UTC),
                ))

            if worker_record.service_ownership is None:
                raise ValueError("库存异常处置需要当前模拟预算")
            budget_scope_id = worker_record.service_ownership.budget_scope_id
            skill = prepare_project_agent_skills(budget_scope_id, inventory_starter=True)

            owner = str(environment.identity.principal.principal_id)
            eval_source_authority = SimulatedSourceAuthority(
                source_id=uuid5(logical_key, "eval-source"),
                source_version="SIMULATED-INV-EVAL-v1",
                license_ref=uuid5(logical_key, "eval-license"),
                retention_policy_id=audit_policy.retention_policy_id,
                acl_version=1,
                purpose=create_request.purpose,
                max_bytes=100_000,
                max_pages=10,
            )
            eval_policy_id = uuid5(logical_key, "eval-source-policy")
            eval_worker_subject = settings.evaluation_worker_subject
            if eval_worker_subject is not None:
                eval_worker_rec = identity_store.read_identity(
                    environment.settings.issuer, eval_worker_subject,
                )
                if eval_worker_rec is None:
                    raise ValueError("库存异常应用发布缺少评估服务身份")
            else:
                eval_worker_rec = worker_record
            for source_principal_id in (
                environment.identity.principal.principal_id,
                super_record.principal.principal_id,
                eval_worker_rec.principal.principal_id,
            ):
                register_simulated_source(
                    policy_engine,
                    environment_id=environment_id,
                    organization_id=organization_id,
                    principal_id=source_principal_id,
                    authority=eval_source_authority,
                    policy_id=eval_policy_id,
                    policy_version=1,
                )

            project_resp = seed_post("/api/v1/projects", {
                "name": "SIMULATED 库存异常处置项目",
                "owner_id": owner,
                "definition": {
                    "purpose": create_request.purpose,
                    "scope_ref": str(uuid5(logical_key, "project-scope")),
                    "processing_region": "SIMULATED-ENV01",
                    "budget_scope_id": str(budget_scope_id),
                    "service_objective_ref": str(uuid5(logical_key, "project-objective")),
                    "onboarding_ref": None,
                    "business_domain_label": "门店运营",
                    "development_team": "SIMULATED 治理团队",
                    "description": "V1.8.0 库存异常处置入门组合正式发布项目",
                },
            }, "SIMULATED-inventory-project")
            project_resp.raise_for_status()
            inventory_project_id = UUID(project_resp.json()["project_id"])
            grant(inventory_project_id, "project.read")

            input_schema_resp = seed_post("/api/v1/asset-contents", {
                "kind": "APPLICATION_SCHEMA",
                "schema_version": "1.0.0",
                "content": {"schema": {
                    "type": "object",
                    "required": ["batch_id"],
                    "additionalProperties": False,
                    "properties": {"batch_id": {"type": "string", "minLength": 1}},
                }},
            }, "SIMULATED-inventory-input-schema")
            input_schema_resp.raise_for_status()
            input_schema_ref = UUID(input_schema_resp.json()["content_id"])
            grant(input_schema_ref, "asset_content.read")

            output_schema_resp = seed_post("/api/v1/asset-contents", {
                "kind": "APPLICATION_SCHEMA",
                "schema_version": "1.0.0",
                "content": {"schema": {
                    "type": "object",
                    "required": ["batch_id"],
                    "properties": {"batch_id": {"type": "string"}},
                }},
            }, "SIMULATED-inventory-output-schema")
            output_schema_resp.raise_for_status()
            output_schema_ref = UUID(output_schema_resp.json()["content_id"])
            grant(output_schema_ref, "asset_content.read")

            app_resp = seed_post("/api/v1/applications", {
                "project_id": str(inventory_project_id),
                "name": "SIMULATED 库存异常处置",
                "owner_id": owner,
                "definition": {
                    "kind": "Workflow",
                    "purpose": create_request.purpose,
                    "dependency_versions": [
                        {"resource_id": str(skill["skill_id"]),
                         "version": str(skill["skill_version"])},
                    ],
                    "required_permissions": ["context_profile.read"],
                    "channel_config_refs": [],
                    "processing_region": "SIMULATED-ENV01",
                    "input_schema_ref": str(input_schema_ref),
                    "output_schema_ref": str(output_schema_ref),
                    "configuration_revision_id": str(uuid5(logical_key, "app-config-rev")),
                    "budget_scope_id": str(budget_scope_id),
                    "service_objective_ref": str(uuid5(logical_key, "app-objective")),
                    "sdk_compatibility_ref": str(uuid5(logical_key, "app-sdk")),
                },
            }, "SIMULATED-inventory-application")
            app_resp.raise_for_status()
            inventory_app_id = UUID(app_resp.json()["application_id"])
            grant(inventory_app_id, "application.read")
            grant(inventory_app_id, "application.update_draft")
            grant(inventory_app_id, "application.submit")
            grant(inventory_app_id, "application.publish")

            wf_client = TestClient(app, base_url=web_origin)
            try:
                wf_resp = wf_client.put(
                    f"/api/v1/applications/{inventory_app_id}/workflow",
                    json={
                        "nodes": [
                            {
                                "id": "start",
                                "kind": "start",
                                "title": "接收异常批次",
                                "x": 0,
                                "y": 0,
                            },
                            {
                                "id": "end",
                                "kind": "end",
                                "title": "确认批次处置",
                                "x": 200,
                                "y": 0,
                                "configuration": {"输出变量": "batch_id={{start.batch_id}}"},
                            },
                        ],
                        "edges": [
                            {
                                "id": "link",
                                "source_id": "start",
                                "target_id": "end",
                                "condition": "完成",
                            },
                        ],
                        "variables": [
                            {
                                "name": "batch_id",
                                "scope": "INPUT",
                                "type": "string",
                                "required": True,
                                "purpose": "异常库存批次编号",
                            },
                        ],
                    },
                    headers={
                        "Authorization": "Bearer " + environment.token(),
                        "If-Match": '"1"',
                        "Idempotency-Key": "SIMULATED-inventory-workflow",
                    },
                )
            finally:
                wf_client.close()
            wf_resp.raise_for_status()
            candidate_revision = int(wf_resp.json()["application_revision"])

            eval_source_meta = {
                "source_ref": str(eval_source_authority.source_id),
                "source_version": eval_source_authority.source_version,
                "license_ref": str(eval_source_authority.license_ref),
            }
            eval_scope_ref = str(uuid5(logical_key, "eval-actor-scope"))
            eval_policy_meta = {
                "project_id": str(inventory_project_id),
                "purpose": "INDEPENDENT_ACCEPTANCE",
                "retention_policy_id": str(audit_policy.retention_policy_id),
                "scope_ref": eval_scope_ref,
                "purpose_approval_ref": str(uuid5(logical_key, "eval-purpose-approval")),
                "source_time_partition_ref": str(uuid5(logical_key, "eval-time-part")),
                "leakage_check_ref": str(uuid5(logical_key, "eval-leakage")),
            }
            sample_batches = [
                (True, "核查门店A临期批次", str(store_a_batch_id)),
                (True, "核查门店B临期批次", str(store_b_batch_id)),
            ]
            eval_samples: list[dict[str, Any]] = []
            for idx, (required_flag, prompt_text, batch_val) in enumerate(sample_batches):
                sample_input_resp = seed_post("/api/v1/asset-contents", {
                    "kind": "EVALUATION_SAMPLE_INPUT",
                    "schema_version": "1.0.0",
                    "content": {
                        "kind": "EVALUATION_SAMPLE_INPUT",
                        "project_id": str(inventory_project_id),
                        "retention_policy_id": str(audit_policy.retention_policy_id),
                        **eval_source_meta,
                        "input": {
                            "text": prompt_text,
                            "resource_ids": [],
                            "variables": {"batch_id": batch_val},
                        },
                    },
                }, f"SIMULATED-inventory-sample-in-{idx}")
                sample_input_resp.raise_for_status()
                sample_in_id = UUID(sample_input_resp.json()["content_id"])
                grant(sample_in_id, "asset_content.read")
                eval_samples.append({
                    "environment_id": str(environment_id),
                    "organization_id": str(organization_id),
                    "sample_id": str(uuid5(logical_key, f"sample-{idx}")),
                    **eval_source_meta,
                    "input_ref": str(sample_in_id),
                    "expected_evidence_ids": [],
                    "expected_business_rule": prompt_text,
                    "actor_scope": eval_scope_ref,
                    "risk_class": "SIMULATED NORMAL",
                    "annotator_id": owner,
                    "reviewer_id": str(super_record.principal.principal_id),
                    "evaluation_version": str(uuid5(logical_key, f"eval-ver-{idx}")),
                    "required": required_flag,
                    "source_run_id": None,
                })

            sample_set_rev = publish_simulated_asset({
                "kind": "EVALUATION_SAMPLE_SET",
                "schema_version": "1.0.0",
                "content": {
                    "kind": "EVALUATION_SAMPLE_SET",
                    **eval_policy_meta,
                    "samples": eval_samples,
                },
            }, "SIMULATED-inventory-sample-set", [])

            dataset_rev = publish_simulated_asset({
                "kind": "EVALUATION_DATASET",
                "schema_version": "1.0.0",
                "content": {
                    "kind": "EVALUATION_DATASET",
                    "name": "SIMULATED 库存异常独立验收评估集",
                    **eval_policy_meta,
                    "source_set_ref": sample_set_rev["asset_revision_id"],
                    "passing_threshold": 1,
                    "threshold_basis_ref": str(uuid5(logical_key, "eval-threshold-basis")),
                },
            }, "SIMULATED-inventory-dataset", [
                {"resource_id": sample_set_rev["asset_id"], "version": "1"},
            ])

            rule_rev = publish_simulated_asset({
                "kind": "EVALUATION_WORKFLOW_RULE",
                "schema_version": "1.0.0",
                "content": {
                    "kind": "EVALUATION_WORKFLOW_RULE",
                    "project_id": str(inventory_project_id),
                    "expectations": [
                        {
                            "sample_id": item["sample_id"],
                            "output": {"batch_id": sample_batches[idx][2]},
                        }
                        for idx, item in enumerate(eval_samples)
                    ],
                },
            }, "SIMULATED-inventory-eval-rule", [])

            evaluator_rev = publish_simulated_asset({
                "kind": "EVALUATOR",
                "schema_version": "1.0.0",
                "content": {
                    "kind": "EVALUATOR",
                    "name": "SIMULATED 库存批次规则评估器",
                    "project_id": str(inventory_project_id),
                    "evaluator_kind": "RULE",
                    "rule_version_ref": rule_rev["asset_revision_id"],
                    "code_source_ref": None,
                    "model_configuration_ref": None,
                    "prompt_version": None,
                    "input_schema_ref": "urn:senly:lld:shared:1.0.0#/$defs/RunInput",
                    "output_schema_ref": (
                        "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSampleResult"
                    ),
                    "scope_ref": eval_scope_ref,
                    "budget_scope_id": str(budget_scope_id),
                    "service_objective_ref": str(uuid5(logical_key, "eval-obj")),
                },
            }, "SIMULATED-inventory-evaluator", [])

            submit_resp = seed_post(
                f"/api/v1/applications/{inventory_app_id}/submit",
                {
                    "revision": str(candidate_revision),
                    "reason": "提交库存异常处置应用进入独立评估",
                    "evaluation_ref": None,
                    "dependency_versions": [
                        {"resource_id": str(skill["skill_id"]),
                         "version": str(skill["skill_version"])},
                    ],
                },
                "SIMULATED-inventory-app-submit",
                str(candidate_revision),
            )
            submit_resp.raise_for_status()
            manifest_id = UUID(submit_resp.json()["evaluation_manifest_id"])
            grant(manifest_id, "evaluation.run")

            eval_resp = seed_post("/api/v1/evaluations", {
                "manifest_id": str(manifest_id),
                "dataset_version": dataset_rev["asset_revision_id"],
                "evaluator_version": evaluator_rev["asset_revision_id"],
            }, "SIMULATED-inventory-app-eval")
            eval_resp.raise_for_status()
            inventory_evaluation_id = UUID(eval_resp.json()["evaluation_id"])
            eval_run_id = UUID(eval_resp.json()["run_id"])
            delegate_evaluation_for_worker(
                environment.identity.subject, inventory_evaluation_id, eval_run_id,
            )

            eval_worker = EvaluationWorker(
                EvaluationService(
                    service,
                    AssetService(service.engine, model_schemas, asset_transaction_authority),
                    timedelta(hours=1),
                ),
                identity,
            )
            eval_token = SecretStr(environment.token(sub=eval_worker_rec.subject))
            eval_auth = identity.authenticate_service_token(eval_token)
            wire_token = wire_authenticated.set(eval_auth)
            try:
                if not eval_worker.dispatch_once(eval_auth, uuid4()):
                    raise RuntimeError("库存异常应用离线评估执行未就绪")
            finally:
                wire_authenticated.reset(wire_token)

            eval_client = TestClient(app, base_url=web_origin)
            try:
                owner_headers = {"Authorization": "Bearer " + environment.token()}
                eval_view_resp = eval_client.get(
                    f"/api/v1/evaluations/{inventory_evaluation_id}", headers=owner_headers,
                )
                eval_view_resp.raise_for_status()
                eval_view = eval_view_resp.json()
                if eval_view["state"] != "Completed" or eval_view["verdict"] != "Passed":
                    raise RuntimeError("库存异常应用独立评估未通过: " + json.dumps(eval_view))
                result_snapshot_ref = eval_view["result_snapshot_ref"]

                super_permissions: list[tuple[UUID, str]] = [
                    (inventory_project_id, "project.read"),
                    (inventory_app_id, "application.read"),
                    (inventory_app_id, "application.review"),
                    (inventory_app_id, "application.publish"),
                    (inventory_evaluation_id, "evaluation.read"),
                    (UUID(str(skill["skill_id"])), "asset_revision.read"),
                    (UUID(str(skill["skill_revision_id"])), "asset_revision.read"),
                    (UUID(str(skill["profile_id"])), "asset_revision.read"),
                    (input_schema_ref, "asset_content.read"),
                    (output_schema_ref, "asset_content.read"),
                    (UUID(str(sample_set_rev["asset_id"])), "asset_revision.read"),
                    (UUID(str(sample_set_rev["asset_revision_id"])), "asset_revision.read"),
                    (UUID(str(sample_set_rev["content_ref"])), "asset_content.read"),
                    (UUID(str(dataset_rev["asset_id"])), "asset_revision.read"),
                    (UUID(str(dataset_rev["asset_revision_id"])), "asset_revision.read"),
                    (UUID(str(dataset_rev["content_ref"])), "asset_content.read"),
                    (UUID(str(rule_rev["asset_id"])), "asset_revision.read"),
                    (UUID(str(rule_rev["asset_revision_id"])), "asset_revision.read"),
                    (UUID(str(rule_rev["content_ref"])), "asset_content.read"),
                    (UUID(str(evaluator_rev["asset_id"])), "asset_revision.read"),
                    (UUID(str(evaluator_rev["asset_revision_id"])), "asset_revision.read"),
                    (UUID(str(evaluator_rev["content_ref"])), "asset_content.read"),
                ]
                for sample_item in eval_samples:
                    super_permissions.append(
                        (UUID(str(sample_item["input_ref"])), "asset_content.read")
                    )
                wf_revision_ref = wf_resp.json().get("workflow_revision_ref")
                if wf_revision_ref is not None:
                    super_permissions.append((UUID(str(wf_revision_ref)), "asset_revision.read"))
                super_permissions.append((manifest_id, "evaluation.run"))
                grant_subject_resources(SUPER, super_permissions)
                reload_super()

                review_resp = eval_client.post(
                    f"/api/v1/applications/{inventory_app_id}/review",
                    json={
                        "revision": str(candidate_revision),
                        "decision": "APPROVE",
                        "reason": "独立签核库存异常处置标准应用",
                        "evaluation_ref": str(inventory_evaluation_id),
                        "evidence_refs": [str(result_snapshot_ref)],
                    },
                    headers={
                        "Authorization": "Bearer " + environment.token(sub=SUPER),
                        "If-Match": f'"{candidate_revision}"',
                        "Idempotency-Key": "SIMULATED-inventory-app-review",
                    },
                )
                if not review_resp.is_success:
                    raise RuntimeError(
                        f"库存异常应用签核失败 {review_resp.status_code}: {review_resp.text}"
                    )
                approved_app = review_resp.json()

                publish_app_resp = eval_client.post(
                    f"/api/v1/applications/{inventory_app_id}/publish",
                    json={
                        "application_id": str(inventory_app_id),
                        "revision": str(candidate_revision),
                        "evaluation_id": str(inventory_evaluation_id),
                        "review_ref": approved_app["review_ref"],
                        "dependency_versions": approved_app["definition"]["dependency_versions"],
                        "reason": "正式发布库存异常处置标准应用",
                    },
                    headers={
                        "Authorization": "Bearer " + environment.token(),
                        "If-Match": f'"{candidate_revision}"',
                        "Idempotency-Key": "SIMULATED-inventory-app-publish",
                    },
                )
                publish_app_resp.raise_for_status()
                published_app = publish_app_resp.json()
                if (
                    published_app["status"] != "Published"
                    or published_app["release_pointer"] is None
                    or published_app["release_pointer"]["status"] != "ACTIVE"
                ):
                    raise RuntimeError("库存异常处置应用发布指针未激活")
            finally:
                eval_client.close()

            business_permissions: list[tuple[UUID, str]] = [
                (organization_id, "project.read"),
                (inventory_project_id, "project.read"),
                (organization_id, "application.read"),
                (inventory_app_id, "application.read"),
                (inventory_app_id, "application.run"),
                (inventory_app_id, "run.create"),
                (inventory_app_id, "run.read"),
                (inventory_app_id, "result.read"),
                (organization_id, "object.read"),
                (organization_id, "mcp.read"),
                (organization_id, "mcp.invoke"),
                (UUID(str(skill["skill_id"])), "asset_revision.read"),
                (UUID(str(skill["skill_revision_id"])), "asset_revision.read"),
                (UUID(str(skill["profile_id"])), "asset_revision.read"),
                (input_schema_ref, "asset_content.read"),
                (output_schema_ref, "asset_content.read"),
            ]
            if wf_revision_ref is not None:
                business_permissions.append((UUID(str(wf_revision_ref)), "asset_revision.read"))
            grant_subject_resources(BUSINESS, business_permissions)
            grant_for_subject(
                SUPER,
                organization_id,
                developer_governance_actions
                + reviewer_governance_actions
                + (
                    "ontology.interface.manage",
                    "object.read",
                    "business_object.read",
                    "business_object.publish",
                    "mcp.read",
                    "mcp.write",
                    "mcp.invoke",
                    "application.run",
                ),
            )
            grant_subject_resources(SUPER, [
                (profile_id, "harness.profile.publish"),
                (profile_id, "harness.profile.bind"),
                (inventory_app_id, "harness.profile.bind"),
                (inventory_app_id, "wait.decide"),
            ])
            grant_subject_resources(ADMIN, [
                (inventory_app_id, "application.read"),
                (inventory_app_id, "wait.decide"),
            ])
            reload_super()

            grant(profile_id, "harness.profile.write")
            profile_releases = ProfileReleases(harness_store)
            validated_profile = profile_releases.validate(
                gov_ctx(profile_id, "harness.profile.write"),
                profile_id, "1", inventory_evaluation_id,
            )
            published_profile = profile_releases.publish(
                super_ctx(profile_id, "harness.profile.publish"),
                profile_id, validated_profile.version,
            )
            bound_profile = profile_releases.bind(
                super_ctx(inventory_app_id, "harness.profile.bind"),
                profile_id, published_profile.version, inventory_app_id, canary=False,
            )
            if (bound_profile.status.value, bound_profile.offline_gate_status.value) != (
                "Active", "Passed",
            ):
                raise RuntimeError("库存异常 Harness 配置未处于 Active/Passed 状态")

            mcp_service_id: str | None = None
            if settings.tool_mcp_endpoint:
                mcp_service = mcp_gateway.save_service(
                    gov_ctx(organization_id, "mcp.write"),
                    McpServiceInput(
                        name="SIMULATED 医药仓储 MCP 服务",
                        protocol_version="2026-07-28",
                        transport=McpTransport.STREAMABLE_HTTP,
                        endpoint=settings.tool_mcp_endpoint[0],
                        command=None,
                        credential_ref="SIMULATED-INVENTORY-MCP",
                        scope=McpScope.CONFIRM_WRITE,
                        test_role="运营主管",
                        supported_versions=["2026-07-28"],
                    ),
                    "SIMULATED-inventory-mcp-service",
                    environment.identity.principal.display_name,
                )
                mcp_service_id = str(mcp_service.service_id)
                manifest_mcp_refs = ["inventory_hold", "inventory_status"]
                manifest_allowlist = [settings.tool_mcp_endpoint[0]]
            else:
                manifest_mcp_refs = []
                manifest_allowlist = []

            asset_revision = UUID(str(skill["skill_revision_id"]))
            grant(asset_revision, "asset_revision.read")
            select_seed_scope()
            created = seed_post("/api/v1/plugins/packages", {
                "asset_revision_id": str(asset_revision), "name": "SIMULATED 库存异常处置",
                "category": "StarterPack", "visibility_scope": "ORG_ONLY", "position_ids": [],
                "manifest": {
                    "plugin_code": "inventory-exception", "version": pack.version,
                    "entrypoint": "SKILL.md", "skill_refs": [skill["skill_id"]],
                    "context_profile_ref": skill["profile_id"],
                    "mcp_tool_refs": manifest_mcp_refs,
                    "ontology_deps": [f"{pack.pack_id}@{pack.version}"],
                    "outbound_allowlist": manifest_allowlist,
                },
            }, "SIMULATED-inventory-plugin")
            if not created.is_success:
                raise RuntimeError(f"插件包创建失败 {created.status_code}: {created.text}")
            plugin = created.json()
            plugin_id = UUID(plugin["plugin_id"])
            scanned = seed_post(
                f"/api/v1/plugins/packages/{plugin_id}/scan", {},
                "SIMULATED-inventory-plugin-scan", plugin["version"],
            )
            if not scanned.is_success:
                raise RuntimeError(f"插件包扫描失败 {scanned.status_code}: {scanned.text}")
            grant_for_subject(SUPER, asset_revision, ("asset_revision.read",))
            grant_for_subject(SUPER, UUID(str(skill["profile_id"])), ("asset_revision.read",))
            grant_for_subject(SUPER, plugin_id, ("plugin.package.approve",))
            client = TestClient(app, base_url=web_origin)
            try:
                published = client.post(
                    f"/api/v1/plugins/packages/{plugin_id}/approve", headers={
                        "Authorization": "Bearer " + environment.token(sub=SUPER),
                        "If-Match": '"' + scanned.json()["package"]["version"] + '"',
                        "Idempotency-Key": "SIMULATED-inventory-plugin-approve",
                    },
                )
                published.raise_for_status()
            finally:
                client.close()
            if published.json()["status"] != "Published":
                raise ValueError("库存异常插件审核尚未通过")

            installation_id: str | None = None
            if mcp_service_id is not None:
                mcp_uuid = UUID(mcp_service_id)
                grant_subject_resources(SUPER, [
                    (organization_id, "mcp.read"),
                    (organization_id, "mcp.write"),
                    (plugin_id, "plugin.installation.write"),
                    (plugin_id, "plugin.credential.write"),
                    (plugin_id, "plugin.credential.test"),
                ])
                reload_super()
                installed = installations.install(
                    super_ctx(plugin_id, "plugin.installation.write"),
                    PluginInstallRequest(
                        plugin_id=plugin_id,
                        target_organization_id=organization_id,
                        canary_pct=100,
                    ),
                    frozenset(),
                )
                installation_id = str(installed.installation_id)
                grant_for_subject(SUPER, installed.installation_id, ("plugin.mcp.review",))
                reload_super()
                remote_snapshot = asyncio.run(
                    mcp_gateway.discover_snapshot(
                        super_ctx(organization_id, "mcp.read"), mcp_uuid, {},
                    )
                )
                mcp_drifts.set_initial_baseline(
                    super_ctx(installed.installation_id, "plugin.mcp.review"),
                    installed.installation_id,
                    mcp_uuid,
                    remote_snapshot,
                )
                asyncio.run(
                    mcp_gateway.discover(gov_ctx(organization_id, "mcp.write"), mcp_uuid, {})
                )
                with tooling_engine.begin() as tool_conn:
                    set_scope(tool_conn, RunScope(environment_id, organization_id, UUID(int=0)))
                    tool_now = datetime.now(UTC)
                    for t_id, t_name, t_op, t_mode in (
                        ("TOOL-INV-STATUS", "查询库存批次状态", "inventory_status", "Read"),
                        ("TOOL-INV-HOLD", "库存批次冻结建单", "inventory_hold", "Write"),
                    ):
                        tool_conn.execute(tooling_store.tool.insert().values(
                            environment_id=str(environment_id),
                            organization_id=str(organization_id),
                            tool_id=t_id,
                            revision=1,
                            created_at=tool_now,
                            created_by=owner,
                            updated_at=tool_now,
                            name=t_name,
                            category="库存异常",
                            system_name="WMS",
                            protocol="MCP",
                            operation=t_op,
                            mode=t_mode,
                            tool_version="1",
                            status="Enabled",
                            scope="当前组织",
                            resource_scope="库存批次",
                            credential_ref="SIMULATED-INVENTORY-MCP",
                            owner_name=environment.identity.principal.display_name,
                            api_id=None,
                            mcp_service_id=mcp_service_id,
                            endpoint=None,
                            input_schema={"type": "object"},
                            output_schema={"type": "object"},
                            policy={
                                "write_mode": (
                                    "confirm_and_approval" if t_mode == "Write" else "read_only"
                                ),
                                "resource_scope": "库存批次",
                                "credential_ref": "SIMULATED-INVENTORY-MCP",
                                "approval_required": t_mode == "Write",
                                "idempotency_key_field": "business_key",
                                "result_query": "按业务唯一键只读核查",
                                "postcondition": "源系统返回唯一单据编号",
                                "parameter_consistency": "来源版本 + 产物版本 + 参数摘要",
                            },
                            verification_state="Passed",
                        ))
                        tool_conn.execute(tooling_store.tool_version.insert().values(
                            environment_id=str(environment_id),
                            organization_id=str(organization_id),
                            tool_id=t_id,
                            tool_version="1",
                            registered_at=tool_now,
                            actor=environment.identity.principal.display_name,
                            change_note="SIMULATED Starter Pack MCP 工具登记",
                            status="Enabled",
                        ))
                if settings.plugin_idp_endpoint and settings.plugin_idp_secret_file is not None:
                    idp_secret_raw = json.loads(settings.plugin_idp_secret_file.read_bytes())
                    credential_bindings.save(
                        super_ctx(plugin_id, "plugin.credential.write"),
                        CredentialInput.model_validate({
                            "expected_version": "1",
                            "plugin_id": plugin_id,
                            "token_endpoint": settings.plugin_idp_endpoint[0],
                            "delegated_scopes": ["mcp.read", "mcp.write"],
                            "client_id": idp_secret_raw["client_id"],
                            "client_secret": idp_secret_raw["client_secret"],
                        }),
                        "1",
                    )

            fixture: dict[str, str] = {
                "ontology_pack_id": pack.pack_id,
                "ontology_pack_version": pack.version,
                "ontology_source_id": str(inv_source_id),
                "stock_batch_type_id": str(stock_batch_def.object_type_id),
                "store_a_id": str(store_a_id),
                "store_b_id": str(store_b_id),
                "store_a_batch_id": str(store_a_batch_id),
                "store_b_batch_id": str(store_b_batch_id),
                "inventory_project_id": str(inventory_project_id),
                "inventory_application_id": str(inventory_app_id),
                "inventory_manifest_id": str(manifest_id),
                "inventory_dataset_version": str(dataset_rev["asset_revision_id"]),
                "inventory_evaluator_version": str(evaluator_rev["asset_revision_id"]),
                "inventory_evaluation_id": str(inventory_evaluation_id),
                "harness_profile_id": str(profile_id),
                "harness_profile_revision": bound_profile.revision,
                "mandatory_hook_id": str(mandatory_hook_id),
                "plugin_id": str(plugin_id),
                "plugin_version": plugin["manifest"]["version"],
            }
            if mcp_service_id is not None:
                fixture["mcp_service_id"] = mcp_service_id
            if installation_id is not None:
                fixture["plugin_installation_id"] = installation_id
            return fixture

        def register_model_input_source(
            content_value: dict[str, Any], authority: SimulatedSourceAuthority,
            policy_id: UUID, policy_version: int, service_token: SecretStr,
            *, restore: bool,
        ) -> dict[str, Any]:
            content = AssetContentView.model_validate(content_value)
            definition = ModelVerificationInputDefinition.model_validate(content.content)
            service_identity = identity.authenticate_service_token(service_token)
            current_service = identity.read_current(service_identity)
            ownership = current_service.service_ownership
            now = datetime.now(UTC)
            if (
                content.environment_id != environment_id
                or content.organization_id != organization_id
                or content.kind != "MODEL_VERIFICATION_INPUT"
                or content.created_by != environment.identity.principal.principal_id
                or definition.owner_id != environment.identity.principal.principal_id
                or definition.purpose != create_request.purpose
                or authority.purpose != definition.purpose
                or current_service.principal.kind != Kind.SERVICE
                or current_service.environment_id != environment_id
                or ownership is None
                or ownership.organization_id != organization_id
                or ownership.purpose != definition.purpose
                or ownership.responsible_employee_id != definition.owner_id
                or not ownership.valid_from <= now < ownership.valid_until
            ):
                raise PermissionError("模型验证来源需要当前员工、服务主体及用途")
            matches = [
                binding for binding in definition.source_bindings
                if binding.source_policy_ref == policy_id
                and int(binding.source_policy_version) == policy_version
                and binding.source_id == authority.source_id
                and binding.source_version == authority.source_version
                and int(binding.acl_version) == authority.acl_version
                and binding.license_ref == authority.license_ref
                and binding.retention_policy_id == authority.retention_policy_id
            ]
            if (
                len(matches) != 1
                or str(authority.source_id) not in {item.root for item in definition.source_refs}
                or definition.retention_policy_id != authority.retention_policy_id
            ):
                raise ValueError("模型验证输入与原来源绑定不一致")
            source_ref = "urn:senly:asset-content:" + str(content.content_id)
            for principal_id in (definition.owner_id, current_service.principal.principal_id):
                if not restore:
                    register_simulated_source(
                        policy_engine, environment_id=environment_id,
                        organization_id=organization_id, principal_id=principal_id,
                        authority=authority, policy_id=policy_id, policy_version=policy_version,
                        source_ref=source_ref, validity=policy_validity,
                    )
                read_simulated_source(
                    policy_engine, environment_id=environment_id,
                    organization_id=organization_id, principal_id=principal_id,
                    authority=authority, policy_id=policy_id, policy_version=policy_version,
                    source_ref=source_ref,
                )
            return {"source_policy_ref": str(policy_id), "source_ref": source_ref}

        app.state.register_model_input_source = register_model_input_source

        def seed_model_verification_policy() -> None:
            nonlocal model_references, model_definition
            selected = seed_post(
                "/api/v1/context/data-processing-policy",
                {
                    "processing_region": model_definition.definition.region,
                    "provider": model_definition.definition.provider,
                    "task_retention": "1小时",
                    "audit_retention": "1小时",
                    "personal_memory": "禁用",
                    "export_permission": "禁用",
                    "effective_version": "SIMULATED-M03-1",
                    "frozen_retention": "原结果沿用登记的处理期限",
                    "export_record": "无导出记录",
                    "region_policy_version": "SIMULATED-local-1",
                },
                "SIMULATED-M03-processing-policy",
            )
            if selected.status_code != 200:
                raise RuntimeError(f"SIMULATED模型数据处理政策保存失败 {selected.status_code}")
            model_references = model_references.model_copy(update={
                "data_policy_ref": UUID(selected.json()["policy_id"]),
            })
            model_definition = simulated_model_draft(
                environment.identity.principal.principal_id, model_references,
            )

        def register_model_verification_canceller() -> None:
            if identity_store.read_identity(environment.identity.issuer, cancellation_subject):
                return
            verified_worker = identity_store.read_identity(
                environment.identity.issuer, MODEL_VERIFICATION_SUBJECT,
            )
            if verified_worker is None or verified_worker.service_ownership is None:
                raise PermissionError("模型验证取消缺少原服务归属")
            ownership = verified_worker.service_ownership
            cancellation_grant = ResourceGrant(
                environment_id=environment_id, organization_id=organization_id,
                resource_id=current_model["model_id"], action="model.verification.reconcile",
                purpose=ownership.purpose, grant_id=uuid4(), approval_ref=ownership.approval_ref,
                valid_from=ownership.valid_from, valid_until=ownership.valid_until, revoked_at=None,
            )
            identity_store.put_identity(verified_worker.model_copy(update={
                "subject": cancellation_subject,
                "principal": PrincipalView(
                    principal_id=uuid5(organization_id, cancellation_subject), kind=Kind.SERVICE,
                    display_name="SIMULATED模型验证取消核查服务", status="Active",
                ),
                "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
                "grants": (cancellation_grant,), "delegations": (), "policy_version": "1",
            }))

        def seed_model_verification(runtime: SimulationModelVerification) -> None:
            model_id = current_model["model_id"]
            for action in (
                "model.verify", "model.access.request", "model.enable",
                "usage_reconciliation.execute",
            ):
                grant(model_id, action)
            model = model_registry.get(
                identity.authorize_record(environment.identity, AccessRequest(
                    environment_id=environment_id, organization_id=organization_id,
                    resource_id=model_id, action="model.read", purpose=create_request.purpose,
                ), identity_store.read_identity),
                model_id,
            )
            scope_id = uuid4()
            bounds: ModelVerificationScope = {
                "environment_id": environment_id, "organization_id": organization_id,
                "purpose": create_request.purpose,
            }
            owner = environment.identity.principal.principal_id
            service_id = uuid5(organization_id, MODEL_VERIFICATION_SUBJECT)
            ownership = ServiceOwnership(
                organization_id=organization_id, department_id=uuid4(),
                responsible_employee_id=owner, cost_center_id=uuid4(), budget_scope_id=scope_id,
                purpose=create_request.purpose, valid_from=audit_policy.valid_from,
                valid_until=audit_policy.valid_until, approval_ref=uuid4(),
            )
            worker = environment.identity.model_copy(update={
                "subject": MODEL_VERIFICATION_SUBJECT,
                "principal": PrincipalView(
                    principal_id=service_id, kind=Kind.SERVICE,
                    display_name="SIMULATED模型验证服务", status="Active",
                ),
                "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
                "grants": (), "delegations": (), "service_ownership": ownership,
                "policy_version": "1",
            })
            identity_store.put_identity(worker)
            token = SecretStr(environment.token(sub=MODEL_VERIFICATION_SUBJECT))
            source = SimulatedSourceAuthority(
                source_id=uuid4(), source_version="SIMULATED-M03-original-1", license_ref=uuid4(),
                retention_policy_id=model.definition.retention_policy_id, acl_version=1,
                purpose=create_request.purpose, max_bytes=100_000, max_pages=1,
            )
            source_policy = uuid4()

            def register_source(content: dict[str, Any]) -> None:
                register_model_input_source(content, source, source_policy, 1, token, restore=False)

            input_asset = publish_simulated_asset(
                {
                    "kind": "MODEL_VERIFICATION_INPUT", "schema_version": "1.0.0",
                    "content": verification_input(
                        model, create_request.purpose, source, source_policy,
                    ),
                },
                "SIMULATED-M03-input", [], register_source,
            )
            input_id = UUID(input_asset["asset_revision_id"])
            input_resource_id = UUID(input_asset["asset_id"])
            grant(input_resource_id, "asset_revision.read")
            budget_context = identity.authorize_record(environment.identity, AccessRequest(
                **bounds, resource_id=organization_id, action="budget_scope.create",
            ), identity_store.read_identity)
            with model_engine.begin() as connection:
                price = register_verification_budget(
                    connection, model, budget_context, scope_id, audit_policy.valid_until,
                )
            profile_asset = publish_simulated_asset(
                {"kind": "MODEL_VERIFICATION_PROFILE", "schema_version": "1.0.0",
                 "content": runtime.profile(
                    model, create_request.purpose, input_id, input_asset["checksum"], scope_id,
                    price, audit_policy.valid_until,
                 )},
                "SIMULATED-M03-profile", [{"resource_id": str(input_resource_id), "version": "1"}],
            )
            profile_id = UUID(profile_asset["asset_revision_id"])
            resources_by_action = (
                (model_id, "model.verify"), (organization_id, "context.policy.read"),
                (input_id, "asset_revision.read"), (input_resource_id, "asset_revision.read"),
                (profile_id, "asset_revision.read"),
            )
            service_grants = tuple(ResourceGrant(
                **bounds, resource_id=resource, action=action,
                grant_id=uuid4(), approval_ref=ownership.approval_ref,
                valid_from=ownership.valid_from, valid_until=ownership.valid_until, revoked_at=None,
            ) for resource, action in resources_by_action)
            dispatch = ServiceDelegation(
                **bounds, delegation_id=uuid5(service_id, str(owner)), executor_id=service_id,
                initiator_id=owner, initiator_issuer=environment.identity.issuer,
                initiator_subject=environment.identity.subject,
                initiator_authentication_version=environment.identity.authentication_version,
                executor_authentication_version=worker.authentication_version,
                department_id=ownership.department_id, responsible_employee_id=owner,
                cost_center_id=ownership.cost_center_id, budget_scope_id=scope_id,
                resource_ids=tuple(resource for resource, _ in resources_by_action),
                actions=tuple(dict.fromkeys(action for _, action in resources_by_action)),
                valid_from=ownership.valid_from, valid_until=ownership.valid_until,
                revoked_at=None, approval_ref=ownership.approval_ref,
            )
            identity_store.put_identity(worker.model_copy(update={
                "grants": service_grants, "delegations": (dispatch,), "policy_version": "2",
            }))
            requested_by = identity.authorize_record(environment.identity, AccessRequest(
                **bounds, resource_id=model_id, action="model.access.request",
            ), identity_store.read_identity)
            requested = model_access.request(
                requested_by,
                ModelAccessDefinition(
                    model_id=model_id, model_revision=int(model.revision),
                    consumer_kind="APPLICATION", consumer_id=runtime.application_id,
                    application_id=runtime.application_id, environment="TEST",
                    purpose=create_request.purpose, actions=["model.call"],
                    scope_ref=organization_id, budget_scope_id=scope_id,
                    quota_policy_ref=ownership.approval_ref,
                    valid_from=ownership.valid_from, expires_at=ownership.valid_until,
                    reason="SIMULATED模型验证的指定应用与预算",
                ),
                "SIMULATED-M03-access-request",
            )
            approval = ResourceGrant(
                **bounds, resource_id=requested.access_id, action="model.access.approve",
                grant_id=uuid4(), approval_ref=uuid4(), valid_from=ownership.valid_from,
                valid_until=ownership.valid_until, revoked_at=None,
            )
            reviewer = secondary.model_copy(update={
                "grants": (*secondary.grants, approval),
                "policy_version": str(int(secondary.policy_version) + 1),
            })
            identity_store.put_identity(reviewer)
            approved_by = identity.authorize_record(reviewer, AccessRequest(
                **bounds, resource_id=requested.access_id, action="model.access.approve",
            ), identity_store.read_identity)
            model_access.decide(
                approved_by, requested.access_id,
                decision="APPROVE", expected_version=requested.version,
                reason="SIMULATED独立批准模型验证应用的调用范围",
                key="SIMULATED-M03-access-approval",
            )

        def prepare_project_model_debug(budget_id: UUID) -> dict[str, str | int]:
            projects = prepare_project_schemas()
            app_id = UUID(str(projects["application_id"]))
            model_id = current_model["model_id"]
            grant(model_id, "model.call")
            grant(organization_id, "context.policy.read")
            bounds: ModelVerificationScope = {
                "environment_id": environment_id, "organization_id": organization_id,
                "purpose": create_request.purpose,
            }

            def headers() -> dict[str, str]:
                return {"Authorization": "Bearer " + environment.token(),
                        "Idempotency-Key": str(uuid4())}

            with TestClient(app, base_url=web_origin) as client:
                model = client.get(f"/api/v1/models/{model_id}", headers=headers())
                model.raise_for_status()
                registered = client.post("/api/v1/models", json={
                    **model_definition.model_dump(mode="json"), "name": "SIMULATED备用模型",
                }, headers=headers())
                registered.raise_for_status()
                alternate = registered.json()
                grant(UUID(alternate["model_id"]), "model.read")
                primary = {"resource_id": str(model_id), "version": model.json()["revision"]}
                standby = {"resource_id": alternate["model_id"], "version": alternate["revision"]}
                path = f"/api/v1/applications/{app_id}"
                current = client.get(path, headers=headers())
                current.raise_for_status()
                draft = current.json()
                saved = client.patch(path, json={"definition": {
                    **draft["definition"], "dependency_versions": [primary, standby],
                    "processing_region": model.json()["definition"]["region"],
                    "budget_scope_id": str(budget_id), "inference_policy": {
                        "primary_model": primary, "standby_model": standby, "temperature": 0.4,
                        "max_output_tokens": 256, "timeout_seconds": 4, "max_cost_cny": "0.02",
                    },
                }}, headers={**headers(), "If-Match": f'"{draft["revision"]}"'})
                saved.raise_for_status()
            requesting = identity.authorize_record(environment.identity, AccessRequest(
                **bounds, resource_id=model_id, action="model.access.request",
            ), identity_store.read_identity)
            requested = model_access.request(requesting, ModelAccessDefinition(
                model_id=model_id, model_revision=int(primary["version"]),
                consumer_kind="APPLICATION",
                consumer_id=app_id, application_id=app_id, environment="TEST",
                purpose=create_request.purpose, actions=["model.call"], scope_ref=organization_id,
                budget_scope_id=budget_id, quota_policy_ref=requesting.approval_ref,
                valid_from=audit_policy.valid_from, expires_at=audit_policy.valid_until,
                reason="SIMULATED工作流调试模型和预算授权",
            ), f"SIMULATED-debug-model-access/{app_id}")
            reviewer = identity_store.read_identity(secondary.issuer, secondary.subject)
            if reviewer is None:
                raise LookupError("SIMULATED模型调试缺少独立复核员工")
            reviewer = reviewer.model_copy(update={
                "policy_version": str(int(reviewer.policy_version) + 1),
                "grants": (*reviewer.grants, ResourceGrant(
                    **bounds, resource_id=requested.access_id, action="model.access.approve",
                    grant_id=uuid4(), approval_ref=uuid4(), valid_from=audit_policy.valid_from,
                    valid_until=audit_policy.valid_until, revoked_at=None,
                )),
            })
            identity_store.put_identity(reviewer)
            approving = identity.authorize_record(reviewer, AccessRequest(
                **bounds, resource_id=requested.access_id, action="model.access.approve",
            ), identity_store.read_identity)
            model_access.decide(
                approving, requested.access_id, decision="APPROVE",
                expected_version=requested.version, reason="SIMULATED独立批准工作流调试应用调用",
                key=f"SIMULATED-debug-approve/{app_id}",
            )
            return {**projects, "application_revision": saved.json()["revision"]}

        def seed_domains() -> dict[str, str]:
            seeded: dict[str, str] = {}
            seed_training_courses(
                training_engine, environment_id, organization_id,
                actor_id=environment.identity.principal.principal_id,
            )
            if settings.preview_accounts:
                for seed_reference, domain_engine in (
                    (seed_suppliers_data, suppliers_engine),
                    (seed_support_tickets, support_engine),
                    (seed_membership_data, membership_engine),
                    (seed_recall_notices, recall_engine),
                    (seed_replenishment_plans, replenishment_engine),
                    (seed_followup_tasks, followup_engine),
                    (seed_readiness_data, readiness_engine),
                    (seed_semantics_data, semantics_engine),
                    (seed_data_reference, data_engine),
                    (seed_acceptance_data, acceptance_engine),
                    (seed_adoption_data, adoption_engine),
                    (seed_context_reference, context_engine),
                ):
                    seed_reference(
                        domain_engine,
                        environment_id,
                        organization_id,
                        actor_id=environment.identity.principal.principal_id,
                    )
            knowledge_response = seed_post(
                "/api/v1/knowledge/documents",
                {
                    "scope": "ENTERPRISE",
                    "title": "SIMULATED知识接线样例",
                    "category": "运营规范",
                    "body": "这是接线窗口播种的最小可运行知识记录，用于验证知识读取与写入。",
                    "tags": ["接线验证"],
                },
                "SIMULATED-wire-knowledge-seed",
            )
            if knowledge_response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED知识播种未通过，状态码" + str(knowledge_response.status_code)
                )
            seeded["knowledge_document_id"] = knowledge_response.json()["doc_id"]
            conversation_response = seed_post(
                "/api/v1/conversation/threads", {}, "SIMULATED-wire-conversation-seed"
            )
            if conversation_response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED会话播种未通过，状态码" + str(conversation_response.status_code)
                )
            seeded["conversation_thread_id"] = conversation_response.json()["thread_id"]
            select_seed_scope()
            opportunities_response = seed_post(
                "/api/v1/opportunities/requests",
                {
                    "title": "SIMULATED机会接线样例",
                    "system": "SIMULATED接线",
                    "scope": "接线验证",
                    "goal": "验证机会域读取与写入。",
                    "acceptance": "创建成功并能够回读。",
                    "due_date": "2026-12-31",
                    "department": "接线窗口",
                    "intent": "draft",
                },
                "SIMULATED-wire-opportunities-seed",
            )
            if opportunities_response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED机会播种未通过，状态码" + str(opportunities_response.status_code)
                )
            seeded["opportunities_request_id"] = opportunities_response.json()["request_id"]
            assets_response = seed_post(
                "/api/v1/asset-contents",
                {
                    "kind": "SEPARATION_POLICY",
                    "schema_version": "1.0.0",
                    "content": {
                        "kind": "SEPARATION_POLICY",
                        "name": "SIMULATED接线职责分离",
                        "owner_id": str(environment.identity.principal.principal_id),
                        "scope_ref": str(organization_id),
                        "source_policy_ref": str(uuid4()),
                        "rules": [],
                    },
                },
                "SIMULATED-wire-assets-seed",
            )
            if assets_response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED资产播种未通过，状态码" + str(assets_response.status_code)
                )
            content_id = UUID(assets_response.json()["content_id"])
            grant(content_id, "asset_content.read")
            seeded["asset_content_id"] = str(content_id)
            operations_sync = seed_post(
                "/api/v1/inventory/exceptions/sync", {}, "SIMULATED-wire-operations-sync"
            )
            if operations_sync.status_code != 200:
                raise RuntimeError(
                    "SIMULATED库存同步未通过，状态码" + str(operations_sync.status_code)
                )
            operations_case_id = str(CASE_IDS["INV-0248"])
            recommendation_response = seed_post(
                "/api/v1/inventory/exceptions/" + operations_case_id + "/recommendations",
                {"reason": "按当前库存快照计算"},
                "SIMULATED-wire-operations-recommend",
            )
            if recommendation_response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED库存建议未通过，状态码" + str(recommendation_response.status_code)
                )
            recommendation = recommendation_response.json()
            confirmed_response = seed_patch(
                "/api/v1/inventory/recommendations/" + recommendation["recommendation_id"],
                recommendation_patch(quantity="56"),
                "SIMULATED-wire-operations-confirm",
                str(recommendation["version"]),
            )
            if confirmed_response.status_code != 200:
                raise RuntimeError(
                    "SIMULATED库存建议确认未通过，状态码" + str(confirmed_response.status_code)
                )
            confirmed = confirmed_response.json()
            # 历史审批样本用于核验原单回读。
            marker = importing_historical_inventory_approval.set(not settings.preview_accounts)
            try:
                approval_response = seed_post(
                    "/api/v1/inventory/approvals",
                    approval_payload(
                        str(confirmed["recommendation_id"]),
                        str(confirmed["version"]),
                        valid_until="2027-12-08T10:00:00Z",
                        approver_id=str(environment.identity.principal.principal_id),
                        approver_name=environment.identity.principal.display_name,
                    ),
                    "SIMULATED-wire-operations-approval",
                )
            finally:
                importing_historical_inventory_approval.reset(marker)
            if approval_response.status_code != 201:
                raise RuntimeError(
                    "SIMULATED库存审批未通过，状态码"
                    + str(approval_response.status_code)
                    + ": "
                    + approval_response.text
                )
            approval = approval_response.json()
            decided_response = seed_post(
                "/api/v1/inventory/approvals/" + approval["approval_id"] + "/decisions",
                {
                    "decision": "approve",
                    "reason": "核对批准数量、金额与有效期后决定",
                    "authority_ref": "AUTH-1107-0248",
                },
                "SIMULATED-wire-operations-decide",
                str(approval["version"]),
            )
            if decided_response.status_code != 200:
                raise RuntimeError(
                    "SIMULATED库存审批决定未通过，状态码" + str(decided_response.status_code)
                )
            if settings.preview_accounts:
                seed_desktop_reference(
                    desktop_engine,
                    environment_id,
                    organization_id,
                    actor_id=environment.identity.principal.principal_id,
                )
            seeded["operations_case_number"] = "INV-0248"
            seeded["operations_approval_id"] = decided_response.json()["approval_id"]
            return seeded

        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=settings.host,
                port=settings.port,
                http="h11",
                ws="none",
                access_log=False,
                log_level="error",
            )
        )
        export_worker_stop = Event()
        export_worker_owner = uuid4()
        export_worker_executor = ThreadPoolExecutor(max_workers=1)
        export_worker: Future[None] | None = None
        model_worker_stop = Event()
        model_worker_owner = uuid4()
        model_worker_executor = ThreadPoolExecutor(max_workers=1)
        model_worker_future: Future[None] | None = None
        notification_worker_stop = Event()
        notification_worker_owner = uuid4()
        notification_worker_executor = ThreadPoolExecutor(max_workers=1)
        notification_worker_future: Future[None] | None = None
        delivery_worker_stop = Event()
        delivery_worker_executor = ThreadPoolExecutor(max_workers=1)
        delivery_worker_future: Future[None] | None = None
        service_worker_stop = Event()
        service_worker_executor = ThreadPoolExecutor(max_workers=7)
        service_workers: list[Future[None]] = []

        def run_service_worker(
            subject: str, process: Callable[[AuthenticatedIdentity, SecretStr], bool],
        ) -> None:
            token: SecretStr | None = None
            renew_at = datetime.min.replace(tzinfo=UTC)
            try:
                while not service_worker_stop.is_set():
                    now = datetime.now(UTC)
                    if token is None or now >= renew_at:
                        lifetime = timedelta(seconds=settings.worker_token_lifetime_seconds)
                        token = SecretStr(environment.token(
                            sub=subject, exp=(now + lifetime).timestamp()
                        ))
                        renew_at = now + lifetime / 2
                    authenticated = identity.authenticate_service_token(token)
                    marker = wire_authenticated.set(authenticated)
                    try:
                        processed = process(authenticated, token)
                    finally:
                        wire_authenticated.reset(marker)
                    if not processed:
                        service_worker_stop.wait(0.25)
            finally:
                if not service_worker_stop.is_set():
                    server.should_exit = True

        def run_access_grant_worker(
            subject: str, action: str, process: Callable[[SourceAccess], bool],
        ) -> None:
            def authorized(authenticated: AuthenticatedIdentity, _token: SecretStr) -> bool:
                context = identity.authorize(authenticated, AccessRequest(
                    environment_id=environment_id, organization_id=organization_id,
                    resource_id=organization_id, action=action, purpose=create_request.purpose,
                ))
                return process(SourceAccess(context, authenticated, None))

            run_service_worker(subject, authorized)

        def run_export_worker() -> None:
            try:
                while not export_worker_stop.is_set():
                    if not identity_exports.run_once(
                        environment_id, organization_id, export_worker_owner
                    ):
                        export_worker_stop.wait(0.25)
            finally:
                if not export_worker_stop.is_set():
                    server.should_exit = True

        published_workflows = PublishedWorkflowWorker(schema_debug, identity)

        def run_model_export_worker() -> None:
            try:
                while not model_worker_stop.is_set():
                    exported = model_export_worker.run_once(
                        environment_id, organization_id, model_worker_owner
                    )
                    verified = False
                    recovered = False
                    if verification_runtime is not None:
                        marker = wire_authenticated.set(None)
                        try:
                            verified = verification_runtime.scheduler.reconcile_cancelled(
                                environment_id, organization_id,
                                reconcile_verification_cancellation,
                            )
                            if not verified and not verification_paused.is_set():
                                verified = verification_runtime.scheduler.run_once(
                                    environment_id, organization_id, model_worker_owner,
                                )
                            recovered = schema_debug.recover_model_once(
                                environment_id, organization_id, model_worker_owner, identity,
                            )
                        finally:
                            wire_authenticated.reset(marker)
                    advanced = published_workflows.dispatch_once(environment_id, organization_id)
                    if not exported and not verified and not recovered and not advanced:
                        model_worker_stop.wait(0.25)
            finally:
                if not model_worker_stop.is_set():
                    server.should_exit = True

        def run_notification_worker() -> None:
            try:
                while not notification_worker_stop.is_set():
                    with worker_identity_lock:
                        authenticated = authenticate_worker()
                        marker = worker_authenticated.set(authenticated)
                        try:
                            context = identity.authorize(authenticated, AccessRequest(
                                environment_id=environment_id, organization_id=organization_id,
                                resource_id=organization_id, action="notification.consume",
                                purpose=create_request.purpose,
                            ))
                            notification_worker.mark_expired_unknown(context)
                            discovered = notification_worker.discover(context)
                            processed = notification_worker.run_once(
                                context, notification_worker_owner
                            )
                        finally:
                            worker_authenticated.reset(marker)
                    exported = notice_exports.run_once(
                        environment_id, organization_id, notification_worker_owner,
                    )
                    if not discovered and not processed and not exported:
                        notification_worker_stop.wait(0.25)
            finally:
                if not notification_worker_stop.is_set():
                    server.should_exit = True

        def run_delivery_worker() -> None:
            try:
                while not delivery_worker_stop.is_set():
                    with worker_identity_lock:
                        sender = authenticate_worker()
                        sender_context = identity.authorize(sender, AccessRequest(
                            environment_id=environment_id, organization_id=organization_id,
                            resource_id=organization_id, action="notification.deliver",
                            purpose=create_request.purpose,
                        ))
                        deliveries.recover_expired(sender, sender_context)
                        deliveries.settle_saved_confirmations(
                            sender, sender_context, resume_delivery_session, bind_delivery
                        )
                        for (
                            authenticated, context, scope, connection_id
                        ) in deliveries.connections():
                            bind_delivery(authenticated, lambda a=authenticated, c=context,
                                          s=sender, sc=sender_context, selected=scope,
                                          cid=connection_id: deliveries.settle_confirmations(
                                a, c, s, sc, selected, cid
                            ))
                            claimed = bind_delivery(
                                authenticated,
                                lambda a=authenticated, c=context, s=sender, sc=sender_context,
                                selected=scope, cid=connection_id: deliveries.claim_ready(
                                    a, c, s, sc, selected, cid
                                ),
                            )
                            if claimed is None:
                                bind_delivery(authenticated, lambda a=authenticated, c=context,
                                              s=sender, sc=sender_context, selected=scope,
                                              cid=connection_id: deliveries.create_pending(
                                    a, c, s, sc, selected, cid
                                ))
                    delivery_worker_stop.wait(0.25)
            finally:
                if not delivery_worker_stop.is_set():
                    server.should_exit = True

        def record_original_action(
            connection: Connection, wait: WaitResult, outcome: str | None
        ) -> UUID:
            result_ref = uuid4()
            source_ref = f"{wait.source_ref}/receipt"
            success = outcome == "Succeeded"
            version = 1 if outcome is None else 2
            scope = RunScope(wait.environment_id, wait.organization_id, wait.run_id)
            service.results.save(
                connection,
                scope,
                result_ref=result_ref,
                resource_type="action",
                object_id=wait.object_id,
                version=version,
                schema_id="urn:senly:lld:tools:1.0.0#/$defs/ActionResult",
                schema_version="1.0.0",
                content={
                    "action_id": str(wait.object_id),
                    "version": str(version),
                    "status": "Unknown" if outcome is None else (
                        "Verified" if success else "NotExecuted"
                    ),
                    "source_state": outcome,
                    "source_version": wait.object_version if outcome is not None else None,
                    "receipt_refs": [] if outcome is None else [source_ref],
                    "reconciliation_job_id": str(wait.wait_id) if outcome is None else None,
                },
            )
            return result_ref

        @app.post("/__simulation/control")
        async def control(
            body: ControlInput, request: Request, x_simulation_control: Annotated[str, Header()]
        ) -> dict[str, str | int]:
            nonlocal provider_outcome, provider_iteration
            if not hmac.compare_digest(x_simulation_control, control_secret.get_secret_value()):
                raise HTTPException(403, "SIMULATED控制权限无效")
            if body.operation == "set_model_provider_outcome":
                if not settings.model_verification or body.provider_outcome is None:
                    raise HTTPException(422, "SIMULATED模型验证需要明确的供应方状态")
                with provider_lock:
                    provider_outcome = body.provider_outcome
                    provider_iteration = body.provider_iteration
                    if provider_outcome == "HoldResponse":
                        provider_response_release.clear()
                    else:
                        provider_response_release.set()
                return {"provider_outcome": provider_outcome}
            if body.operation in {"pause_model_verification", "resume_model_verification"}:
                if verification_runtime is None:
                    raise HTTPException(422, "当前实例未启用模型验证")
                if body.operation == "pause_model_verification":
                    verification_paused.set()
                else:
                    verification_paused.clear()
                dispatch_state = "Paused" if verification_paused.is_set() else "Ready"
                return {"verification_dispatch": dispatch_state}
            if body.operation == "prepare_project_model_debug":
                if verification_runtime is None or body.text is None or checkpoint is not None:
                    raise HTTPException(422, "当前实例缺少模型调试配置或预算编号")
                return prepare_project_model_debug(UUID(body.text))
            if body.operation == "prepare_project_agent_skills":
                if verification_runtime is None or body.text is None or checkpoint is not None:
                    raise HTTPException(422, "当前实例缺少模型调试配置或预算编号")
                return prepare_project_agent_skills(UUID(body.text))
            if body.operation in {"revoke", "restore"}:
                record = environment.identity
                updated = record.model_copy(
                    update={
                        "enabled": body.operation == "restore",
                        "policy_version": str(int(record.policy_version) + 1),
                    }
                )
                environment.store.put_identity(updated)
                environment.identity = updated
            elif body.operation in {"grant_step_output_read", "revoke_step_output_read"}:
                if body.text is None or checkpoint is not None:
                    raise HTTPException(422, "当前模拟实例缺少有效的步骤编号")
                step_id = UUID(body.text)
                scope = RunScope(environment_id, organization_id, UUID(int=0))
                with service.engine.begin() as connection:
                    set_scope(connection, scope)
                    connection.execute(text("""
                        SELECT step_id FROM runtime.step
                        WHERE environment_id=:environment_id AND organization_id=:organization_id
                          AND step_id=:step_id AND result_ref IS NOT NULL
                    """), {**scope.parameters(), "step_id": step_id}).scalar_one()
                if body.operation == "grant_step_output_read":
                    grant(step_id, "result.read")
                else:
                    record = environment.store.read_identity(
                        environment.identity.issuer, environment.identity.subject,
                    )
                    if record is None:
                        raise PermissionError("当前模拟员工不可读取")
                    updated = record.model_copy(update={
                        "grants": tuple(item for item in record.grants if (
                            item.resource_id, item.action,
                        ) != (step_id, "result.read")),
                        "policy_version": str(int(record.policy_version) + 1),
                    })
                    environment.store.put_identity(updated)
                    environment.identity = updated
                return {"step_id": str(step_id)}
            elif body.operation == "new_run":
                return create_run()
            elif body.operation in (
                "prepare_project_directory", "prepare_project_dependencies",
                "prepare_project_schemas",
            ):
                if checkpoint is not None:
                    raise HTTPException(409, "项目目录验证需要新的 SIMULATED 组合")
                if body.operation == "prepare_project_dependencies":
                    return prepare_project_dependencies()
                if body.operation == "prepare_project_schemas":
                    return prepare_project_schemas()
                return prepare_project_directory()
            elif body.operation == "new_fulfillment_run":
                manifest_id = uuid4()
                provider.admissions[manifest_id] = replace(
                    admission,
                    manifest_id=manifest_id,
                    nodes=(
                        NodeDefinition(
                            "submit-business-document",
                            queue=FULFILLMENT_SUBMISSION_QUEUE,
                            action=ActionPublication(
                                uuid5(organization_id, "SIMULATED:submit-business-document:1.0"),
                                uuid5(organization_id, "SIMULATED:fulfillment-document-source"),
                            ),
                        ),
                    ),
                    completion_rule_ref=FULFILLMENT_RECEIPT_RULE,
                )
                return create_run(create_request.model_copy(update={"manifest_id": manifest_id}))
            elif body.operation == "new_trigger_run":
                manifests = cast(SimulatedManifestProvider, service.manifests)
                original = manifests.admissions[create_request.manifest_id]
                webhook_manifest = uuid4()
                manifests.admissions[webhook_manifest] = replace(
                    original, manifest_id=webhook_manifest,
                    nodes=(NodeDefinition("trigger-webhook"),),
                )
                create_run(create_request.model_copy(update={"manifest_id": webhook_manifest}))
                service_id, budget_id, manifest_id = uuid4(), uuid4(), uuid4()
                subject = f"simulation-cron-{service_id}"
                trigger = TriggerPublication(
                    trigger_id=uuid4(), revision="1", node_key="trigger-schedule",
                    source_system_id=uuid4(), executor_id=service_id,
                    event_schema_ref="urn:senly:simulation:human-answer:1.0.0",
                )
                cron_admission = replace(
                    original, manifest_id=manifest_id, trigger=trigger,
                    nodes=(NodeDefinition(trigger.node_key),),
                )
                manifests.admissions[manifest_id] = cron_admission
                now = datetime.now(UTC)
                owner = worker_record.service_ownership
                if owner is None:
                    raise ValueError("定时运行需要有效的 SIMULATED 部门责任配置")
                identity_store.put_identity(worker_record.model_copy(update={
                    "subject": subject, "policy_version": "1",
                    "principal": PrincipalView(
                        principal_id=service_id, kind=Kind.SERVICE, status="Active",
                        display_name="SIMULATED 定时触发服务",
                    ),
                    "memberships": (membership.model_copy(update={"membership_id": uuid4()}),),
                    "service_ownership": owner.model_copy(update={"budget_scope_id": budget_id}),
                    "grants": (worker_grant.model_copy(update={
                        "resource_id": original.application_id, "action": "application.run",
                        "grant_id": uuid4(), "approval_ref": uuid4(),
                    }),),
                }))
                with model_engine.begin() as connection:
                    MeteringStore().create_budget(
                        connection, RunScope(environment_id, organization_id, uuid4()),
                        BudgetDefinition(
                            scope_id=budget_id, parent_scope_id=None, currency="CNY",
                            limit_amount=Decimal("10"), confirmed_amount=Decimal("0"),
                            reserved_amount=Decimal("0"), valid_from=now - timedelta(minutes=1),
                            valid_until=policy_expiry, approval_ref=uuid4(),
                        ), environment.identity.principal.principal_id, "SIMULATED 定时触发预算",
                    )
                start = now.replace(second=0, microsecond=0) - timedelta(minutes=1)
                following = start + timedelta(minutes=8)
                release = PublishedCron(
                    environment_id, organization_id, create_request.purpose, cron_admission,
                    CronConfiguration(
                        cron=f"{start.minute},{following.minute} * * * *", timezone="Asia/Shanghai",
                        starts_at=start, ends_at=following + timedelta(minutes=1),
                        start_window_seconds=240, run_timeout_seconds=300, maximum_concurrency=1,
                        overlap_policy=ScheduleOverlapPolicy.SKIP, budget_scope_id=budget_id,
                        budget_currency="CNY", minimum_budget=Decimal("1"),
                        input_template=CronInputTemplate(
                            text="SIMULATED 定时经营日报", resource_ids=[], variables={},
                        ), event_payload={"reason": "SIMULATED 定时任务已触发"},
                    ),
                )
                source = create_run(create_request.model_copy(update={"manifest_id": manifest_id}))
                with cron_lock:
                    cron_publications[trigger.trigger_id] = (release, subject)
                cron_scheduler.register(trigger.trigger_id)
                return source
            elif body.operation == "new_short_run":
                retention = service.stream.retention
                service.stream.retention = timedelta(seconds=5)
                try:
                    return {**create_run(), "cursor_retention_seconds": "5"}
                finally:
                    service.stream.retention = retention
            elif body.operation == "revoke_model_read":
                if body.text is None:
                    raise ValueError("撤销模型读取需要原模型标识")
                model_id = UUID(body.text)
                record = environment.identity
                matching = [
                    item for item in record.grants
                    if item.resource_id == model_id and item.action == "model.read"
                    and item.revoked_at is None
                ]
                if not matching:
                    raise ValueError("当前模型没有可撤销的读取授权")
                revoked_at = datetime.now(UTC)
                updated = record.model_copy(update={
                    "grants": tuple(
                        item.model_copy(update={"revoked_at": revoked_at})
                        if item in matching else item for item in record.grants
                    ),
                    "policy_version": str(int(record.policy_version) + 1),
                })
                identity_store.put_identity(updated)
                environment.identity = updated
                return {"model_id": str(model_id)}
            elif body.operation in {"switch_secondary", "switch_primary"}:
                target = secondary if body.operation == "switch_secondary" else environment.identity
                active_browser["current"] = identity.create_browser_session(
                    target.issuer,
                    target.subject,
                    datetime.now(UTC),
                    active_browser["current"].session_cookie.get_secret_value(),
                )
                save_browser()
                return {"principal_id": str(target.principal.principal_id)}
            elif body.operation == "disconnect_streams":
                count = 0
                for connection in tuple(server.server_state.connections):
                    if not isinstance(connection, H11Protocol):
                        continue
                    scope = cast(dict[str, Any] | None, getattr(connection, "scope", None))
                    cycle = cast(RequestResponseCycle | None, getattr(connection, "cycle", None))
                    if (
                        scope is not None
                        and cycle is not None
                        and not cycle.response_complete
                        and scope["path"].startswith("/api/v1/runs/")
                        and scope["path"].endswith("/events")
                    ):
                        connection.transport.abort()
                        count += 1
                return {"disconnected_streams": str(count)}
            elif body.operation in {"wire_duplicate", "wire_gap"}:
                with transport.lock:
                    transport.faults[current_run["run_id"]] = cast(
                        Literal["wire_duplicate", "wire_gap"], body.operation
                    )
                return {"armed": body.operation, "run_id": str(current_run["run_id"])}
            elif body.operation == "step_running":
                scope = RunScope(environment_id, organization_id, current_run["run_id"])
                lease = service.claim_step(scope, "runtime-compute", uuid4(), 300)
                if lease is None:
                    raise HTTPException(409, "当前Run没有可领取的步骤")
                return {"step_id": str(lease.step_id), "run_id": str(lease.run_id)}
            elif body.operation == "create_unknown_write":
                scope = RunScope(environment_id, organization_id, current_run["run_id"])
                object_id = uuid4()
                object_version = "SIMULATED-object-v1"
                source_ref = f"SIMULATED-original-write/{uuid4()}"
                parameter_hash = hashlib.sha256(object_id.bytes).hexdigest()
                lease = service.claim_step(scope, "runtime-compute", uuid4(), 300)
                if lease is None:
                    raise HTTPException(409, "当前Run没有可领取的步骤")
                wait_id = uuid4()
                wait = WaitResult.model_validate({
                    "schema_version": "1.0.0", **scope.parameters(),
                    "step_id": lease.step_id, "wait_id": wait_id, "version": "1",
                    "kind": "UNKNOWN_WRITE", "status": "Pending", "object_id": object_id,
                    "object_version": object_version,
                    "parameter_hash": parameter_hash,
                    "responsible_principal_id": environment.identity.principal.principal_id,
                    "responsible_role": None,
                    "expires_at": datetime.now(UTC) + timedelta(minutes=5),
                    "wake_condition_ref": "SIMULATED-original-write",
                    "question": None, "answer_schema": None,
                    "source_ref": source_ref,
                    "decision_ref": None, "resolution_ref": None, "evidence_refs": [],
                })
                write_source.register_unknown(wait)
                with service.engine.begin() as connection:
                    record_original_action(connection, wait, None)
                    stored = service.persist_waits_in_transaction(
                        connection, lease, (wait,), lease.run_version
                    )
                original_writes[wait_id] = wait
                grant(wait_id, "wait.reconcile")
                grant(object_id, "result.read")
                return {
                    "run_id": str(scope.run_id), "wait_id": str(wait_id),
                    "object_id": str(object_id), "source_ref": str(wait.source_ref),
                    "version": stored.version, "step_id": str(lease.step_id),
                }
            elif body.operation == "publish_original_write_receipt":
                if body.text not in {"Succeeded", "NotExecuted"}:
                    raise ValueError("SIMULATED原请求回执需要明确来源结果")
                wait, = (
                    item for item in original_writes.values()
                    if item.run_id == current_run["run_id"]
                )
                with service.engine.begin() as connection:
                    result_ref = record_original_action(connection, wait, body.text)
                if body.text == "Succeeded":
                    provider.completion_receipts.add(
                        (wait.run_id, admission.completion_rule_ref)
                    )
                reference = f"{wait.source_ref}/receipt"
                write_source.register_receipt(wait.wait_id, ExternalResolution(
                    uuid4(), str(wait.source_ref), reference, wait.object_version,
                    wait.parameter_hash, body.text, True, result_ref,
                ))
                return {"resolution_ref": reference, "result_ref": str(result_ref)}
            elif body.operation == "record_run_audit":
                run_id = current_run["run_id"]
                wait, = (item for item in original_writes.values() if item.run_id == run_id)
                authenticated = identity.authenticate_session_reference(
                    SecretStr(active_browser["current"].record.session_digest)
                )
                author = identity.authorize(authenticated, AccessRequest(
                    environment_id=environment_id, organization_id=organization_id,
                    resource_id=run_id, action="run.read", purpose=create_request.purpose,
                ))
                confirmed = service.read_original_write(author, run_id, wait.wait_id)
                if confirmed.status != "Succeeded" or confirmed.resolution_ref is None:
                    raise ValueError("原写入尚未确认成功")
                evidence = confirmed.resolution_ref
                with identity_store.engine.begin() as connection:
                    event = AuditStore(identity_schemas).append(
                        connection, author, AuditEventDraft(
                            event_id=uuid4(), resource_id=run_id, event_type="原请求回执确认",
                            run_id=run_id, step_id=wait.step_id, trace_id=None, span_id=None,
                            parent_span_id=None, occurred_at=datetime.now(UTC),
                            object_ref=str(wait.source_ref), object_version="2",
                            outcome=Outcome.Succeeded, evidence_refs=[EvidenceRef(root=evidence)],
                            retention_policy_id=audit_policy.retention_policy_id,
                            correction_of=None, correction_reason=None,
                            integrity_state=IntegrityState.Complete,
                        ),
                    )
                grant(run_id, "audit.read")
                return {"event_id": str(event.event_id), "evidence_ref": evidence}
            elif body.operation == "original_write_query_count":
                return {"count": write_source.query_count}
            elif body.operation == "fulfillment_source_state":
                if body.text == "pause":
                    document_source.release_submit.clear()
                elif body.text == "resume":
                    document_source.release_submit.set()
                elif body.text == "pause_query":
                    document_source.release_query.clear()
                elif body.text == "resume_query":
                    document_source.release_query.set()
                elif body.text is not None:
                    if body.text not in {"pending", "recover", "normal"}:
                        raise ValueError("SIMULATED单据来源状态无效")
                    document_source.fail_unknown = body.text != "normal"
                    document_source.resolve_unknown = body.text == "recover"
                return {
                    "submissions": document_source.submit_calls,
                    "lookups": document_source.query_calls,
                }
            elif body.operation in {
                "revoke_fulfillment_submission_read", "revoke_fulfillment_submission_query"
            }:
                action = (
                    "fulfillment.submission.read"
                    if body.operation == "revoke_fulfillment_submission_read"
                    else "fulfillment.submission.query"
                )
                record = environment.identity
                revoked_at = datetime.now(UTC)
                updated = record.model_copy(update={
                    "grants": tuple(
                        item.model_copy(update={"revoked_at": revoked_at})
                        if item.action == action
                        else item for item in record.grants
                    ),
                    "policy_version": str(int(record.policy_version) + 1),
                })
                environment.store.put_identity(updated)
                environment.identity = updated
                return {"policy_version": updated.policy_version}
            elif body.operation == "grant_fulfillment_submission_query":
                grant(organization_id, "fulfillment.submission.query")
                return {"policy_version": environment.identity.policy_version}
            elif body.operation == "grant_action_read":
                if body.text is None:
                    raise ValueError("SIMULATED动作读取授权需要原动作编号")
                grant(UUID(body.text), "action.read")
                return {"policy_version": environment.identity.policy_version}
            elif body.operation == "grant_rule_lifecycle":
                if body.text is None:
                    grant(organization_id, "business_rule.create")
                else:
                    rule_id = UUID(body.text)
                    for action in (
                        "business_rule.read", "business_rule.validate", "business_rule.publish",
                        "business_rule.update_draft",
                    ):
                        grant(rule_id, action)
                return {"policy_version": environment.identity.policy_version}
            elif body.operation in {"revoke_original_write", "revoke_action_read"}:
                if body.text is None:
                    raise ValueError("SIMULATED撤销授权需要原资源编号")
                target = UUID(body.text)
                action = (
                    "action.read" if body.operation == "revoke_action_read" else "wait.reconcile"
                )
                record = environment.identity
                revoked_at = datetime.now(UTC)
                updated = record.model_copy(update={
                    "grants": tuple(
                        item.model_copy(update={"revoked_at": revoked_at})
                        if item.resource_id == target and item.action == action
                        else item for item in record.grants
                    ),
                    "policy_version": str(int(record.policy_version) + 1),
                })
                environment.store.put_identity(updated)
                environment.identity = updated
                return {
                    "action_id" if action == "action.read" else "wait_id": str(target)
                }
            elif body.operation in {"grant_workflow_debug_wait", "prepare_workflow_debug_reviewer"}:
                if body.text is None:
                    raise ValueError("模拟调试授权需要原等待编号")
                wait_id = UUID(body.text)
                with service.engine.begin() as connection:
                    set_scope(connection, RunScope(environment_id, organization_id, UUID(int=0)))
                    document = connection.execute(text("""
                        SELECT document FROM runtime.wait WHERE environment_id=:environment_id
                          AND organization_id=:organization_id AND wait_id=:wait_id
                          AND document->>'wake_condition_ref'='workflow-debug-review'
                    """), {
                        "environment_id": environment_id, "organization_id": organization_id,
                        "wait_id": wait_id,
                    }).scalar_one()
                wait = WaitResult.model_validate(document)
                if body.operation == "grant_workflow_debug_wait":
                    if wait.responsible_principal_id != environment.identity.principal.principal_id:
                        raise PermissionError("当前模拟员工没有接收该等待")
                    grant(wait.run_id, "run.read")
                    grant(wait_id, "wait.decide")
                else:
                    if wait.responsible_principal_id != secondary.principal.principal_id:
                        raise PermissionError("当前等待没有分配给第二模拟员工")
                    record = identity_store.read_identity(secondary.issuer, secondary.subject)
                    if record is None:
                        raise PermissionError("第二模拟员工当前不可用")
                    now = datetime.now(UTC)
                    grants = tuple(ResourceGrant(
                        environment_id=environment_id, organization_id=organization_id,
                        resource_id=resource, action=action, purpose=create_request.purpose,
                        grant_id=uuid4(), approval_ref=uuid4(), valid_from=now,
                        valid_until=wait.expires_at, revoked_at=None,
                    ) for resource, action in ((wait.run_id, "run.read"), (wait_id, "wait.decide")))
                    identity_store.put_identity(record.model_copy(update={
                        "grants": (*record.grants, *grants),
                        "policy_version": str(int(record.policy_version) + 1),
                    }))
                    reviewer_session = identity.create_browser_session(
                        record.issuer, record.subject, now, None,
                    )
                    write_private(private / f"workflow-reviewer-{wait_id}.json", json.dumps({
                        "senly_session": reviewer_session.session_cookie.get_secret_value(),
                        "senly_csrf": reviewer_session.csrf_cookie.get_secret_value(),
                    }).encode())
                return {"run_id": str(wait.run_id), "wait_id": str(wait_id)}
            elif body.operation == "create_human_wait":
                scope = RunScope(environment_id, organization_id, current_run["run_id"])
                question_context = (
                    authorize(request, scope.run_id, "wait.create")
                    if agent_questions_published else None
                )
                lease = service.claim_step(scope, "runtime-compute", uuid4(), 300)
                if lease is None:
                    raise HTTPException(409, "当前Run没有可领取的步骤")
                expires_at = datetime.now(UTC) + timedelta(minutes=5)
                if question_context is not None:
                    def authorize_question(
                        connection: Connection, context: TrustedExecutionContext,
                        resource_id: UUID, action: str,
                    ) -> None:
                        require_current_authorization(
                            connection, identity_store, identity, context, resource_id, action,
                            restricted_locks=True,
                            authenticated_identity=trusted_request_identity(request),
                        )

                    binding = QuestionBinding(
                        object_id=scope.run_id, object_version=str(lease.run_version),
                        parameter_hash=parameter_digest({
                            "run_id": str(scope.run_id), "version": lease.run_version,
                        }),
                        question_type=QuestionType.CONFIRM_ACTION,
                        responsible_principal_id=question_context.initiator_id,
                        responsible_role=None, wake_condition_ref="SIMULATED-human-approval",
                        answer_schema=None,
                    )
                    result = AgentQuestions(service, agent_tools, authorize_question).ask(
                        question_context, lease, binding, {
                            "question_type": "CONFIRM_ACTION", "prompt_text": "确认继续模拟计算",
                            "object_ref": str(binding.object_id),
                            "parameter_hash": binding.parameter_hash,
                            "expires_at": expires_at.isoformat(),
                        },
                    )
                    wait_id = result.wait_id
                else:
                    wait_id, object_id = uuid4(), uuid4()
                    wait = WaitResult.model_validate({
                        "schema_version": "1.0.0", "environment_id": environment_id,
                        "organization_id": organization_id, "run_id": scope.run_id,
                        "step_id": lease.step_id, "wait_id": wait_id, "version": "1",
                        "kind": "HUMAN", "status": "Pending", "object_id": object_id,
                        "object_version": "1", "parameter_hash": "a" * 64,
                        "responsible_principal_id": environment.identity.principal.principal_id,
                        "responsible_role": None, "expires_at": expires_at,
                        "wake_condition_ref": "SIMULATED-human-approval",
                        "question": {
                            "question_type": "CONFIRM_ACTION", "prompt_text": "确认继续模拟计算",
                            "object_ref": object_id, "parameter_hash": "a" * 64,
                            "expires_at": expires_at,
                        },
                        "answer_schema": None, "source_ref": None, "decision_ref": None,
                        "resolution_ref": None, "evidence_refs": [],
                    })
                    service.persist_wait(lease, wait, lease.run_version)
                grant(wait_id, "wait.decide")
                with service.engine.begin() as connection:
                    set_scope(connection, scope)
                    event_id = connection.scalar(
                        text(
                            "SELECT event_id FROM runtime.outbox WHERE environment_id=:environment "
                            "AND organization_id=:organization AND aggregate_id=:run "
                            "AND event_type='step.waiting' ORDER BY aggregate_version DESC LIMIT 1"
                        ),
                        {
                            "environment": environment_id,
                            "organization": organization_id,
                            "run": scope.run_id,
                        },
                    )
                if event_id is None:
                    raise LookupError("当前等待缺少原步骤事件")
                return {
                    "wait_id": str(wait_id), "event_id": str(event_id),
                    "run_id": str(scope.run_id),
                }
            elif body.operation == "consume_wait":
                if body.text is None:
                    raise HTTPException(422, "通知消费需要原事件标识")
                context = authorize(request, organization_id, "notification.consume")
                message_ids = notification_service.consume_event(
                    context, "runtime", UUID(body.text), context.executor_id
                )
                if len(message_ids) != 1:
                    raise ValueError("SIMULATED等待需要唯一通知")
                return {"notification_id": str(message_ids[0])}
            elif body.operation == "schedule_notification":
                context = authorize(request, organization_id, "notification.consume")
                discovered = notification_manual_worker.discover(context)
                processed = notification_manual_worker.run_once(context, uuid4())
                return {"discovered": discovered, "processed": int(processed)}
            elif body.operation == "lease_notification":
                context = authorize(request, organization_id, "notification.consume")
                discovered = notification_manual_worker.discover(context)
                lease = notification_manual_worker.claim_next(context, uuid4(), body.count or 1)
                if discovered != 1 or lease is None:
                    raise ValueError("SIMULATED通知需要唯一待消费事件")
                simulation_notification_leases[lease.job_id] = lease
                return {"job_id": str(lease.job_id), "run_id": str(lease.run_id)}
            elif body.operation == "finish_notification_lease":
                if body.text is None:
                    raise HTTPException(422, "通知消费需要原作业标识")
                context = authorize(request, organization_id, "notification.consume")
                lease = simulation_notification_leases[UUID(body.text)]
                notification_manual_worker.finish_claimed(context, lease)
                return {"job_id": str(lease.job_id)}
            elif body.operation == "mark_notification_unknown":
                context = authorize(request, organization_id, "notification.consume")
                return {"marked": notification_manual_worker.mark_expired_unknown(context)}
            elif body.operation == "read_original_notification":
                if body.text is None:
                    raise HTTPException(422, "通知消费查询需要原作业标识")
                context = authorize(request, organization_id, "notification.consume")
                state, result = notification_manual_worker.read_original(context, UUID(body.text))
                return {"state": state, "result_available": int(result is not None)}
            elif body.operation == "pause_delivery_sent":
                deliveries.pause_sent()
                return {"state": "paused"}
            elif body.operation == "resume_delivery_sent":
                deliveries.resume_sent()
                return {"state": "active"}
            elif body.operation == "set_delivery_lease_seconds":
                if body.count is None:
                    raise HTTPException(422, "通知发送租约需要期限")
                deliveries.set_lease_seconds(body.count)
                return {"seconds": body.count}
            elif body.operation == "worker_identity_state":
                with worker_identity_lock:
                    return {"issued_count": worker_token_generation}
            elif body.operation == "pause_delivery_reconciliation":
                deliveries.pause_reconciliation()
                return {"state": "paused"}
            elif body.operation == "resume_delivery_reconciliation":
                deliveries.resume_reconciliation()
                return {"state": "active"}
            elif body.operation == "delivery_connection_state":
                return {"connection_count": len(deliveries.connections())}
            elif body.operation in {
                "grant_notification_worker_run", "grant_notification_worker_case"
            }:
                if body.text is None:
                    raise HTTPException(422, "通知消费来源需要资源标识")
                resource_id = UUID(body.text)
                action = (
                    "run.read" if body.operation == "grant_notification_worker_run" else "case.read"
                )
                authorize(request, resource_id, action)
                with worker_identity_lock:
                    current = identity_store.read_identity(
                        worker_record.issuer, worker_record.subject
                    )
                    if current is None:
                        raise LookupError("当前通知消费服务身份不可读取")
                    if not any(
                        item.resource_id == resource_id and item.action == action
                        and item.revoked_at is None and item.valid_until > datetime.now(UTC)
                        for item in current.grants
                    ):
                        source_grant = ResourceGrant(
                            environment_id=environment_id, organization_id=organization_id,
                            resource_id=resource_id, action=action, purpose=create_request.purpose,
                            grant_id=uuid4(), approval_ref=uuid4(),
                            valid_from=datetime.now(UTC) - timedelta(minutes=1),
                            valid_until=policy_expiry, revoked_at=None,
                        )
                        identity_store.put_identity(current.model_copy(update={
                            "grants": (*current.grants, source_grant),
                            "policy_version": str(int(current.policy_version) + 1),
                        }))
                return {"resource_id": str(resource_id), "action": action}
            elif body.operation == "grant_secondary_notification_actions":
                record = identity_store.read_identity(secondary.issuer, secondary.subject)
                if record is None:
                    raise LookupError("当前模拟员工身份不可读取")
                now = datetime.now(UTC)
                grants = tuple(ResourceGrant(
                    environment_id=environment_id, organization_id=organization_id,
                    resource_id=organization_id, action=action, purpose=create_request.purpose,
                    grant_id=uuid4(), approval_ref=uuid4(), valid_from=now - timedelta(minutes=1),
                    valid_until=policy_expiry, revoked_at=None,
                ) for action in ("notification.acknowledge", "notification.read_receipts"))
                identity_store.put_identity(record.model_copy(update={
                    "grants": (*record.grants, *grants),
                    "policy_version": str(int(record.policy_version) + 1),
                }))
                return {"principal_id": str(record.principal.principal_id)}
            elif body.operation == "block_notification_receiver":
                if body.text is None:
                    raise HTTPException(422, "通知来源需要Run标识")
                run_id = UUID(body.text)
                authorize(request, run_id, "run.read")
                with worker_identity_lock:
                    source_grant = ResourceGrant(
                        environment_id=environment_id, organization_id=organization_id,
                        resource_id=run_id, action="run.read", purpose=create_request.purpose,
                        grant_id=uuid4(), approval_ref=uuid4(),
                        valid_from=datetime.now(UTC) - timedelta(minutes=1),
                        valid_until=policy_expiry, revoked_at=None,
                    )
                    current_worker = identity_store.read_identity(
                        worker_record.issuer, worker_record.subject
                    )
                    if current_worker is None:
                        raise LookupError("当前通知消费服务身份不可读取")
                    identity_store.put_identity(current_worker.model_copy(update={
                        "grants": (*current_worker.grants, source_grant),
                        "policy_version": str(int(current_worker.policy_version) + 1),
                    }))
                    current = environment.identity
                    updated = current.model_copy(update={
                        "enabled": False, "policy_version": str(int(current.policy_version) + 1),
                    })
                    identity_store.put_identity(updated)
                    environment.identity = updated
                return {"run_id": str(run_id)}
            elif body.operation in {
                "expire_notification_receiver_membership", "restore_notification_receiver"
            }:
                with worker_identity_lock:
                    current = environment.identity
                    until = (datetime.now(UTC) - timedelta(seconds=1)
                             if body.operation == "expire_notification_receiver_membership"
                             else policy_expiry)
                    updated = current.model_copy(update={
                        "enabled": True,
                        "memberships": tuple(item.model_copy(update={"valid_until": until})
                                             for item in current.memberships),
                        "policy_version": str(int(current.policy_version) + 1),
                    })
                    identity_store.put_identity(updated)
                    environment.identity = updated
                return {"principal_id": str(updated.principal.principal_id)}
            elif body.operation == "grant_notification":
                if body.text is None:
                    raise HTTPException(422, "通知授权需要资源标识")
                notification_id = UUID(body.text)
                context = authorize(request, organization_id, "notification.read")
                with personal_engine.begin() as connection:
                    notification_service.require_current(connection, context)
                    row = connection.execute(
                        select(notification_service.messages).where(
                            notification_service.messages.c.environment_id == environment_id,
                            notification_service.messages.c.organization_id == organization_id,
                            notification_service.messages.c.notification_id == notification_id,
                            notification_service.messages.c.receiver_id == context.executor_id,
                        )
                    ).mappings().one()
                    notification_source_revalidate(connection, context, row)
                grant(notification_id, "notification.acknowledge")
                grant(notification_id, "notification.read_receipts")
                return {"notification_id": str(notification_id)}
            elif body.operation == "revoke_notification_source":
                if body.text is None:
                    raise HTTPException(422, "来源撤权需要Run标识")
                run_id = UUID(body.text)
                record = environment.identity
                grants = tuple(
                    item.model_copy(update={"revoked_at": datetime.now(UTC)})
                    if item.resource_id == run_id and item.action == "run.read"
                    else item
                    for item in record.grants
                )
                if grants == record.grants:
                    raise LookupError("当前主体没有该Run读取授权")
                updated = record.model_copy(update={
                    "grants": grants, "policy_version": str(int(record.policy_version) + 1),
                })
                environment.store.put_identity(updated)
                environment.identity = updated
                return {"run_id": str(run_id)}
            elif body.operation == "restore_notification_source":
                if body.text is None:
                    raise HTTPException(422, "来源授权需要Run标识")
                run_id = UUID(body.text)
                if not any(
                    item.resource_id == run_id and item.action == "run.read"
                    and item.revoked_at is not None for item in environment.identity.grants
                ):
                    raise LookupError("当前主体没有该Run的撤销授权记录")
                grant(run_id, "run.read")
                return {"run_id": str(run_id)}
            elif body.operation == "grant_case_read":
                if body.text is None:
                    raise HTTPException(422, "事项授权需要资源标识")
                case_id = UUID(body.text)
                context = authorize(request, organization_id, "case.read")
                with case_engine.begin() as connection:
                    set_scope(connection, RunScope(environment_id, organization_id, uuid4()))
                    owner = connection.scalar(text(
                        "SELECT owner_id FROM cases.business_case "
                        "WHERE environment_id=:environment "
                        "AND organization_id=:organization AND case_id=:case"
                    ), {"environment": environment_id, "organization": organization_id,
                        "case": case_id})
                    if owner != context.executor_id:
                        raise PermissionError("事项不属于当前模拟主体")
                grant(case_id, "case.read")
                return {"case_id": str(case_id)}
            elif body.operation == "grant_notification_settings":
                if body.text is None:
                    raise HTTPException(422, "提醒设置授权需要资源标识")
                settings_id = UUID(body.text)
                context = authorize(request, organization_id, "notification.read")
                with personal_engine.begin() as connection:
                    notification_service.require_current(connection, context)
                    owner = connection.scalar(
                        select(notification_service.settings.c.owner_id).where(
                            notification_service.settings.c.environment_id == environment_id,
                            notification_service.settings.c.organization_id == organization_id,
                            notification_service.settings.c.settings_id == settings_id,
                        )
                    )
                    if owner != context.executor_id:
                        raise PermissionError("提醒设置不属于当前模拟主体")
                grant(settings_id, "notification.read")
                return {"settings_id": str(settings_id)}
            elif body.operation == "consume_handoff":
                if body.text is None:
                    raise HTTPException(422, "交接通知消费需要原交接标识")
                handoff_id = UUID(body.text)
                context = authorize(request, organization_id, "notification.consume")
                with case_engine.begin() as connection:
                    set_scope(connection, RunScope(environment_id, organization_id, uuid4()))
                    event_id = connection.scalar(text(
                        "SELECT event_id FROM cases.business_event "
                        "WHERE environment_id=:environment "
                        "AND organization_id=:organization AND handoff_id=:handoff "
                        "AND event_type='createHandoff'"
                    ), {"environment": environment_id, "organization": organization_id,
                        "handoff": handoff_id})
                if event_id is None:
                    raise LookupError("当前交接缺少原创建事件")
                message_ids = notification_service.consume_event(
                    context, "cases", event_id, context.executor_id
                )
                if len(message_ids) != 1:
                    raise ValueError("SIMULATED交接需要唯一通知")
                return {"notification_id": str(message_ids[0])}
            elif body.operation == "append_many":
                if not body.text or body.count is None:
                    raise HTTPException(422, "批量增量需要明确正文及次数")
                for _ in range(body.count):
                    append_message(body.text)
            elif body.operation == "append":
                if not body.text:
                    raise HTTPException(422, "SIMULATED增量正文不能为空")
                append_message(body.text)
            elif body.operation == "append_with_short_cursor":
                if not body.text:
                    raise HTTPException(422, "SIMULATED增量正文不能为空")
                retention = timedelta(seconds=12)
                append_message(body.text, cursor_retention=retention)
                return {"cursor_retention_seconds": int(retention.total_seconds())}
            return {name: str(value) for name, value in current_run.items()}

        def cleanup() -> None:
            export_worker_stop.set()
            model_worker_stop.set()
            notification_worker_stop.set()
            delivery_worker_stop.set()
            service_worker_stop.set()
            if export_worker is not None:
                export_worker.result()
            export_worker_executor.shutdown(wait=True)
            if model_worker_future is not None:
                model_worker_future.result()
            model_worker_executor.shutdown(wait=True)
            if notification_worker_future is not None:
                notification_worker_future.result()
            notification_worker_executor.shutdown(wait=True)
            if delivery_worker_future is not None:
                delivery_worker_future.result()
            delivery_worker_executor.shutdown(wait=True)
            for worker in service_workers:
                worker.result()
            service_worker_executor.shutdown(wait=True)
            case_engine.dispose()
            model_engine.dispose()
            service.engine.dispose()

        original_lifespan = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application: FastAPI) -> AsyncGenerator[Mapping[str, Any] | None]:
            try:
                async with original_lifespan(application) as state:
                    yield state
            finally:
                cleanup()

        def seed_preview_rbac_and_desktop() -> None:
            if not settings.preview_accounts:
                return
            if checkpoint is None:
                ensure_grants(organization_id, tuple(sorted(GOVERNANCE_ADMIN_ACTIONS)))
            if default_test_model_bundles:
                enabled_model_ids = seed_default_test_models(
                    default_test_model_bundles,
                    runtime_engine=service.engine,
                    gateway_engine=model_engine,
                    model_registry=model_registry,
                    results=service.stream.results,
                    verification_results=model_results,
                    environment_id=environment_id,
                    organization_id=organization_id,
                    owner_id=environment.identity.principal.principal_id,
                    approval_ref=uuid5(organization_id, "default-test-models-approval"),
                    data_policy_ref=model_references.data_policy_ref,
                    retention_policy_id=audit_policy.retention_policy_id,
                    valid_from=audit_policy.valid_from,
                    valid_until=audit_policy.valid_until,
                    purpose=create_request.purpose,
                )
                for mid in enabled_model_ids:
                    ensure_grants(mid, ("model.read", "model.call"))
                    for subj in (BUSINESS, DEVELOPMENT, ADMIN, SUPER):
                        grant_for_subject(subj, mid, ("model.read", "model.call"))
            admin_rbac.primary_record = environment.identity
            admin_rbac.ensure_builtin_roles_and_users(
                {
                    BUSINESS: (DISPLAY_NAMES[BUSINESS], "employee"),
                    DEVELOPMENT: (DISPLAY_NAMES[DEVELOPMENT], "developer"),
                    environment.identity.subject: ("测试系统管理员", "governance"),
                    SUPER: (DISPLAY_NAMES[SUPER], "super"),
                }
            )
            for user in admin_rbac.list_users():
                preview_subjects[user.subject] = user.subject
            desktop_helper = DesktopService(desktop_engine, AuditStore(identity_schemas), policies)
            now_dt = datetime.now(UTC)
            for acc_subj in (BUSINESS, SUPER, environment.identity.subject):
                acc_rec = identity_store.read_identity(environment.settings.issuer, acc_subj)
                if acc_rec is None:
                    continue
                ctx = TrustedExecutionContext(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=organization_id,
                    action="desktop_session.read",
                    purpose=create_request.purpose,
                    initiator_id=acc_rec.principal.principal_id,
                    executor_id=acc_rec.principal.principal_id,
                    department_id=None,
                    responsible_employee_id=acc_rec.principal.principal_id,
                    cost_center_id=None,
                    budget_scope_id=None,
                    delegation_id=None,
                    delegation_approval_ref=None,
                    grant_id=uuid4(),
                    approval_ref=uuid4(),
                    policy_version=acc_rec.policy_version,
                    initiator_policy_version=acc_rec.policy_version,
                    checked_at=now_dt,
                )
                existing_sessions = desktop_helper.list_sessions(
                    ctx, device_id=None, state=None, cursor=None, limit=1
                )
                if existing_sessions.total == 0:
                    write_ctx = ctx.model_copy(update={"action": "desktop_session.write"})
                    desktop_helper.create_session(
                        write_ctx,
                        DesktopSessionCreateInput(
                            device_id=uuid5(environment_id, f"preview-device:{acc_subj}"),
                            os_session_id=f"SIMULATED-OS-{acc_subj}",
                            target_account_ref=acc_rec.principal.principal_id,
                            scope_ref=organization_id,
                        ),
                        f"seed-desktop-session/{acc_subj}",
                    )

        app.router.lifespan_context = cast(Lifespan[FastAPI], lifespan)
        try:
            if checkpoint is None:
                if verification_runtime is not None:
                    seed_model_verification_policy()
                create_model()
                create_run()
                seeded = seed_domains()
                if verification_runtime is not None:
                    seed_model_verification(verification_runtime)
                if settings.preview_accounts:
                    preview_passwords.update(new_passwords())
                    preview_subjects.update(prepare_subjects(environment, resume=False))
                    include_preview_training_position()
                    seed_preview_rbac_and_desktop()
                    if settings.demo_data:
                        project = prepare_project_directory(project_count=1)
                        seeded["project_id"] = str(project["project_id"])
                        seeded["application_id"] = str(project["application_id"])
                        grant_subject_resources(DEVELOPMENT, [
                            (UUID(seeded["project_id"]), "project.read"),
                            (UUID(seeded["application_id"]), "application.read"),
                        ])
                        seed_tooling_reference(
                            tooling_engine,
                            environment_id,
                            organization_id,
                            actor_id=environment.identity.principal.principal_id,
                            audit=AuditStore(identity_schemas),
                            policies=policies,
                        )
                        seeded.update(seed_governance_starter())
                        preview_principal_map: dict[str, UUID] = {}
                        for acct_name in ACCOUNTS:
                            subj_name = preview_subjects.get(acct_name, acct_name)
                            rec = identity_store.read_identity(
                                environment.identity.issuer, subj_name
                            )
                            if rec is not None:
                                preview_principal_map[acct_name] = rec.principal.principal_id
                        executor_file = (
                            schema_root.parents[1]
                            / "services/platform/src/senly/harness/isolation_job.py"
                        )
                        demo_budget_id = (
                            worker_record.service_ownership.budget_scope_id
                            if worker_record.service_ownership is not None
                            else uuid5(organization_id, "demo-budget-fallback")
                        )
                        seed_rich_demo_data(
                            DemoSeedContext(
                                environment_id=environment_id,
                                organization_id=organization_id,
                                primary_actor_id=environment.identity.principal.principal_id,
                                primary_actor_name=environment.identity.principal.display_name,
                                primary_subject=environment.identity.subject,
                                purpose=create_request.purpose,
                                issuer=environment.settings.issuer,
                                retention_policy_id=audit_policy.retention_policy_id,
                                data_policy_ref=model_references.data_policy_ref,
                                budget_scope_id=demo_budget_id,
                                pricing_version=model_references.pricing_version,
                                engines={
                                    "acceptance": acceptance_engine,
                                    "adoption": adoption_engine,
                                    "assets": assets_engine,
                                    "cases": case_engine,
                                    "catalog": catalog_engine,
                                    "context": context_engine,
                                    "conversation": conversation_engine,
                                    "data": data_engine,
                                    "desktop": desktop_engine,
                                    "followup": followup_engine,
                                    "fulfillment": fulfillment_engine,
                                    "harness": harness_engine,
                                    "identity": identity_store.engine,
                                    "integration": service.engine,
                                    "knowledge": knowledge_engine,
                                    "membership": membership_engine,
                                    "model_gateway": model_engine,
                                    "ontology": ontology_engine,
                                    "operations": operations_engine,
                                    "opportunities": opportunities_engine,
                                    "personal": personal_engine,
                                    "pharmacy": pharmacy_engine,
                                    "plugins": plugins_engine,
                                    "readiness": readiness_engine,
                                    "recall": recall_engine,
                                    "replenishment": replenishment_engine,
                                    "runtime": service.engine,
                                    "semantics": semantics_engine,
                                    "suppliers": suppliers_engine,
                                    "support": support_engine,
                                    "tooling": tooling_engine,
                                    "training": training_engine,
                                },
                                preview_principals=preview_principal_map,
                                preview_names=dict(DISPLAY_NAMES),
                                grant_org_actions=lambda s, acts: grant_for_subject(
                                    s, organization_id, tuple(acts)
                                ),
                                grant_resources=lambda s, perms: grant_subject_resources(
                                    s, list(perms)
                                ),
                                plugin_signing_key=packages.key,
                                plugin_vault=credential_bindings.vault,
                                plugin_kms_key_ref=credential_bindings.key_ref,
                                mcp_endpoints=settings.tool_mcp_endpoint,
                                idp_endpoints=settings.plugin_idp_endpoint,
                                idp_secret_file=settings.plugin_idp_secret_file,
                                mcp_gateway=mcp_gateway,
                                gov_authorize=lambda rid, act: identity.authorize(
                                    identity.authenticate_session_reference(
                                        SecretStr(active_browser["current"].record.session_digest)
                                    ),
                                    AccessRequest(
                                        environment_id=environment_id,
                                        organization_id=organization_id,
                                        resource_id=rid,
                                        action=act,
                                        purpose=create_request.purpose,
                                    ),
                                ),
                                harness_executor_digest=hashlib.sha256(
                                    executor_file.read_bytes()
                                ).hexdigest(),
                                output_dir=settings.output,
                            )
                        )
                    write_private(
                        private / "test-accounts.json",
                        json.dumps(preview_passwords, indent=2).encode(),
                    )
                (settings.output / "domain-fixture.json").write_text(
                    json.dumps(
                        {
                            "environment_mode": "SIMULATED",
                            "dataset_version": (
                                "SIMULATED-demo-v1" if settings.demo_data
                                else "SIMULATED-wire-20261117-v1"
                            ),
                            **seeded,
                        },
                        indent=2,
                    )
                    + "\n"
                )
                save_browser()
                save_checkpoint()
            else:
                if settings.preview_accounts:
                    accounts = TypeAdapter(
                        dict[str, str], config=ConfigDict(hide_input_in_errors=True)
                    ).validate_json(read_private(private / "test-accounts.json"), strict=True)
                    if not set(ACCOUNTS).issubset(accounts) or any(
                        len(value) < 32 for value in accounts.values()
                    ):
                        raise ValueError("原测试账户资料无效")
                    preview_passwords.update(accounts)
                    preview_subjects.update(prepare_subjects(environment, resume=True))
                    include_preview_training_position()
                    seed_preview_rbac_and_desktop()
                scope = RunScope(environment_id, organization_id, current_run["run_id"])
                with service.engine.begin() as connection:
                    snapshot = service.stream.snapshot(connection, scope)
                    original_run = connection.execute(
                        text("SELECT application_id,purpose FROM runtime.run "
                             "WHERE environment_id=:environment AND organization_id=:organization "
                             "AND run_id=:run"),
                        {"environment": environment_id, "organization": organization_id,
                         "run": current_run["run_id"]},
                    ).one()
                    if (
                        snapshot.run.manifest_id != create_request.manifest_id
                        or snapshot.run.initiator_id != environment.identity.principal.principal_id
                        or original_run.application_id != create_request.application_id
                        or original_run.purpose != create_request.purpose
                    ):
                        raise ValueError("恢复材料与原Run发布范围不一致")
                if isinstance(checkpoint.cursor_keys, tuple) or (
                    checkpoint.cursor_keys.keys() != cursor_keys.keys()
                ):
                    save_checkpoint()
            if settings.demo_data:
                if settings.resume:
                    reviewer = identity_store.read_identity(
                        environment.identity.issuer, preview_subjects[SUPER]
                    )
                    if reviewer is None:
                        raise ValueError("缺少演示预算复核身份")
                    steps = upgrade_records(
                        {
                            "desktop": desktop_engine, "adoption": adoption_engine,
                            "training": training_engine, "support": support_engine,
                            "membership": membership_engine, "data": data_engine,
                            "context": context_engine, "model_gateway": model_engine,
                            "runtime": service.engine, "tooling": tooling_engine,
                        },
                        environment_id, organization_id, reviewer.principal.principal_id,
                    )
                    grant_subject_resources(DEVELOPMENT, [(step, "result.read") for step in steps],
                                            preserve_revocation=True)
                    def grant_profile_revision(revision_id: UUID, action: str) -> None:
                        grant_for_subject(
                            ADMIN, revision_id, (action,), preserve_revocation=True
                        )

                    for profile, revision in legacy_skill_profiles(
                        assets_engine, environment_id, organization_id
                    ):
                        publish_simulated_revision(
                            revision, f"demo-context-{profile}", [],
                            grant_fn=grant_profile_revision,
                        )
                        grant_for_subject(
                            DEVELOPMENT, profile, ("context_profile.read",),
                            preserve_revocation=True,
                        )
                simulated_inventory.load_demo_inventory(
                    operations_engine, environment_id, organization_id
                )
                for account in (BUSINESS, ADMIN, SUPER):
                    subject = preview_subjects[account]
                    owner = identity_store.read_identity(environment.identity.issuer, subject)
                    if owner is None:
                        raise ValueError("缺少演示终端会话所属账号")
                    session_ids = owned_desktop_sessions(
                        desktop_engine, environment_id, organization_id, subject,
                        owner.principal.principal_id,
                    )
                    grant_subject_resources(
                        account, [(session, "desktop_session.read") for session in session_ids],
                        preserve_revocation=True,
                    )
            if verification_runtime is not None:
                register_model_verification_canceller()
            for tooling_action in (
                "api.read", "api.write", "tool.read", "tool.write", "tool.invoke", "tool.verify",
                "mcp.read", "mcp.write", "mcp.invoke",
                "inventory.sync", "inventory.read", "inventory.recommendation.read",
                "inventory.recommendation.write", "inventory.approval.read",
                "inventory.approval.create", "inventory.approval.decide",
                "inventory.approval.cancel", "fulfillment.submission.read",
                "fulfillment.submission.submit", "fulfillment.submission.query",
                "fulfillment.record.read", "fulfillment.record.create",
                "fulfillment.record.ingest", "fulfillment.record.receive",
                "fulfillment.difference.create", "fulfillment.partial.read",
                "fulfillment.partial.record", "fulfillment.acceptance.read",
                "fulfillment.acceptance.confirm", "fulfillment.duplicate.read",
                "fulfillment.duplicate.check", "business_object.read",
                "business_object.create", "business_object.validate",
                "business_object.publish", "business_rule.read", "business_rule.create",
                "business_rule.validate", "business_rule.publish", "identity_mapping.read",
                "case.create", "case.read", "case.assign", "case.accept", "case.return",
                "case.decide", "case.complete", "work_item.create", "work_item.read",
                "work_item.accept", "work_item.return", "work_item.complete",
                "handoff.create", "handoff.read", "handoff.accept", "handoff.return",
                "content.create", "content.complete",
                "pharmacy_task.read", "pharmacy_task.create",
                "pharmacy_material.read", "pharmacy_material.create",
                "pharmacy_review.read", "pharmacy_review.create",
                "metric.read", "metric.create", "metric.update_draft",
                "metric.publish", "metric.disable",
                "object_mapping.read", "object_mapping.create",
                "analysis.issue.read", "analysis.issue.create",
                "service_request.read", "service_request.write", "service_request.manage",
                "opportunity.read", "opportunity.manage",
                "use_case.read", "use_case.create", "use_case.update",
                "use_case.review", "use_case.approve", "use_case.exit",
                "readiness.read", "readiness.create", "readiness.update",
                "readiness.review", "readiness.approve", "readiness.exit",
                "source_connection.read", "source_connection.update",
                "source_connection.validate", "source_connection.update_quality_rule",
                "data_sync.read", "data_sync.write",
                "data_lineage.read", "data_lineage.export",
                "data_table.read", "data_table.write",
                "data_recovery.read", "data_recovery.write",
                "data_product.read", "data_product.create",
                "data_product.update_draft", "data_product.sync",
                "business_object.update_draft", "business_object.disable",
                "business_rule.update_draft",
                "acceptance.read", "acceptance.create", "acceptance.review",
                "acceptance.record", "acceptance.handover",
                "adoption.read", "adoption.manage", "adoption.record",
                "adoption.verify", "adoption.confirm", "adoption.read_tasks",
                "value_record.read", "value_record.record",
                "value_record.verify", "value_record.finance_confirm",
                "support_item.read", "support_item.record",
                "support_item.verify", "support_item.confirm",
                "expansion_review.read", "expansion_review.manage",
            ):
                ensure_grant(organization_id, tooling_action)
            if pharmacy_content_runtime.get("needs_checkpoint") or enable_preview_evaluation:
                save_checkpoint()
            ensure_grant(organization_id, "usage.read")
            if settings.preview_accounts:
                ensure_grants(
                    organization_id, developer_governance_actions + reviewer_governance_actions,
                )
                grant_for_subject(DEVELOPMENT, organization_id, developer_governance_actions)
                grant_for_subject(BUSINESS, organization_id, ("plugin.market.read",))
                grant_for_subject(
                    DEVELOPMENT, organization_id, ("ontology.interface.manage", "object.read"),
                )
                now_preview = datetime.now(UTC)
                for subj_key in (BUSINESS, DEVELOPMENT):
                    rec = identity_store.read_identity(
                        environment.identity.issuer, preview_subjects.get(subj_key, subj_key)
                    )
                    if rec is not None:
                        if any(
                            item.valid_until is not None and item.valid_until <= now_preview
                            for item in rec.memberships
                        ) or any(
                            item.revoked_at is None and item.valid_until <= now_preview
                            for item in rec.grants
                        ):
                            rec = rec.model_copy(
                                update={
                                    "memberships": tuple(
                                        item.model_copy(update={"valid_until": policy_expiry})
                                        if (
                                            item.valid_until is not None
                                            and item.valid_until <= now_preview
                                        )
                                        else item
                                        for item in rec.memberships
                                    ),
                                    "grants": tuple(
                                        item.model_copy(update={"valid_until": policy_expiry})
                                        if (
                                            item.revoked_at is None
                                            and item.valid_until <= now_preview
                                        )
                                        else item
                                        for item in rec.grants
                                    ),
                                    "policy_version": str(int(rec.policy_version) + 1),
                                }
                            )
                            identity_store.put_identity(rec)
                        principal_display_names[rec.principal.principal_id] = (
                            rec.principal.display_name
                        )
                grant_for_subject(
                    BUSINESS,
                    organization_id,
                    tuple(sorted(ROLE_ACTIONS[BUSINESS])),
                )
                grant_for_subject(
                    DEVELOPMENT, organization_id, tuple(sorted(ROLE_ACTIONS[DEVELOPMENT])),
                    preserve_revocation=True,
                )
                content_app_id = pharmacy_content_runtime.get("application_id")
                if isinstance(content_app_id, UUID):
                    grant_for_subject(BUSINESS, content_app_id, ("application.run",))
                biz_rec = identity_store.read_identity(
                    environment.identity.issuer, preview_subjects.get(BUSINESS, BUSINESS)
                )
                content_setup_engine = pharmacy_content_runtime.get("setup_engine")
                if biz_rec is not None and content_setup_engine is not None:
                    acl_params = {
                        "environment_id": str(environment_id),
                        "organization_id": str(organization_id),
                        "source_id": str(pharmacy_content_runtime["source_id"]),
                        "source_version": str(pharmacy_content_runtime["source_version"]),
                        "acl_version": int(pharmacy_content_runtime["acl_version"]),
                        "principal_id": str(biz_rec.principal.principal_id),
                        "purpose": create_request.purpose,
                        "seconds": policy_validity.total_seconds(),
                    }
                    with content_setup_engine.begin() as acl_conn:
                        acl_conn.execute(
                            text(
                                "SELECT set_config('senly.environment_id', :environment_id, true), "
                                "set_config('senly.organization_id', :organization_id, true)"
                            ),
                            acl_params,
                        )
                        acl_conn.execute(
                            text(
                                "INSERT INTO content.source_acl "
                                "(environment_id,organization_id,source_id,source_version,"
                                "acl_version,principal_id,purpose,valid_from,valid_until) VALUES "
                                "(:environment_id,:organization_id,:source_id,:source_version,"
                                ":acl_version,:principal_id,:purpose,now()-interval '1 second',"
                                "now()+make_interval(secs=>:seconds)) ON CONFLICT DO NOTHING"
                            ),
                            acl_params,
                        )
            gov_ctx_base = TrustedExecutionContext(
                environment_id=environment_id,
                organization_id=organization_id,
                resource_id=organization_id,
                action="business_object.read",
                purpose=create_request.purpose,
                initiator_id=environment.identity.principal.principal_id,
                executor_id=environment.identity.principal.principal_id,
                department_id=None,
                responsible_employee_id=environment.identity.principal.principal_id,
                cost_center_id=None,
                budget_scope_id=None,
                delegation_id=None,
                delegation_approval_ref=None,
                grant_id=uuid5(organization_id, "seed-ontology-grant"),
                approval_ref=uuid5(organization_id, "seed-ontology-approval"),
                policy_version=environment.identity.policy_version,
                initiator_policy_version=environment.identity.policy_version,
                checked_at=datetime.now(UTC),
            )
            existing_objects = ontology_service.list_objects(
                gov_ctx_base.model_copy(update={"action": "business_object.read"}),
                status=None,
                query="inventory_exception",
                cursor=None,
                limit=10,
            ).items
            if not any(item.identifier == "inventory_exception" for item in existing_objects):
                obj_draft = ontology_service.create_object(
                    gov_ctx_base.model_copy(update={"action": "business_object.create"}),
                    ObjectCreateInput(
                        name="药品库存异常",
                        kind=ObjectKind.OBJECT_TYPE,
                        identifier="inventory_exception",
                        fields_text=(
                            "case_number, sku, product_name, store_id, "
                            "current_stock, safety_stock, daily_sales, unit, batch"
                        ),
                        relation_endpoint="store -> warehouse",
                        cardinality="N:1",
                        valid_from=datetime.now(UTC) - timedelta(days=1),
                        valid_until=None,
                        source_mapping="WMS / ERP",
                        permission="inventory.read",
                    ),
                    "seed-ontology-inventory-object",
                )
                ontology_service.validate_object(
                    gov_ctx_base.model_copy(
                        update={
                            "resource_id": UUID(obj_draft.object_id),
                            "action": "business_object.validate",
                        }
                    ),
                    obj_draft.object_id,
                    ValidateInput(reason="核验药品库存异常业务对象字段与来源映射"),
                    "seed-ontology-inventory-object-validate",
                )
                ontology_service.publish_object(
                    gov_ctx_base.model_copy(
                        update={
                            "resource_id": UUID(obj_draft.object_id),
                            "action": "business_object.publish",
                        }
                    ),
                    obj_draft.object_id,
                    PublishInput(
                        reason="发布医药供应链库存异常核心对象",
                        compatibility="backward-compatible",
                        impact_snapshot="operations / fulfillment",
                        review="M3 链路1初始化发布",
                    ),
                    "seed-ontology-inventory-object-publish",
                )
            existing_rules = ontology_service.list_rules(
                gov_ctx_base.model_copy(update={"action": "business_rule.read"}),
                status=None,
                query="RULE-INV-1.0",
                cursor=None,
                limit=10,
            ).items
            if not any(item.name == "RULE-INV-1.0" for item in existing_rules):
                rule_draft = ontology_service.create_rule(
                    gov_ctx_base.model_copy(update={"action": "business_rule.create"}),
                    RuleCreateInput(
                        name="RULE-INV-1.0",
                        kind=RuleKind.COMPUTATION_RULE,
                        inputs_text="current_stock, safety_stock, daily_sales, batch",
                        outputs_text="recommended_quantity, transfer_source, basis",
                        unit="盒/支/包",
                        subject="药品库存异常",
                        approval="R03 供应链审批岗位人工确认",
                        tool="CP01 真实大模型建议通道 + SIMULATED-ERP/WMS 建单",
                        unique_key="case_number + approval_parameter_digest",
                        completion_state="Completed",
                        description=(
                            "当门店可用库存低于安全库存且单位、批次齐全时，"
                            "计算基础补货缺口（safety_stock - current_stock），"
                            "结合近7天日均销量评估门店安全库存天数"
                            "并生成从广州中心仓调拨补货建议，"
                            "须经责任人在 R03 确认审批后方可建单出站。"
                        ),
                    ),
                    "seed-ontology-inventory-rule",
                )
                validated_rule = ontology_service.validate_rule(
                    gov_ctx_base.model_copy(
                        update={
                            "resource_id": UUID(rule_draft.rule_id),
                            "action": "business_rule.validate",
                        }
                    ),
                    rule_draft.rule_id,
                    ValidateInput(reason="核验库存调拨补货规则输入输出与唯一键约束"),
                    "seed-ontology-inventory-rule-validate",
                    expected_version=rule_draft.version,
                )
                ontology_service.publish_rule(
                    gov_ctx_base.model_copy(
                        update={
                            "resource_id": UUID(rule_draft.rule_id),
                            "action": "business_rule.publish",
                        }
                    ),
                    rule_draft.rule_id,
                    PublishInput(
                        reason="发布 RULE-INV-1.0 库存调拨规则",
                        compatibility="backward-compatible",
                        impact_snapshot="operations.inventory_recommendation",
                        review="M3 链路1初始化发布",
                    ),
                    "seed-ontology-inventory-rule-publish",
                    expected_version=validated_rule.version,
                )
            if (
                real_conversation_adapter is not None
                and real_conversation_adapter.model_id is not None
            ):
                if settings.preview_accounts:
                    real_conversation_adapter.restore_conversation_read_access()
                    for subject in (environment.identity.subject, SUPER):
                        grant_for_subject(
                            subject, current_model["model_id"], ("usage.read",),
                            preserve_revocation=True,
                        )
                ensure_grant(real_conversation_adapter.model_id, "model.read")
                ensure_grant(real_conversation_adapter.model_id, "model.call")
                ensure_grant(real_conversation_adapter.model_id, "model.access.request")
                ensure_grant(real_conversation_adapter.model_id, "model.access.approve")
                ensure_grant(real_conversation_adapter.model_id, "model.access.read")
                grant_for_subject(
                    "senly.developer",
                    real_conversation_adapter.model_id,
                    ("model.read", "model.call", "model.access.request", "model.access.read"),
                )
                real_conversation_adapter.ensure_workflow_profile(
                    assets,
                    lambda body, key, deps: publish_simulated_asset(
                        body, key, deps, grant_fn=ensure_grant
                    ),
                )
            if (
                settings.preview_accounts
                and pharmacy_service.list_tasks(
                    gov_ctx_base.model_copy(update={"action": "pharmacy_task.read"}),
                    status=None,
                    query=None,
                    cursor=None,
                    limit=1,
                ).total
                == 0
            ):
                base_material = pharmacy_service.create_material(
                    gov_ctx_base.model_copy(update={"action": "pharmacy_material.create"}),
                    MaterialCreateInput(
                        material_name="阿莫西林克拉维酸钾分散片说明书（2026版）",
                        material_version="2026-V1",
                        kind="商品说明书审核资料",
                        scope="全国门店药事规范",
                        source="药监官方说明书库",
                        document_ref="DOC-1107-0132",
                        pharmacist_id=str(environment.identity.principal.principal_id),
                        pharmacist_name=environment.identity.principal.display_name,
                        version_status="当前有效",
                        conflict="未发现版本冲突",
                    ),
                    "seed-pharmacy-baseline-material",
                )
                pharmacy_service.create_task(
                    gov_ctx_base.model_copy(update={"action": "pharmacy_task.create"}),
                    TaskCreateInput(
                        task_number="PHM-2026-0001",
                        subject="阿莫西林克拉维酸钾分散片说明书（2026版）合规核验",
                        purpose=create_request.purpose,
                        material_id=base_material.material_id,
                        pharmacist_id=str(environment.identity.principal.principal_id),
                        pharmacist_name=environment.identity.principal.display_name,
                    ),
                    "seed-pharmacy-baseline-task",
                )
            existing_pharmacy_tasks = pharmacy_service.list_tasks(
                gov_ctx_base.model_copy(update={"action": "pharmacy_task.read"}),
                status=None,
                query=None,
                cursor=None,
                limit=100,
            ).items
            biz_principal_for_pharm: UUID | None = None
            if settings.preview_accounts:
                biz_pharm_rec = identity_store.read_identity(
                    environment.identity.issuer, preview_subjects.get(BUSINESS, BUSINESS)
                )
                if biz_pharm_rec is not None:
                    biz_principal_for_pharm = biz_pharm_rec.principal.principal_id
            for existing_task in existing_pharmacy_tasks:
                for p_target in (
                    environment.identity.principal.principal_id,
                    biz_principal_for_pharm,
                ):
                    if p_target is None:
                        continue
                    grant_for_principal(
                        p_target, UUID(existing_task.task_id), ("pharmacy_task.read",)
                    )
                    if existing_task.material_id:
                        grant_for_principal(
                            p_target,
                            UUID(existing_task.material_id),
                            ("pharmacy_material.read", "pharmacy_review.read"),
                        )
            seed_subjects = tuple(dict.fromkeys(preview_subjects.values()))
            mapping_targets = [
                p
                for p in (environment.identity.principal.principal_id, biz_principal_for_pharm)
                if p is not None
            ]
            mapping_schema = directory.resources["identity-mappings"].view_schema
            idp_uuid = uuid5(organization_id, "sim-idp")
            hr_uuid = uuid5(organization_id, "sim-hr")
            if settings.preview_accounts:
                with identity_store.transaction() as conn:
                    seed_preview_organization(
                        conn, directory.resource, directory.revision, environment_id,
                        organization_id, environment.identity.principal.principal_id,
                    )
            for subj in seed_subjects:
                rec = identity_store.read_identity(environment.identity.issuer, subj)
                if rec is None or not rec.memberships:
                    continue
                mapping_id = uuid5(
                    organization_id, f"sim-identity-mapping:{rec.principal.principal_id}"
                )
                now_ts = datetime.now(UTC)
                source_obj = IdentitySource(
                    source_system_id=hr_uuid,
                    external_id=rec.subject,
                    source_version="1",
                    source_record_ref=f"sim-hr/{rec.subject}",
                )
                mapping_view = IdentityMappingView(
                    environment_id=environment_id,
                    organization_id=organization_id,
                    resource_id=mapping_id,
                    version="1",
                    created_by=environment.identity.principal.principal_id,
                    created_at=now_ts,
                    updated_at=now_ts,
                    definition=IdentityMappingDefinition(
                        identity_provider_id=idp_uuid,
                        external_subject=rec.subject,
                        employee_id=f"EMP-{str(rec.principal.principal_id)[:8].upper()}",
                        display_name=rec.principal.display_name,
                        employment_state=EmploymentState.Active,
                        memberships=[
                            IdentityMembership(
                                membership_id=m.membership_id,
                                organization_id=m.organization_id,
                                position_id=m.position_id,
                                legal_entity_id=None,
                                store_id=None,
                                cost_center_id=None,
                                role_ids=list(m.role_ids),
                                valid_from=m.valid_from,
                                valid_until=m.valid_until,
                                source=source_obj,
                                decision_ref=uuid5(
                                    organization_id,
                                    f"sim-decision:{rec.principal.principal_id}",
                                ),
                            )
                            for m in rec.memberships
                        ],
                        allowed_client_ids=[
                            AllowedClientId(root=cid)
                            for cid in (rec.allowed_client_ids or ("senly-web",))
                        ],
                        source=source_obj,
                    ),
                    principal_id=rec.principal.principal_id,
                    status=IdentityLifecycle.Active,
                    authentication_version=rec.authentication_version,
                    policy_version=rec.policy_version,
                    tokens_valid_after=rec.tokens_valid_after,
                    verification_ref=uuid5(
                        organization_id, f"sim-verify:{rec.principal.principal_id}"
                    ),
                    superseded_by=None,
                )
                mapping_doc = mapping_view.model_dump(mode="json")
                identity_schemas.validate_reference(mapping_schema, mapping_doc)
                with identity_store.transaction() as conn:
                    conn.execute(
                        text(
                            "SELECT set_config('senly.environment_id', :env, true), "
                            "set_config('senly.organization_id', :org, true)"
                        ),
                        {"env": str(environment_id), "org": str(organization_id)},
                    )
                    existing_mapping = conn.scalar(
                        select(directory.resource.c.resource_id).where(
                            directory.resource.c.environment_id == environment_id,
                            directory.resource.c.organization_id == organization_id,
                            directory.resource.c.resource_kind == "identity-mappings",
                            directory.resource.c.resource_id == mapping_id,
                        )
                    )
                    if existing_mapping is None:
                        conn.execute(
                            insert(directory.resource).values(
                                environment_id=environment_id,
                                organization_id=organization_id,
                                resource_id=mapping_id,
                                resource_kind="identity-mappings",
                                version=1,
                                payload=mapping_doc,
                                created_by=environment.identity.principal.principal_id,
                                created_at=now_ts,
                                updated_at=now_ts,
                            )
                        )
                    existing_revision = conn.scalar(
                        select(directory.revision.c.resource_id).where(
                            directory.revision.c.environment_id == environment_id,
                            directory.revision.c.organization_id == organization_id,
                            directory.revision.c.resource_id == mapping_id,
                            directory.revision.c.version == 1,
                        )
                    )
                    if existing_revision is None:
                        conn.execute(
                            insert(directory.revision).values(
                                environment_id=environment_id,
                                organization_id=organization_id,
                                resource_id=mapping_id,
                                version=1,
                                payload=mapping_doc,
                                actor_id=environment.identity.principal.principal_id,
                                operation_id="identity_mapping.create",
                                request_hash=parameter_digest(
                                    {"resource_id": str(mapping_id), "subject": rec.subject}
                                ),
                                created_at=now_ts,
                            )
                        )
                for p_target in mapping_targets:
                    grant_for_principal(p_target, mapping_id, ("identity_mapping.read",))
            with case_engine.connect() as conn:
                conn.execute(
                    text(
                        "SELECT set_config('senly.environment_id', :env, true), "
                        "set_config('senly.organization_id', :org, true)"
                    ),
                    {"env": str(environment_id), "org": str(organization_id)},
                )
                existing_cases = conn.scalars(
                    text(
                        "SELECT case_id FROM cases.business_case "
                        "WHERE environment_id = :env AND organization_id = :org"
                    ),
                    {"env": environment_id, "org": organization_id},
                ).all()
                existing_handoffs = (
                    conn.execute(
                        text(
                            "SELECT handoff_id, case_id, sender_id, receiver_id "
                            "FROM cases.handoff "
                            "WHERE environment_id = :env AND organization_id = :org"
                        ),
                        {"env": environment_id, "org": organization_id},
                    )
                    .mappings()
                    .all()
                )
            for existing_case_id in existing_cases:
                grant_case_tree(cast(UUID, existing_case_id))
            for existing_hf in existing_handoffs:
                grant_handoff_participants(
                    cast(UUID, existing_hf["handoff_id"]),
                    cast(UUID, existing_hf["case_id"]),
                    cast(UUID, existing_hf["sender_id"]),
                    cast(UUID, existing_hf["receiver_id"]),
                )
            governance_worker_grants = []
            if settings.demo_data:
                governance_worker_grants.append("harness.eval.consume")
            if settings.tool_mcp_endpoint:
                governance_worker_grants.append("plugin.mcp.monitor")
            if governance_worker_grants:
                grant_for_subject(
                    worker_record.subject, organization_id, tuple(governance_worker_grants),
                    preserve_revocation=True,
                )
            export_worker = export_worker_executor.submit(run_export_worker)
            model_worker_future = model_worker_executor.submit(run_model_export_worker)
            notification_worker_future = notification_worker_executor.submit(
                run_notification_worker
            )
            delivery_worker_future = delivery_worker_executor.submit(run_delivery_worker)
            if settings.access_grant_verifier_subject is not None:
                verifier = AccessGrantVerificationWorker(access_grants)
                owner = uuid4()
                service_workers.append(service_worker_executor.submit(
                    run_access_grant_worker, settings.access_grant_verifier_subject,
                    "access_grant.verify", lambda access: verifier.run_once(access, owner),
                ))
            if settings.access_grant_consumer_subject is not None:
                service_workers.append(service_worker_executor.submit(
                    run_access_grant_worker, settings.access_grant_consumer_subject,
                    "access_grant.consume", access_grant_consumer.run_once,
                ))
            if settings.demo_data:
                online_evaluation = OnlineEvaluationWorker(harness_engine)
                service_workers.append(service_worker_executor.submit(
                    run_access_grant_worker, worker_record.subject, "harness.eval.consume",
                    lambda access: online_evaluation.run_once(access.context),
                ))
            if settings.tool_mcp_endpoint:
                next_discovery = datetime.min.replace(tzinfo=UTC)

                def monitor_mcp(access: SourceAccess) -> bool:
                    nonlocal next_discovery
                    if datetime.now(UTC) < next_discovery:
                        return False

                    async def discover_active_services() -> None:
                        context = access.context
                        for service_id in mcp_drifts.active_services(context):
                            await mcp_drifts.verify_remote(
                                context, service_id, lambda key=service_id:
                                mcp_gateway.discover_snapshot(context, key, {}),
                                block_call=False,
                            )

                    asyncio.run(discover_active_services())
                    next_discovery = datetime.now(UTC) + timedelta(seconds=30)
                    return True

                service_workers.append(service_worker_executor.submit(
                    run_access_grant_worker, worker_record.subject,
                    "plugin.mcp.monitor", monitor_mcp,
                ))
            if settings.rule_validation_worker_subject is not None:
                rule_worker = RuleValidationWorker(
                    RuleValidationScheduler.simulated(runtime_engine, assets, organization_id),
                    OntologyService(runtime_engine, AuditStore(identity_schemas), policies),
                    identity,
                )
                rule_worker_owner = uuid4()
                service_workers.append(service_worker_executor.submit(
                    run_access_grant_worker, settings.rule_validation_worker_subject, VERIFY_ACTION,
                    lambda access: rule_worker.run_once(
                        access.context, access.identity, rule_worker_owner
                    ),
                ))
            if settings.evaluation_worker_subject is not None:
                evaluation_worker = EvaluationWorker(EvaluationService(
                    service,
                    AssetService(service.engine, model_schemas, asset_transaction_authority),
                    timedelta(hours=1),
                ), identity)
                evaluation_owner = uuid4()
                service_workers.append(service_worker_executor.submit(
                    run_service_worker, settings.evaluation_worker_subject,
                    lambda authenticated, _token: evaluation_worker.dispatch_once(
                        authenticated, evaluation_owner,
                    ),
                ))
            if settings.ontology_dispatch_worker_subject is not None:
                def dispatch_ontology(
                    authenticated: AuthenticatedIdentity, token: SecretStr,
                ) -> bool:
                    def allowed(resource: UUID, action: str) -> TrustedExecutionContext:
                        return identity.authorize(authenticated, AccessRequest(
                            environment_id=environment_id, organization_id=organization_id,
                            resource_id=resource, action=action, purpose=create_request.purpose,
                        ))

                    worker = allowed(organization_id, "ontology.dispatch")
                    return asyncio.run(ontology_dispatch.dispatch_pending(
                        worker, lambda resource: allowed(resource, "tool.invoke"),
                        {"Authorization": f"Bearer {token.get_secret_value()}"},
                    ))

                service_workers.append(service_worker_executor.submit(
                    run_service_worker, settings.ontology_dispatch_worker_subject,
                    dispatch_ontology,
                ))
            if settings.demo_data:
                app.openapi()
            server.run()
        finally:
            cleanup()


def main() -> None:
    parser = argparse.ArgumentParser(description="运行ENV01的SIMULATED身份与Run组合服务")
    parser.add_argument("--mode", required=True, choices=("SIMULATED",))
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--web-origin", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--policy-validity-seconds", type=int, default=3600)
    parser.add_argument("--worker-token-lifetime-seconds", type=int, default=300)
    parser.add_argument("--access-grant-verifier-subject")
    parser.add_argument("--ontology-dispatch-worker-subject")
    parser.add_argument("--rule-validation-worker-subject")
    parser.add_argument("--evaluation-worker-subject")
    parser.add_argument("--access-grant-consumer-subject")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--preview-accounts", action="store_true")
    parser.add_argument("--model-verification", action="store_true")
    parser.add_argument("--demo-data", action="store_true")
    parser.add_argument("--tool-read-endpoint", action="append", default=[])
    parser.add_argument("--tool-mcp-endpoint", action="append", default=[])
    parser.add_argument("--plugin-idp-endpoint", action="append", default=[])
    parser.add_argument("--external-ca-file", type=Path)
    parser.add_argument("--plugin-idp-secret-file", type=Path)
    parser.add_argument("--upload-docx-executable", type=Path)
    parser.add_argument("--upload-font-manifest", type=Path)
    arguments = parser.parse_args()
    run(SimulationSettings.model_validate(vars(arguments)))


if __name__ == "__main__":
    main()
