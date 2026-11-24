from __future__ import annotations

from enum import Enum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, RootModel


class ApplicationSchemaDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_: Annotated[dict[str, Any] | bool, Field(alias="schema")]


class WorkflowElementId(RootModel[str]):
    root: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]


class WorkflowNodeKind(Enum):
    start = "start"
    trigger_schedule = "trigger-schedule"
    trigger_webhook = "trigger-webhook"
    trigger_plugin = "trigger-plugin"
    llm = "llm"
    knowledge_retrieval = "knowledge-retrieval"
    knowledge_retrieval_v2 = "knowledge-retrieval-v2"
    agent = "agent"
    agent_v2 = "agent-v2"
    question_classifier = "question-classifier"
    parameter_extractor = "parameter-extractor"
    if_else = "if-else"
    iteration = "iteration"
    loop = "loop"
    variable_aggregator = "variable-aggregator"
    variable_assigner = "variable-assigner"
    assigner = "assigner"
    list_operator = "list-operator"
    code = "code"
    template_transform = "template-transform"
    document_extractor = "document-extractor"
    http_request = "http-request"
    tool = "tool"
    human_input = "human-input"
    human_input_v2 = "human-input-v2"
    answer = "answer"
    end = "end"
    datasource = "datasource"
    knowledge_index = "knowledge-index"


class FailureRoute(Enum):
    STOP = "STOP"
    ERROR_EDGE = "ERROR_EDGE"


class Scope(Enum):
    INPUT = "INPUT"
    ENVIRONMENT = "ENVIRONMENT"
    SESSION = "SESSION"
    SYSTEM = "SYSTEM"


class Type(Enum):
    string = "string"
    number = "number"
    integer = "integer"
    boolean = "boolean"
    object = "object"
    array = "array"
    array_string_ = "array[string]"
    secret = "secret"
    llm = "llm"


class WorkflowVariable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[
        str, Field(max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$")
    ]
    scope: Scope
    type: Type
    required: bool
    purpose: Annotated[str, Field(max_length=1000, min_length=1, pattern=r"\S")]
    default_value: Any | None = None
    credential_ref: Annotated[str | None, Field(pattern="^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")] = (
        None
    )


class WorkflowMode(Enum):
    Workflow = "Workflow"
    Chatflow = "Chatflow"


class WorkflowPackageApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID | None = None
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    mode: WorkflowMode


class SuggestedQuestion(RootModel[str]):
    root: Annotated[str, Field(pattern=r"\S")]


class FileType(RootModel[str]):
    root: Annotated[str, Field(pattern=r"^[A-Z0-9]+(?:\.[A-Z0-9]+)*$")]


class Moderation(Enum):
    KEYWORDS = "KEYWORDS"
    CUSTOM_API = "CUSTOM_API"
    MODERATION = "MODERATION"


class ChatflowFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opening_message: Annotated[str, Field(pattern=r"\S")]
    suggested_questions: list[SuggestedQuestion]
    follow_up_questions: bool
    voice_input: bool
    voice_output: bool
    file_upload: bool
    file_types: Annotated[list[FileType], Field(min_length=1)]
    max_files: Annotated[int, Field(ge=1, le=9007199254740991)]
    show_citations: bool
    moderation: Moderation
    moderation_notice: Annotated[str, Field(pattern=r"\S")]
    annotated_replies: bool
    match_threshold: Annotated[float, Field(ge=0.0, le=1.0)]
    alternative_answers: bool


class EmptyPackageFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Plugin(Enum):
    企业微信 = "企业微信"
    飞书 = "飞书"
    GitHub = "GitHub"


class Version1(Enum):
    field_1_0 = "1.0"
    field_2_0 = "2.0"


class ParentNode(Enum):
    field_ = ""
    NoneType_None = None


class ErrorStrategy(Enum):
    终止运行 = "终止运行"
    返回默认值 = "返回默认值"
    进入异常分支 = "进入异常分支"
    NoneType_None = None


class LegacyNodeProperties(BaseModel):
    kind: WorkflowNodeKind
    config: dict[str, Any] | None = None
    parentNode: WorkflowElementId | ParentNode | None = None
    errorStrategy: ErrorStrategy | None = None
    timeout: Annotated[int | None, Field(ge=1)] = None
    retry: Annotated[int | None, Field(ge=0, le=10)] = None
    defaultValue: str | None = None


class Type1(Enum):
    rect = "rect"
    diamond = "diamond"


class Scope1(Enum):
    输入变量 = "输入变量"
    环境变量 = "环境变量"
    会话变量 = "会话变量"
    系统变量 = "系统变量"
    NoneType_None = None


class Type2(Enum):
    tool = "tool"
    model = "model"
    knowledge = "knowledge"
    skill = "skill"
    credential = "credential"


class Version2(Enum):
    field_1_0 = "1.0"
    field_2_0 = "2.0"
    int_1 = 1
    int_2 = 2


class Kind(Enum):
    tool = "tool"
    model = "model"
    knowledge = "knowledge"
    skill = "skill"


class CatalogStatus(Enum):
    Draft = "Draft"
    Validating = "Validating"
    ReviewPending = "ReviewPending"
    Published = "Published"
    Disabled = "Disabled"


class CatalogReviewState(Enum):
    Draft = "Draft"
    PendingReview = "PendingReview"
    Approved = "Approved"
    Rejected = "Rejected"


class ApplicationKind(Enum):
    Prompt = "Prompt"
    Workflow = "Workflow"
    Chatflow = "Chatflow"
    CodeAgent = "CodeAgent"
    ExternalAgent = "ExternalAgent"


class ProjectDevelopmentState(Enum):
    DEVELOPING = "DEVELOPING"
    INTEGRATION_BLOCKED = "INTEGRATION_BLOCKED"
    READY_TO_RELEASE = "READY_TO_RELEASE"
    BUSINESS_REVIEW = "BUSINESS_REVIEW"
    RESTORED = "RESTORED"
    ACCEPTANCE = "ACCEPTANCE"
    EVALUATION_BLOCKED = "EVALUATION_BLOCKED"
    RUNNING = "RUNNING"
    BUILD_FAILED = "BUILD_FAILED"
    CANARY = "CANARY"


class ProjectSort(Enum):
    UPDATED_DESC = "UPDATED_DESC"
    NAME_ASC = "NAME_ASC"
    DEBUG_RUNS_DESC = "DEBUG_RUNS_DESC"


class CatalogName(RootModel[str]):
    root: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]


