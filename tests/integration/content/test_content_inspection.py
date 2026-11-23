from pathlib import Path

import pytest
from senly.content.errors import ContentFailure
from senly.content.inspection import inspect_content, inspect_markdown, inspect_pdf, inspect_text

ROOT = Path(__file__).resolve().parents[3]


def test_real_project_content_is_identified_and_checked() -> None:
    inspectors = {"text/markdown": inspect_markdown, "text/plain": inspect_text}
    with (ROOT / "design/HLD.md").open("rb") as content:
        inspect_content(content, "text/markdown", 10, inspectors)
        assert content.tell() == 0
    with (ROOT / "design/PRD.pdf").open("rb") as content:
        with pytest.raises(ContentFailure, match="媒体类型"):
            inspect_content(content, "text/markdown", 10, inspectors)
        with pytest.raises(ContentFailure, match="没有获准检查器"):
            inspect_content(content, "application/pdf", 10, inspectors)
        inspectors["application/pdf"] = inspect_pdf
        with pytest.raises(ContentFailure, match="页数"):
            inspect_content(content, "application/pdf", 10, inspectors)
        inspect_content(content, "application/pdf", 2000, inspectors)
        assert content.tell() == 0
