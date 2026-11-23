from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class SourceStatus(StrEnum):
    NORMAL = "NORMAL"
    PARTIAL_FAILED = "PARTIAL_FAILED"
    QUALITY_QUARANTINED = "QUALITY_QUARANTINED"
    SCHEMA_CHANGED = "SCHEMA_CHANGED"
    DELAY_ALERT = "DELAY_ALERT"
    CREDENTIAL_ROTATION = "CREDENTIAL_ROTATION"
    MAPPING_PENDING = "MAPPING_PENDING"


class BatchStatus(StrEnum):
    SUCCEEDED = "SUCCEEDED"
    PARTIAL = "PARTIAL"
    QUALITY_QUARANTINED = "QUALITY_QUARANTINED"
    SCHEMA_BLOCKED = "SCHEMA_BLOCKED"
    DELAY_RECOVERED = "DELAY_RECOVERED"
    RUNNING = "RUNNING"
    FAILED = "FAILED"


class ValidationState(StrEnum):
    NOT_RUN = "NOT_RUN"
    PASSED = "PASSED"
    FAILED = "FAILED"


class RecoveryDecision(StrEnum):
    CONTINUE = "CONTINUE"
    APPROVED = "APPROVED"
    RETURNED = "RETURNED"


SOURCE_LABELS = {
    SourceStatus.NORMAL: "正常",
    SourceStatus.PARTIAL_FAILED: "部分失败",
    SourceStatus.QUALITY_QUARANTINED: "质量隔离",
    SourceStatus.SCHEMA_CHANGED: "Schema 变更",
    SourceStatus.DELAY_ALERT: "延迟告警",
    SourceStatus.CREDENTIAL_ROTATION: "凭证待轮换",
    SourceStatus.MAPPING_PENDING: "待补映射",
}

BATCH_LABELS = {
    BatchStatus.SUCCEEDED: "完成",
    BatchStatus.PARTIAL: "部分失败",
    BatchStatus.QUALITY_QUARANTINED: "质量隔离",
    BatchStatus.SCHEMA_BLOCKED: "Schema 阻断",
    BatchStatus.DELAY_RECOVERED: "延迟恢复",
    BatchStatus.RUNNING: "运行中",
    BatchStatus.FAILED: "失败",
}

RECOVERY_LABELS = {
    RecoveryDecision.CONTINUE: "继续验证",
    RecoveryDecision.APPROVED: "验证通过，等待恢复批准",
    RecoveryDecision.RETURNED: "退回处理",
}

KIND_LABELS = {
    "REST_API": "REST API",
    "DATABASE_API": "数据库 API",
    "FILE": "文件",
    "EVENT": "事件流",
}

VALIDATION_LABELS = {
    ValidationState.NOT_RUN: "未验证",
    ValidationState.PASSED: "配置校验通过",
    ValidationState.FAILED: "配置校验未通过",
}


class DataFailureCode(StrEnum):
    UNAVAILABLE = "DATA_RESOURCE_UNAVAILABLE"
    CONFLICT = "DATA_VERSION_CONFLICT"
    VERSION_REQUIRED = "DATA_VERSION_REQUIRED"
    DENIED = "DATA_SCOPE_DENIED"
    INVALID = "DATA_INPUT_INVALID"
    DEPENDENCY = "DATA_DEPENDENCY_BLOCKED"


class SourceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    resource_id: UUID
    name: str
    kind: str
    kind_label: str
    system: str
    owner_name: str
    scope: str
    frequency: str
    watermark_field: str
    key_fields: list[str]
    license: str
    api_id: str
    credential_ref: str
    schema_version: str
    last_batch_id: str | None
    status: str
    status_label: str
    read_count: int
    rejected_count: int
    validation_state: str
    validation_label: str
    validated_at: datetime | None
    updated_at: datetime
    version: str
    can_configure: bool


class SourcePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SourceView]
    next_cursor: str | None
    total: int
    as_of: datetime


class SourceSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    counts: dict[str, int]
    total: int
    incremental_batches: int
    quarantined_rows: int
    pending_changes: int
    as_of: datetime


class SourcePatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Field(min_length=1, max_length=200)]
    kind: Annotated[str, Field(pattern="^(REST_API|DATABASE_API|FILE|EVENT)$")]
    license: Annotated[str, Field(min_length=1, max_length=200)]
    api_id: Annotated[str, Field(min_length=1, max_length=200)]
    credential_ref: Annotated[str, Field(min_length=1, max_length=200)]
    owner_name: Annotated[str, Field(min_length=1, max_length=200)]
    scope: Annotated[str, Field(min_length=1, max_length=200)]
    frequency: Annotated[str, Field(pattern="^(每 5 分钟|每小时|每天|事件触发)$")]


class QualityRuleView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    frequency: str
    watermark_field: str
    key_fields: list[str]
    null_ratio_limit: str
    duplicate_ratio_limit: str
    maximum_age_seconds: int
    maximum_age_label: str
    deletion_policy: str
    updated_at: datetime
    updated_by: str
    version: str


class QualityRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frequency: Annotated[str, Field(pattern="^(每 5 分钟|每小时|每天|事件触发)$")]
    watermark_field: Annotated[str, Field(min_length=1, max_length=128)]
    key_fields: Annotated[str, Field(min_length=1, max_length=500)]
    null_ratio_limit: Annotated[Decimal, Field(ge=0, le=1)]
    duplicate_ratio_limit: Annotated[Decimal, Field(ge=0, le=1)]
    maximum_age_seconds: Annotated[int, Field(ge=1, le=86400)]
    deletion_policy: Annotated[str, Field(min_length=1, max_length=2000)]


class BatchEvidenceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: str
    target: str
    expected: str
    handling: str
    state: str


class BatchRejectionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rejection_id: str
    subject: str
    field: str
    handling: str
    state: str


class BatchStepView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    detail: str
    state: str


class SyncBatchView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: str
    source_id: str
    source_name: str
    source_protocol: str
    source_schema: str
    source_owner: str
    mode: str
    read: int
    accepted: int
    quarantined: int
    deduplicated: int
    status: str
    status_label: str
    started_at: datetime
    finished_at: datetime
    watermark: str
    reason: str
    run_id: str | None
    parent_batch_id: str | None
    counts_reconciled: bool
    steps: list[BatchStepView]
    evidence: list[BatchEvidenceView]
    rejections: list[BatchRejectionView]
    version: str


class SyncBatchPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[SyncBatchView]
    next_cursor: str | None
    total: int
    as_of: datetime
    reconciliation: str


class BatchReplayInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class BatchEvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule: Annotated[str, Field(min_length=1, max_length=128)]
    target: Annotated[str, Field(min_length=1, max_length=256)]
    expected: Annotated[str, Field(min_length=1, max_length=2000)]
    handling: Annotated[str, Field(min_length=1, max_length=2000)]
    state: Annotated[str, Field(min_length=1, max_length=32)]


class BatchRejectionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rejection_id: Annotated[str, Field(min_length=1, max_length=64)]
    subject: Annotated[str, Field(min_length=1, max_length=256)]
    field: Annotated[str, Field(min_length=1, max_length=128)]
    handling: Annotated[str, Field(min_length=1, max_length=2000)]
    state: Annotated[str, Field(min_length=1, max_length=32)]


class SyncBatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    batch_id: Annotated[str, Field(min_length=1, max_length=64)]
    source_id: Annotated[str, Field(min_length=1, max_length=64)]
    mode: Annotated[str, Field(pattern="^(全量|增量|事件|版本事件|定向重放)$")]
    read: Annotated[int, Field(ge=0)]
    accepted: Annotated[int, Field(ge=0)]
    quarantined: Annotated[int, Field(ge=0)]
    deduplicated: Annotated[int, Field(ge=0)]
    status: BatchStatus
    started_at: AwareDatetime
    finished_at: AwareDatetime
    watermark: Annotated[str, Field(min_length=1, max_length=256)]
    partition_key: Annotated[str, Field(min_length=1, max_length=256)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    run_id: Annotated[str | None, Field(max_length=64)] = None
    parent_batch_id: Annotated[str | None, Field(max_length=64)] = None
    evidence: Annotated[list[BatchEvidenceInput], Field(max_length=50)] = []
    rejections: Annotated[list[BatchRejectionInput], Field(max_length=200)] = []


class ConsumerView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_id: str
    name: str
    kind: str
    revision: str
    owner_name: str
    open_work_ref: str | None
    impact: str


class StructureChangeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    change_id: str
    source_id: str
    field: str
    change: str
    compatibility: str
    impact: str
    batch_id: str
    status: str


class SourceDependencyView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: SourceView
    consumers: list[ConsumerView]
    changes: list[StructureChangeView]
    batches: list[SyncBatchView]
    as_of: datetime


class LineageNodeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: str
    label: str
    kind: str
    detail: str
    status: str


class LineageEdgeView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str
    target: str
    label: str
    cardinality: str
    constraint: str


class LineageInstanceView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relation: str
    subject: str
    object: str
    constraint: str
    impact: str


class LineageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[LineageNodeView]
    edges: list[LineageEdgeView]
    instances: list[LineageInstanceView]
    changes: list[StructureChangeView]
    as_of: datetime


class TableFieldView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    type: str
    required: bool
    description: str


class AppTableView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    table_id: str
    name: str
    owner_name: str
    scope: str
    source_id: str
    source_name: str
    version: str
    record_count: int
    field_count: int
    primary_key: str
    row_policy: str
    fields: list[TableFieldView]
    updated_at: datetime


class AppTablePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AppTableView]
    as_of: datetime


class RecordView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: str
    table_id: str
    values: dict[str, str]
    status: str
    source_version: str
    version: str
    updated_at: datetime


class RecordPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RecordView]
    total: int
    as_of: datetime
    fields: list[TableFieldView]


class RecordPatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, str]
    status: Annotated[str, Field(min_length=1, max_length=32)]


class StructureCandidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_key: Annotated[str, Field(min_length=1, max_length=128)]
    row_policy: Annotated[str, Field(min_length=1, max_length=500)]
    field_definitions: Annotated[str, Field(min_length=1, max_length=4000)]


class StructureCandidateView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    table_id: str
    primary_key: str
    row_policy: str
    field_definitions: str
    created_at: datetime
    created_by: str
    version: str


class RecoveryRunView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    purpose: str
    execution_status: str
    business_state: str
    started_at: datetime


class RecoveryRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recovery_id: str
    run_id: str
    task_title: str
    execution_status: str
    business_status: str
    decision: str
    decision_label: str
    reason: str
    checked: bool
    created_at: datetime
    created_by: str


class RecoveryCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: Annotated[str, Field(min_length=1, max_length=64)]
    decision: RecoveryDecision
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    checked: bool


class RecoveryPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    runs: list[RecoveryRunView]
    records: list[RecoveryRecordView]
    as_of: datetime


class RecoveryList(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RecoveryRecordView]
    as_of: datetime