class CatalogReason(RootModel[str]):
    root: Annotated[str, Field(max_length=2000, min_length=1, pattern=r"\S")]


class RequiredPermission(RootModel[str]):
    root: Annotated[str, Field(max_length=64, min_length=1)]


class Status(Enum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class Decision(Enum):
    APPROVE = "APPROVE"
    REJECT = "REJECT"


class EvidenceRef(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class TypeModel(Enum):
    string = "string"
    number = "number"
    integer = "integer"
    boolean = "boolean"
    object = "object"
    array = "array"
    array_string_ = "array[string]"
    secret = "secret"
    llm = "llm"


class WorkflowNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    kind: WorkflowNodeKind
    title: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    x: float
    y: float
    configuration: dict[str, Any] | None = None
    parent_id: WorkflowElementId | None = None
    failure_route: FailureRoute | None = None
    timeout_seconds: Annotated[int | None, Field(ge=1)] = None
    max_iterations: Annotated[int | None, Field(ge=1, le=100)] = None
    concurrency: Annotated[int | None, Field(ge=1, le=20)] = None


class WorkflowEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    source_id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    target_id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    condition: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]


class WorkflowGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: Annotated[list[WorkflowNode], Field(max_length=500)]
    edges: Annotated[list[WorkflowEdge], Field(max_length=2000)]
    notes: list[CatalogReason] | None = None
    variables: Annotated[list[WorkflowVariable] | None, Field(max_length=100)] = None


class ApplicationWorkflowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: Annotated[list[WorkflowNode], Field(max_length=500)]
    edges: Annotated[list[WorkflowEdge], Field(max_length=2000)]
    notes: list[CatalogReason] | None = None
    variables: Annotated[list[WorkflowVariable] | None, Field(max_length=100)] = None
    mode: WorkflowMode | None = None


class ApplicationWorkflowView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    application_revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    mode: WorkflowMode
    workflow_revision_ref: UUID | None
    asset_revision: Annotated[str | None, Field(pattern="^[1-9][0-9]*$")]
    checksum: Annotated[str | None, Field(pattern="^[a-f0-9]{64}$")]
    workflow: WorkflowGraph | None
    system_variables: Annotated[list[WorkflowVariable], Field(max_length=100)]


class ScheduleTriggerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    enabled: bool
    kind: Literal["SCHEDULE"]
    cron: Annotated[str, Field(max_length=128, min_length=1)]
    timezone: Annotated[
        str, Field(max_length=64, pattern="^[A-Za-z][A-Za-z0-9+_-]*(?:/[A-Za-z0-9+_-]+)*$")
    ]


class WebhookTriggerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    enabled: bool
    kind: Literal["WEBHOOK"]
    path: Annotated[str, Field(max_length=256, pattern="^/[-A-Za-z0-9_]+(?:/[-A-Za-z0-9_]+)*$")]
    credential_variable: Annotated[
        str, Field(max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$")
    ]


class PluginTriggerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    enabled: bool
    kind: Literal["PLUGIN"]
    plugin: Plugin
    event: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    credential_variable: Annotated[
        str, Field(max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$")
    ]


class WorkflowTriggerDrafts(
    RootModel[list[ScheduleTriggerDraft | WebhookTriggerDraft | PluginTriggerDraft]]
):
    root: Annotated[
        list[ScheduleTriggerDraft | WebhookTriggerDraft | PluginTriggerDraft], Field(max_length=100)
    ]


class LegacyGraphText(BaseModel):
    value: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]


class LegacyWorkflowNode(BaseModel):
    id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    type: Type1
    x: float
    y: float
    text: CatalogName | LegacyGraphText
    properties: LegacyNodeProperties


class LegacyWorkflowEdge(BaseModel):
    id: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    type: Literal["polyline"]
    sourceNodeId: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    targetNodeId: Annotated[str, Field(pattern="^[A-Za-z0-9_:-]{1,120}$")]
    text: CatalogName | LegacyGraphText | None = None


class LegacyWorkflowGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nodes: Annotated[list[LegacyWorkflowNode], Field(max_length=500, min_length=1)]
    edges: Annotated[list[LegacyWorkflowEdge], Field(max_length=2000)]
    notes: list[CatalogReason] | None = None


class LegacyWorkflowVariable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[
        str, Field(max_length=64, pattern=r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)*$")
    ]
    scope: Scope1 | None = None
    type: TypeModel | None = None
    required: bool | None = None
    description: Annotated[str | None, Field(max_length=1000)] = None
    value: Any | None = None
    credential_ref: CatalogName | None = None


class LegacyWorkflowDependency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    type: Type2
    version: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    status: CatalogName | None = None


class LegacyWorkflowApplication(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: CatalogName | None = None
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    mode: WorkflowMode


class LegacyWorkflowContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    graph: LegacyWorkflowGraph
    input_variables: Annotated[list[LegacyWorkflowVariable] | None, Field(max_length=100)] = None
    environment_variables: Annotated[list[LegacyWorkflowVariable] | None, Field(max_length=100)] = (
        None
    )
    conversation_variables: Annotated[
        list[LegacyWorkflowVariable] | None, Field(max_length=100)
    ] = None
    system_variables: Annotated[list[LegacyWorkflowVariable] | None, Field(max_length=100)] = None
    dependencies: Annotated[list[LegacyWorkflowDependency] | None, Field(max_length=500)] = None
    triggers: Annotated[list[Any] | None, Field(max_length=100)] = None
    observability: dict[str, Any] | None = None
    features: dict[str, Any] | None = None
    settings: dict[str, Any] | None = None


class LegacyWorkflowPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["senly-workflow"]
    version: Version2
    app: LegacyWorkflowApplication
    workflow: LegacyWorkflowContent


class CatalogDependency(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class ProjectDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_domain_ref: UUID | None = None
    business_domain_label: Annotated[str | None, Field(max_length=128, min_length=1)] = None
    development_team: Annotated[str | None, Field(max_length=128, min_length=1)] = None
    description: Annotated[str | None, Field(max_length=2000, min_length=1)] = None
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    scope_ref: UUID
    processing_region: Annotated[str, Field(max_length=128, min_length=1)]
    budget_scope_id: UUID
    service_objective_ref: UUID
    onboarding_ref: UUID | None


class ApplicationInferencePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    primary_model: ItemsModel
    standby_model: ItemsModel
    temperature: Annotated[float, Field(ge=0.0, le=2.0)]
    max_output_tokens: Annotated[int, Field(ge=256, le=131072)]
    timeout_seconds: Annotated[int, Field(ge=1, le=600)]
    max_cost_cny: Annotated[
        str, Field(pattern="^(?:0\\.(?:0[1-9]|[1-9][0-9])|[1-9][0-9]?\\.[0-9]{2}|100\\.00)$")
    ]


class ApplicationDependencyBindings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skill: ItemsModel
    knowledge: ItemsModel
    read_tool: ItemsModel
    tool_credential_ref: Annotated[
        str, Field(max_length=128, min_length=2, pattern="^[A-Za-z][A-Za-z0-9._:/-]+$")
    ]


class ApplicationDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: ApplicationKind
    purpose: Annotated[str, Field(max_length=128, min_length=1)]
    configuration_revision_id: UUID
    input_schema_ref: UUID
    output_schema_ref: UUID
    dependency_versions: Annotated[list[CatalogDependency], Field(min_length=1)]
    required_permissions: list[RequiredPermission]
    budget_scope_id: UUID
    processing_region: Annotated[str, Field(max_length=128, min_length=1)]
    service_objective_ref: UUID
    channel_config_refs: list[UUID]
    sdk_compatibility_ref: UUID
    inference_policy: ApplicationInferencePolicy | None = None
    dependency_bindings: ApplicationDependencyBindings | None = None
    workflow_revision_ref: UUID | None = None
    chatflow_features: ChatflowFeatures | None = None
    workflow_triggers: WorkflowTriggerDrafts | None = None


class ReleaseManifestView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    manifest_id: UUID
    application_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    dependency_versions: Annotated[list[CatalogDependency], Field(min_length=1)]
    dependency_digest: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    approved_evaluation_id: UUID
    review_ref: UUID
    content_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    published_at: AwareDatetime
    published_by: UUID


class ReleasePointerView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    application_id: UUID
    manifest_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    status: Status
    effective_at: AwareDatetime


class ProjectView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    project_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    owner_display_name: str | None = None
    creator_display_name: str | None = None
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ProjectDefinition
    status: CatalogStatus
    development_state: ProjectDevelopmentState | None = None
    development_blocked: bool | None = None
    debug_run_count: Annotated[str | None, Field(pattern="^(0|[1-9][0-9]*)$")] = None
    review_state: CatalogReviewState
    review_ref: UUID | None
    evaluation_ref: UUID | None
    release_refs: list[UUID]


class ApplicationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    application_id: UUID
    project_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    definition: ApplicationDefinition
    configuration_checksum: Annotated[str | None, Field(pattern="^[a-f0-9]{64}$")] = None
    evaluation_manifest_id: UUID | None = None
    status: CatalogStatus
    review_state: CatalogReviewState
    review_ref: UUID | None
    evaluation_ref: UUID | None
    release_pointer: ReleasePointerView | None


class AssetRevisionView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    asset_revision_id: UUID
    asset_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    created_at: AwareDatetime
    created_by: UUID
    updated_at: AwareDatetime
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    content_ref: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    status: CatalogStatus
    review_state: CatalogReviewState
    review_ref: UUID | None
    evaluation_ref: UUID | None
    manifest_ref: UUID | None


class ProjectTemplateBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    project_revision: Annotated[str, Field(pattern="^[1-9][0-9]{0,18}$")]
    application_id: UUID
    application_revision: Annotated[str, Field(pattern="^[1-9][0-9]{0,18}$")]


class ProjectCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    definition: ProjectDefinition
    template: ProjectTemplateBinding | None = None


class ProjectPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ProjectDefinition | None = None


class ApplicationCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_id: UUID
    name: Annotated[str, Field(max_length=200, min_length=1, pattern="\\S")]
    owner_id: UUID
    definition: ApplicationDefinition


class ApplicationPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str | None, Field(max_length=200, min_length=1, pattern="\\S")] = None
    owner_id: UUID | None = None
    definition: ApplicationDefinition | None = None


class AssetRevisionCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: UUID | None
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    content_ref: UUID


class CatalogReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evaluation_ref: UUID
    decision: Decision
    evidence_refs: Annotated[list[EvidenceRef], Field(min_length=1)]


class CatalogDisableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    effective_at: AwareDatetime
    open_work_snapshot_ref: UUID
    handoff_ref: UUID | None


class ProjectPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ProjectView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ApplicationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ApplicationView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class AssetRevisionPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssetRevisionView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class ItemsModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    resource_id: UUID
    version: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class WorkflowPackageContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    graph: WorkflowGraph
    input_variables: Annotated[list[WorkflowVariable] | None, Field(max_length=100)] = None
    environment_variables: Annotated[list[WorkflowVariable] | None, Field(max_length=100)] = None
    conversation_variables: Annotated[list[WorkflowVariable] | None, Field(max_length=100)] = None
    system_variables: Annotated[list[WorkflowVariable] | None, Field(max_length=100)] = None
    dependencies: list[ItemsModel]
    triggers: Annotated[
        list[ScheduleTriggerDraft | WebhookTriggerDraft | PluginTriggerDraft] | None,
        Field(max_length=100),
    ] = None
    observability: dict[str, Any] | None = None
    features: ChatflowFeatures | EmptyPackageFeatures | None = None
    settings: dict[str, Any] | None = None


class WorkflowPackage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["senly-workflow"]
    version: Version1
    app: WorkflowPackageApplication
    workflow: WorkflowPackageContent


class LegacyDependencyReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    source_version: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    binding: ItemsModel | None


class LegacyWorkflowPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Literal["logicflow"]
    package: WorkflowPackage | None
    dependency_review: list[LegacyDependencyReview]
    issues: list[str]


class WorkflowPackagePreviewInput(RootModel[WorkflowPackage | LegacyWorkflowPackage]):
    root: WorkflowPackage | LegacyWorkflowPackage


class WorkflowPackagePreview(RootModel[WorkflowPackage | LegacyWorkflowPreview]):
    root: WorkflowPackage | LegacyWorkflowPreview


class WorkflowPackageReplacement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    package: WorkflowPackage
    reviewed: Literal[True]
    credential_bindings: Annotated[dict[str, UUID], Field(max_length=100)]


class WorkflowPackageCopy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    name: Annotated[str, Field(max_length=200, min_length=1, pattern=r"\S")]
    package: WorkflowPackage
    reviewed: Literal[True]
    credential_bindings: Annotated[dict[str, UUID], Field(max_length=100)]


class CatalogSubmitInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]
    evaluation_ref: UUID | None
    dependency_versions: list[ItemsModel]


class CatalogPublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    evaluation_id: UUID
    dependency_versions: Annotated[list[ItemsModel], Field(min_length=1)]
    review_ref: UUID
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class AssetRevisionPublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    review_ref: UUID
    evaluation_ref: UUID
    dependency_versions: list[ItemsModel]
    reason: Annotated[str, Field(max_length=2000, min_length=1, pattern="\\S")]


class AssetContentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    content: Annotated[dict[str, Any], Field(min_length=1)]


class Check(RootModel[str]):
    root: Annotated[str, Field(min_length=1)]


class AssetContentView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    content_id: UUID
    kind: Annotated[str, Field(max_length=32, min_length=1)]
    schema_version: Annotated[str, Field(max_length=32, min_length=1)]
    schema_ref: Annotated[str, Field(max_length=256, min_length=1)]
    content: Annotated[dict[str, Any], Field(min_length=1)]
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    created_at: AwareDatetime
    created_by: UUID


class AssetContentPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AssetContentView]
    next_cursor: Annotated[str | None, Field(min_length=1)]
    as_of: AwareDatetime


class AssetValidationView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    environment_id: UUID
    organization_id: UUID
    validation_id: UUID
    asset_revision_id: UUID
    checksum: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    checks: Annotated[list[Check], Field(min_length=1)]
    dependency_versions: list[ItemsModel]
    passed: bool
    created_at: AwareDatetime
    created_by: UUID


class AssetRevisionContentView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: AssetRevisionView
    content: AssetContentView


class AssetValidationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]
    dependency_versions: list[ItemsModel]
