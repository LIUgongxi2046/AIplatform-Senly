import hashlib
import json
import os
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

import tiktoken
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    computed_field,
    validate_call,
)

from senly.model_gateway.errors import ModelInputError


def serialize_model_input(payload: JsonValue) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

ENCODING_ASSETS = {
    "cl100k_base": (
        "9b5ad71b2ce5302211f9c61530b329a4922fc6a4",
        "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7",
    ),
    "o200k_base": (
        "fb374d419588a4632f3f557e76b4b70aebbca790",
        "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d",
    ),
}


class TokenizerDefinition(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    tokenizer_ref: UUID
    encoding_name: Literal["cl100k_base", "o200k_base"]
    library_version: Literal["0.14.0"]
    source_ref: UUID
    source_version: Annotated[str, Field(min_length=1, pattern=r"\S")]


class TextCapacityLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    input_tokens: Annotated[int, Field(ge=0, strict=True)]
    output_tokens: Annotated[int, Field(ge=0, strict=True)]
    context_tokens: Annotated[int, Field(gt=0, strict=True)]


class InputCapacityEstimate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tokenizer_ref: UUID
    encoding_name: Literal["cl100k_base", "o200k_base"]
    library_version: Literal["0.14.0"]
    asset_sha256: Annotated[str, Field(pattern="^[a-f0-9]{64}$")]
    source_ref: UUID
    source_version: str
    measured_at: AwareDatetime
    input_tokens: Annotated[int, Field(ge=0)]
    reserved_output_tokens: Annotated[int, Field(ge=0)]

    @computed_field
    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.reserved_output_tokens


class PreparedTokenizer:
    def __init__(self, definition: TokenizerDefinition, cache_directory: Path) -> None:
        self.definition = definition
        self.cache_directory = cache_directory.resolve(strict=True)
        self._asset_name, self._asset_hash = ENCODING_ASSETS[definition.encoding_name]
        if (
            version("tiktoken") != definition.library_version
            or tiktoken.__version__ != definition.library_version
        ):
            raise ModelInputError("Tokenizer库版本与登记资料不一致")
        self._require_asset()
        configured_cache = os.environ["TIKTOKEN_CACHE_DIR"]
        if (
            not configured_cache
            or Path(configured_cache).resolve(strict=True) != self.cache_directory
        ):
            raise ModelInputError("Tokenizer需要明确且一致的编码资料目录")
        # 仅在明确准备阶段加载编码，发送阶段只使用已经加载的Encoding。
        self._encoding = tiktoken.get_encoding(definition.encoding_name)

    def _require_asset(self) -> None:
        asset = self.cache_directory / self._asset_name
        if hashlib.sha256(asset.read_bytes()).hexdigest() != self._asset_hash:
            raise ModelInputError("Tokenizer编码资料摘要与登记版本不一致")

    @validate_call(config=ConfigDict(hide_input_in_errors=True))
    def assess(
        self,
        serialized_input: str,
        reserved_output_tokens: Annotated[int, Field(ge=0, strict=True)],
        limits: TextCapacityLimits,
    ) -> InputCapacityEstimate:
        self._require_asset()
        input_tokens = len(self._encoding.encode_ordinary(serialized_input))
        if input_tokens > limits.input_tokens:
            raise ModelInputError("模型输入超过登记输入容量")
        if reserved_output_tokens > limits.output_tokens:
            raise ModelInputError("模型输出预留超过登记输出容量")
        if input_tokens + reserved_output_tokens > limits.context_tokens:
            raise ModelInputError("模型完整输入及输出预留超过登记总容量")
        return InputCapacityEstimate(
            tokenizer_ref=self.definition.tokenizer_ref,
            encoding_name=self.definition.encoding_name,
            library_version=self.definition.library_version,
            asset_sha256=self._asset_hash,
            source_ref=self.definition.source_ref,
            source_version=self.definition.source_version,
            measured_at=datetime.now(UTC),
            input_tokens=input_tokens,
            reserved_output_tokens=reserved_output_tokens,
        )
