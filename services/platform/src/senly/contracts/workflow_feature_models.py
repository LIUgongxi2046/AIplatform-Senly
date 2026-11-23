from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

type FeatureText = Annotated[str, Field(pattern=r"\S")]
type FeatureFileType = Annotated[str, Field(pattern=r"^[A-Z0-9]+(?:\.[A-Z0-9]+)*$")]
type Moderation = Literal["KEYWORDS", "CUSTOM_API", "MODERATION"]
type LegacyModeration = Literal["关键词", "自定义接口", "Moderation"]

LEGACY_MODERATION: dict[LegacyModeration, Moderation] = {
    "关键词": "KEYWORDS", "自定义接口": "CUSTOM_API", "Moderation": "MODERATION",
}


class ChatflowFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")
    opening_message: FeatureText
    suggested_questions: list[FeatureText]
    follow_up_questions: StrictBool
    voice_input: StrictBool
    voice_output: StrictBool
    file_upload: StrictBool
    file_types: Annotated[list[FeatureFileType], Field(min_length=1)]
    max_files: Annotated[int, Field(strict=True, gt=0, le=9007199254740991)]
    show_citations: StrictBool
    moderation: Moderation
    moderation_notice: FeatureText
    annotated_replies: StrictBool
    match_threshold: Annotated[float, Field(strict=True, ge=0, le=1, allow_inf_nan=False)]
    alternative_answers: StrictBool

    @field_validator("file_types")
    @classmethod
    def distinct_file_types(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("文件类型不能重复")
        return values


class EmptyPackageFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LegacyChatflowFeatures(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["Chatflow", "Workflow"] = Field(alias="应用类型")
    opening_message: FeatureText = Field(alias="开场白")
    suggested_questions: str = Field(alias="建议问题")
    follow_up_questions: Literal["开启", "关闭"] = Field(alias="后续问题")
    voice_input: Literal["开启", "关闭"] = Field(alias="语音输入")
    voice_output: Literal["开启", "关闭"] = Field(alias="语音输出")
    file_upload: Literal["允许", "禁用"] = Field(alias="文件上传")
    file_types: str = Field(alias="文件类型")
    max_files: Annotated[int, Field(gt=0, le=9007199254740991)] = Field(alias="文件数量")
    show_citations: Literal["开启", "关闭"] = Field(alias="引用显示")
    moderation: LegacyModeration = Field(alias="内容审核")
    moderation_notice: FeatureText = Field(alias="审核提示")
    annotated_replies: Literal["开启", "关闭"] = Field(alias="标注回复")
    match_threshold: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = Field(
        alias="匹配阈值",
    )
    alternative_answers: Literal["开启", "关闭"] = Field(alias="生成备选答案")

    @field_validator("max_files", "match_threshold", mode="before")
    @classmethod
    def require_number(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("文件数量和匹配阈值需要数字")
        return value

    def normalized(self) -> ChatflowFeatures:
        questions = (line.strip() for line in self.suggested_questions.splitlines())
        return ChatflowFeatures(
            opening_message=self.opening_message,
            suggested_questions=[question for question in questions if question],
            follow_up_questions=self.follow_up_questions == "开启",
            voice_input=self.voice_input == "开启", voice_output=self.voice_output == "开启",
            file_upload=self.file_upload == "允许",
            file_types=[item.strip().upper() for item in self.file_types.split(",")],
            max_files=self.max_files, show_citations=self.show_citations == "开启",
            moderation=LEGACY_MODERATION[self.moderation],
            moderation_notice=self.moderation_notice,
            annotated_replies=self.annotated_replies == "开启",
            match_threshold=self.match_threshold,
            alternative_answers=self.alternative_answers == "开启",
        )
