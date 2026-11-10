import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED


root = Path(__file__).resolve().parent
project = root.parents[2]
raw = json.loads((project / ".ui-work/workspace-browser-result.json").read_text())
assert not raw.get("isError"), raw
workspace = json.loads(raw["result"])
knowledge_raw = json.loads((project / ".ui-work/knowledge-persistence-result.json").read_text())
assert not knowledge_raw.get("isError"), knowledge_raw
knowledge = json.loads(knowledge_raw["result"])
assert knowledge["errors"] == [] and len(knowledge["checks"]) == 8
pages = json.loads((root / "catalog.json").read_text())
assert len(workspace["views"]) == len(pages) * 3
assert workspace["errors"] == [] and len(workspace["checks"]) >= 92
result = {"pages": len(pages), "viewport_checks": workspace["views"], "checks": workspace["checks"], "errors": workspace["errors"], "speech_audio_end_to_end": workspace["speech_audio_end_to_end"], "visual_screenshot_review": False}
result["knowledge_persistence"] = knowledge
(root / "workspace-validation.json").write_text(json.dumps(workspace, ensure_ascii=False, indent=2) + "\n")
(root / "browser-validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
destination = root.parent / "html-designs.zip"
files = [path for path in root.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
with ZipFile(destination, "w", compression=ZIP_DEFLATED) as archive:
    for path in files:
        archive.write(path, str(Path("senly-html") / path.relative_to(root)))
with ZipFile(destination) as archive:
    assert archive.testzip() is None
    assert len(archive.namelist()) == len(files)
print(json.dumps({"pages": result["pages"], "viewport_checks": len(result["viewport_checks"]), "browser_errors": len(result["errors"]), "archive_files": len(files), "archive_bytes": destination.stat().st_size}, ensure_ascii=False))
