import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research"
rows = json.loads((RESEARCH / "inventory.json").read_text())
files = {
    path for path in RESEARCH.iterdir() if path.is_file() and not path.name.startswith(".")
}
files.update((RESEARCH / "scripts").glob("*.py"))
for row in rows:
    source = RESEARCH / "library" / row["file"]
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != row["sha256"]:
        raise ValueError(f"资料校验值不一致：{source}")
    files.add(source)
    files.add(source.with_name(f"{source.name}.metadata.json"))
    if source.suffix in {".pdf", ".html"}:
        files.add(source.with_suffix(".txt"))
    if source.suffix == ".html":
        files.add(source.with_suffix(".links.json"))

output = ROOT / ".research_work" / "research-package"
output.mkdir(parents=True, exist_ok=True)
package = output / "enterprise-ai-research.zip"
with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
    for path in sorted(files):
        archive.write(path, path.relative_to(ROOT))
with zipfile.ZipFile(package) as archive:
    assert archive.testzip() is None, "资料包完整性检查失败"
    assert len(archive.namelist()) == len(files), "资料包文件数量不一致"

digest = hashlib.sha256(package.read_bytes()).hexdigest()
package.with_suffix(".zip.sha256").write_text(f"{digest}  {package.name}\n")
print(json.dumps({"package": str(package), "files": len(files), "bytes": package.stat().st_size,
                  "sha256": digest, "sources": len(rows),
                  "pdfs": sum(row["file"].endswith(".pdf") for row in rows),
                  "pdf_pages": sum(row.get("pages", 0) for row in rows)}, ensure_ascii=False))
