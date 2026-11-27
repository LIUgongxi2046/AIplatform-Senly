from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CourseStatus(StrEnum):
    PUBLISHED = "Published"
    RETIRED = "Retired"


class EnrollmentState(StrEnum):
    LEARNING = "Learning"
    PENDING_EXAM = "PendingExam"
    COMPLETED = "Completed"
    RETRAINING = "Retraining"


class AttemptState(StrEnum):
    SUBMITTED = "Submitted"
    SCORED = "Scored"
    RETRAINING = "Retraining"


COURSE_STATUS_LABELS = {
    CourseStatus.PUBLISHED: "已发布",
    CourseStatus.RETIRED: "已停用",
}

ENROLLMENT_STATE_LABELS = {
    EnrollmentState.LEARNING: "学习中",
    EnrollmentState.PENDING_EXAM: "待考核",
    EnrollmentState.COMPLETED: "已完成",
    EnrollmentState.RETRAINING: "需复训",
}

ATTEMPT_STATE_LABELS = {
    AttemptState.SUBMITTED: "已提交",
    AttemptState.SCORED: "已评分",
    AttemptState.RETRAINING: "需复训",
}


class Chapter(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: Annotated[int, Field(ge=0)]
    title: Annotated[str, Field(min_length=1, max_length=200)]
    content: Annotated[str, Field(min_length=1)]


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    index: Annotated[int, Field(ge=0)]
    question: Annotated[str, Field(min_length=1)]
    options: Annotated[list[str], Field(min_length=2, max_length=10)]
    answer: Annotated[str, Field(min_length=1)]
    basis: Annotated[str, Field(min_length=1)]


class PassRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    pass_score: Annotated[int, Field(ge=1, le=100)]
    retraining_requirement: Annotated[str, Field(min_length=1)]


class CourseSummaryView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    course_number: str
    title: str
    position: str
    chapter_count: int
    syllabus_version: str
    status: str
    status_label: str
    enrollment_state: str | None
    enrollment_label: str | None
    progress: int | None
    can_learn: bool
    can_exam: bool


class CoursePage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[CourseSummaryView]
    next_cursor: str | None
    total: int
    as_of: datetime


class EnrollmentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    enrollment_id: UUID
    course_id: UUID
    principal_id: UUID
    position: str
    progress: int
    state: str
    state_label: str
    completed_chapters: list[int]
    version: str
    updated_at: datetime


class ChapterView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    title: str
    content: str
    completed: bool


class CourseView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    course_number: str
    title: str
    position: str
    syllabus_version: str
    status: str
    status_label: str
    chapters: list[ChapterView]
    enrollment: EnrollmentView | None
    latest_attempt_id: UUID | None = None
    can_learn: bool
    can_exam: bool


class ProgressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completed_chapters: Annotated[list[int], Field(min_length=0, max_length=200)]
    intent: Literal["save", "complete"]


class ExamQuestionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    question: str
    options: list[str]


class ExamView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    course_number: str
    title: str
    question_bank_version: str
    questions: list[ExamQuestionView]
    can_submit: bool
    latest_attempt_id: UUID | None = None


class AttemptAnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_index: Annotated[int, Field(ge=0)]
    answer: Annotated[str, Field(min_length=1, max_length=2000)]


class AttemptInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_bank_version: Annotated[str, Field(min_length=1, max_length=64)]
    answers: Annotated[list[AttemptAnswerInput], Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def validate_answers(self) -> Self:
        indexes = [item.question_index for item in self.answers]
        if len(indexes) != len(set(indexes)):
            raise ValueError("答题项不能重复")
        return self


class ScoreBasisView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_index: int
    question: str
    your_answer: str
    correct_answer: str
    basis: Annotated[str, Field(min_length=1)] | None = None
    correct: bool


class AttemptView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    environment_id: UUID
    organization_id: UUID
    attempt_id: UUID
    attempt_number: str
    course_id: UUID
    principal_id: UUID
    question_bank_version: str
    score: int
    pass_score: int
    passed: bool
    state: str
    state_label: str
    score_basis: list[ScoreBasisView]
    retraining_requirement: str | None
    version: str
    submitted_at: datetime


class AttemptInputRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question_bank_version: str
    answers: tuple[AttemptAnswerInput, ...]


class AttemptPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AttemptView]
    total: int
    as_of: datetime


class CourseExplainInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, Field(min_length=1, max_length=2000)]


class CourseExplainView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: UUID
    answer: str
    basis: list[str]
    model_call_id: str | None = None
