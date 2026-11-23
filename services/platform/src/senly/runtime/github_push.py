from datetime import UTC
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, StrictBool

from senly.contracts.workflow_models import WorkflowVariableName

type CommitId = Annotated[str, Field(pattern="^[a-f0-9]{40}$")]
type RepositoryId = Annotated[int, Field(strict=True, gt=0)]
type HookId = Annotated[int, Field(strict=True, gt=0)]
type PushField = Literal[
    "repository_id", "ref", "before", "after", "created", "deleted", "forced", "head_commit_date",
]


class GitHubPushSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    repository_id: RepositoryId
    credential_ref: UUID
    input_fields: Annotated[dict[WorkflowVariableName, PushField], Field(max_length=100)]


class GitHubRepository(BaseModel):
    id: RepositoryId


class GitHubHook(BaseModel):
    id: HookId


class GitHubPingPayload(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    repository: GitHubRepository
    hook_id: HookId
    hook: GitHubHook


class GitHubHeadCommit(BaseModel):
    timestamp: AwareDatetime


class GitHubPushPayload(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    repository: GitHubRepository
    ref: Annotated[str, Field(min_length=1, max_length=256, pattern="^refs/")]
    before: CommitId
    after: CommitId
    created: StrictBool
    deleted: StrictBool
    forced: StrictBool
    head_commit: GitHubHeadCommit | None
    commits: list[dict[str, JsonValue]]
    pusher: dict[str, JsonValue]

    def variables(self, source: GitHubPushSource) -> dict[str, JsonValue]:
        values: dict[PushField, JsonValue] = {
            "repository_id": str(self.repository.id), "ref": self.ref,
            "before": self.before, "after": self.after, "created": self.created,
            "deleted": self.deleted, "forced": self.forced,
        }
        if self.head_commit is not None:
            commit_time = self.head_commit.timestamp.astimezone(UTC)
            values["head_commit_date"] = commit_time.date().isoformat()
        if not set(source.input_fields.values()) <= values.keys():
            raise ValueError("GitHub 投递缺少发布映射所需字段")
        return {name: values[field] for name, field in source.input_fields.items()}
