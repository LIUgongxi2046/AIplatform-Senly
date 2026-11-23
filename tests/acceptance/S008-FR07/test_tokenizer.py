import os
from pathlib import Path
from typing import Literal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from senly.model_gateway.errors import ModelInputError
from senly.model_gateway.tokenizer import (
    PreparedTokenizer,
    TextCapacityLimits,
    TokenizerDefinition,
)

SOURCE = "SIMULATED模型容量核验，包含中文与English。"


def definition(name: Literal["cl100k_base", "o200k_base"] = "cl100k_base") -> TokenizerDefinition:
    return TokenizerDefinition(
        tokenizer_ref=uuid4(),
        encoding_name=name,
        library_version="0.14.0",
        source_ref=uuid4(),
        source_version="SIMULATED-tokenizer-20261111-v1",
    )


@pytest.mark.parametrize("name,expected", [("cl100k_base", 17), ("o200k_base", 13)])
def test_registered_tokenizer_measures_complete_unicode_input_and_exact_capacity(
    name: Literal["cl100k_base", "o200k_base"], expected: int
) -> None:
    profile = definition(name)
    tokenizer = PreparedTokenizer(profile, Path(os.environ["TIKTOKEN_CACHE_DIR"]))
    limits = TextCapacityLimits(input_tokens=expected, output_tokens=5, context_tokens=expected + 5)
    estimate = tokenizer.assess(SOURCE, 5, limits)
    assert estimate.input_tokens == expected
    assert estimate.reserved_output_tokens == 5
    assert estimate.total_tokens == expected + 5
    assert estimate.tokenizer_ref == profile.tokenizer_ref
    assert estimate.encoding_name == name
    assert estimate.library_version == "0.14.0"
    assert estimate.source_ref == profile.source_ref
    assert estimate.source_version == profile.source_version


@pytest.mark.parametrize(
    "limits,output",
    [
        (TextCapacityLimits(input_tokens=16, output_tokens=5, context_tokens=22), 5),
        (TextCapacityLimits(input_tokens=17, output_tokens=5, context_tokens=23), 6),
        (TextCapacityLimits(input_tokens=17, output_tokens=5, context_tokens=21), 5),
    ],
)
def test_input_output_and_context_limits_reject_before_model_sending(
    limits: TextCapacityLimits, output: int
) -> None:
    tokenizer = PreparedTokenizer(definition(), Path(os.environ["TIKTOKEN_CACHE_DIR"]))
    with pytest.raises(ModelInputError, match="容量"):
        tokenizer.assess(SOURCE, output, limits)


def test_missing_assets_fail_without_preparing_another_cache(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        PreparedTokenizer(definition(), tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_changed_assets_fail_without_downloading_replacement(tmp_path: Path) -> None:
    cache_name = "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"
    original = (Path(os.environ["TIKTOKEN_CACHE_DIR"]) / cache_name).read_bytes()
    changed = bytes([original[0] ^ 1]) + original[1:]
    asset = tmp_path / cache_name
    asset.write_bytes(changed)
    with pytest.raises(ModelInputError, match="摘要"):
        PreparedTokenizer(definition(), tmp_path)
    assert asset.read_bytes() == changed
    assert list(tmp_path.iterdir()) == [asset]


@pytest.mark.parametrize(
    "field,value", [("encoding_name", "unknown"), ("library_version", "0.0.0")]
)
def test_unregistered_encoding_and_library_versions_are_rejected(field: str, value: str) -> None:
    profile = definition().model_dump(mode="json")
    profile[field] = value
    with pytest.raises(ValidationError):
        TokenizerDefinition.model_validate(profile)
