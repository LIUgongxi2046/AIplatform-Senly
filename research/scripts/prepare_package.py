import hashlib
import json
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research"
rows = json.loads((RESEARCH / "inventory.json").read_text())
for row in rows:
    source = RESEARCH / "library" / row["file"]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == row["sha256"], str(source)

files = [ROOT / "competitive-benchmark.md"]
files.extend(path for path in RESEARCH.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
package = ROOT / "enterprise-ai-research-2026-11-06.zip"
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
