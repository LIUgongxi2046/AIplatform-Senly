import json
from pathlib import Path

from senly.contracts.locators import verify_text_locator
from senly.contracts.models import Locator1

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_actual_design_document_codepoint_range_matches_excerpt() -> None:
    samples = json.loads((ROOT / "design/lld/sample_dataset.json").read_text())
    for sample in samples:
        original = (ROOT / sample["source_ref"]).read_text()
        excerpt = sample["markdown_text"]
        start = original.index(excerpt)
        locator = Locator1(kind="text", text_start=start, text_end=start + len(excerpt))
        assert verify_text_locator(original, locator, excerpt) == excerpt
