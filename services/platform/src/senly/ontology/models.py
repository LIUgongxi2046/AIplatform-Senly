from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from senly.contracts.data_models import ActionDefinition


class ObjectStatus(StrEnum):
    DRAFT = "Draft"
    VALIDATING = "Validating"
    READY = "Ready"
    PUBLISHED = "Published"
    DISABLED = "Disabled"
    FAILED = "Failed"


class ObjectKind(StrEnum):
    OBJECT_TYPE = "OBJECT_TYPE"
    RELATION_TYPE = "RELATION_TYPE"
    METRIC = "METRIC"
    IDENTITY_MAPPING = "IDENTITY_MAPPING"


class RuleKind(StrEnum):
    COMPUTATION_RULE = "COMPUTATION_RULE"
    ACTION = "ACTION"


class ValidationState(StrEnum):
    NOT_RUN = "NOT_RUN"
    PASSED = "PASSED"
    FAILED = "FAILED"


class RelationStatus(StrEnum):
    ACTIVE = "Active"
    EXPIRED = "Expired"
    DISABLED = "Disabled"


STATUS_LABELS = {
    ObjectStatus.DRAFT: "草稿",
    ObjectStatus.VALIDATING: "验证中",
    ObjectStatus.READY: "已就绪",
    ObjectStatus.PUBLISHED: "已发布",
    ObjectStatus.DISABLED: "已停用",
    ObjectStatus.FAILED: "失败",
}

KIND_LABELS = {
    ObjectKind.OBJECT_TYPE: "业务对象",
    ObjectKind.RELATION_TYPE: "关系类型",
    ObjectKind.METRIC: "指标",
    ObjectKind.IDENTITY_MAPPING: "标识映射",
}

RULE_KIND_LABELS = {
    RuleKind.COMPUTATION_RULE: "计算规则",
    RuleKind.ACTION: "业务动作",
}

VALIDATION_LABELS = {
    ValidationState.NOT_RUN: "未验证",
    ValidationState.PASSED: "验证通过",
    ValidationState.FAILED: "验证未通过",
}

RELATION_LABELS = {
    RelationStatus.ACTIVE: "有效",
    RelationStatus.EXPIRED: "已过期",
    RelationStatus.DISABLED: "已停用",
}


class OntologyFailureCode(StrEnum):
    UNAVAILABLE = "ONTOLOGY_RESOURCE_UNAVAILABLE"
    CONFLICT = "ONTOLOGY_VERSION_CONFLICT"
    DENIED = "ONTOLOGY_SCOPE_DENIED"
    INVALID = "ONTOLOGY_INPUT_INVALID"
    DEPENDENCY = "ONTOLOGY_DEPENDENCY_BLOCKED"


class ObjectCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    kind: ObjectKind = ObjectKind.OBJECT_TYPE
    identifier: str = Field(min_length=1, max_length=64, pattern="\\S")
    fields_text: str = Field(min_length=1, max_length=4000, pattern="\\S")
    relation_endpoint: str = Field(min_length=1, max_length=4000, pattern="\\S")
    cardinality: str = Field(min_length=1, max_length=4000, pattern="\\S")
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None = None
    source_mapping: str = Field(min_length=1, max_length=4000, pattern="\\S")
    permission: str = Field(min_length=1, max_length=4000, pattern="\\S")


class ObjectPatchInput(ObjectCreateInput):
    pass


class ObjectView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    object_id: str
    version: str
    name: str
    kind: str
    kind_label: str
    identifier: str
    fields_text: str
    relation_endpoint: str
    cardinality: str
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None
    source_mapping: str
    permission: str
    status: str
    status_label: str
    validation_state: str
    validation_label: str
    owner_id: str
    owner_name: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class ObjectPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ObjectView]
    next_cursor: str | None = None


class RuleCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    kind: RuleKind = RuleKind.COMPUTATION_RULE
    inputs_text: str = Field(min_length=1, max_length=4000, pattern="\\S")
    outputs_text: str = Field(min_length=1, max_length=4000, pattern="\\S")
    unit: str = Field(min_length=1, max_length=64, pattern="\\S")
    subject: str = Field(min_length=1, max_length=200, pattern="\\S")
    approval: str = Field(min_length=1, max_length=4000, pattern="\\S")
    tool: str = Field(min_length=1, max_length=4000, pattern="\\S")
    unique_key: str = Field(min_length=1, max_length=128, pattern="\\S")
    completion_state: str = Field(min_length=1, max_length=4000, pattern="\\S")
    description: str = Field(min_length=1, max_length=8000, pattern="\\S")


class RulePatchInput(RuleCreateInput):
    pass


class ActionRuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    definition: ActionDefinition


class RuleView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    version: str
    name: str
    kind: str
    kind_label: str
    inputs_text: str
    outputs_text: str
    unit: str
    subject: str
    approval: str
    tool: str
    unique_key: str
    completion_state: str
    description: str
    status: str
    status_label: str
    validation_state: str
    validation_label: str
    owner_id: str
    owner_name: str
    created_at: AwareDatetime
    updated_at: AwareDatetime
    definition: ActionDefinition | None = None


class RulePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RuleView]
    next_cursor: str | None = None


class ValidateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")


class PublishInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")
    compatibility: str = Field(min_length=1, max_length=2000, pattern="\\S")
    impact_snapshot: str = Field(min_length=1, max_length=2000, pattern="\\S")
    review: str = Field(min_length=1, max_length=2000, pattern="\\S")


class DisableInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000, pattern="\\S")
    impact_snapshot: str = Field(min_length=1, max_length=2000, pattern="\\S")
    handling_plan: str = Field(min_length=1, max_length=2000, pattern="\\S")


class ConsumerView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consumer_id: str
    resource_id: str
    name: str
    kind: str
    revision: str
    impact: str


class ConsumerPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ConsumerView]
    next_cursor: str | None = None


class RelationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relation_id: str
    subject_id: str
    object_id: str
    relation_label: str
    cardinality: str
    constraint_text: str
    source_batch: str
    status: str
    status_label: str
    valid_from: AwareDatetime
    valid_until: AwareDatetime | None


class RelationPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[RelationView]
    next_cursor: str | None = None


class ImpactView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource_id: str
    resource_name: str
    current_version: str
    consumers: list[ConsumerView]
    relations: list[RelationView]
    open_work_count: int
    compatible: bool
    compatibility_note: str
