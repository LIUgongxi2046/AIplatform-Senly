import argparse
import hashlib
import io
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup
from pypdf import PdfReader


ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "library"


def fetch(url):
    response = requests.get(url, timeout=(15, 60), headers={"User-Agent": "EnterpriseAIResearch/1.0"})
    response.raise_for_status()
    return response


def archive(item):
    target = LIBRARY / item["file"]
    metadata_path = target.with_name(target.name + ".metadata.json")
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text())
        assert hashlib.sha256(target.read_bytes()).hexdigest() == metadata["sha256"]
        return metadata
    response = fetch(item["url"])
    payload = response.content
    metadata = dict(item)
    metadata.update(final_url=response.url, bytes=len(payload), sha256=hashlib.sha256(payload).hexdigest(),
                    downloaded_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
                    content_type=response.headers.get("Content-Type", ""))
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix == ".pdf":
        assert payload.startswith(b"%PDF-"), f"PDF 格式不符合要求：{item['url']}"
        reader = PdfReader(io.BytesIO(payload))
        pages = [page.extract_text() or "" for page in reader.pages]
        assert pages, "PDF 没有页面"
        metadata.update(pages=len(pages), text_characters=sum(map(len, pages)),
                        low_text_pages=[index + 1 for index, text in enumerate(pages) if len(text.strip()) < 40])
        target.with_suffix(".txt").write_text("\n\n".join(f"[PDF page {i + 1}]\n{text}" for i, text in enumerate(pages)))
    elif target.suffix == ".html":
        soup = BeautifulSoup(payload, "html.parser")
        links = [{"label": node.get_text(" ", strip=True), "url": urljoin(response.url, node.get("href") or node.get("src"))}
                 for node in soup.select("a[href], iframe[src], embed[src]")]
        target.with_suffix(".links.json").write_text(json.dumps(links, ensure_ascii=False, indent=2))
        for node in soup.select("script, style, noscript"):
            node.decompose()
        text = soup.get_text("\n", strip=True)
        assert "Security Verification" not in text and "Protected by Tencent Cloud EdgeOne" not in text, "来源返回访问验证页面"
        assert len(text.strip()) >= 100, "网页正文不足，需要人工核查"
        metadata["text_characters"] = len(text)
        target.with_suffix(".txt").write_text(text)
    else:
        assert "text/html" not in metadata["content_type"], "文档下载返回了 HTML"
        metadata["text_characters"] = len(payload.decode("utf-8"))
    target.write_bytes(payload)
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2))
    print(json.dumps({"file": item["file"], "bytes": len(payload), "pages": metadata.get("pages")}, ensure_ascii=False), flush=True)
    return metadata


def archive_repo(repo):
    info = fetch(f"https://api.github.com/repos/{repo}").json()
    branch = info["default_branch"]
    commit = fetch(f"https://api.github.com/repos/{repo}/commits/{branch}").json()["sha"]
    tree = fetch(f"https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1").json()
    assert not tree.get("truncated"), "仓库目录返回不完整"
    paths = [entry["path"] for entry in tree["tree"] if entry["type"] == "blob"]
    root_docs = [p for p in paths if "/" not in p and (p.lower().startswith("readme") or p.startswith("LICENSE"))]
    preferred = [p for p in root_docs if p in {"README.md", "README_CN.md", "README_zh.md", "README.zh_CN.md", "LICENSE", "LICENSE-APACHE"}]
    deployment = [p for p in paths if p.endswith((".md", ".mdx")) and not p.startswith(".") and any(term in p.lower() for term in ["deployment", "self-host", "configuration", "advanced_setup", "docker/readme", "deploy.md"])]
    chosen = list(dict.fromkeys(preferred + sorted(deployment, key=lambda p: (p.count("/"), len(p)))[:5]))
    for path in chosen:
        archive({"title": f"{repo} / {path}", "url": f"https://raw.githubusercontent.com/{repo}/{commit}/{path}",
                 "file": f"opensource/{repo.split('/')[-1]}/{path.replace('/', '__')}", "source_type": "官方仓库",
                 "repository": repo, "commit": commit, "original_path": path})


def inventory():
    rows = [json.loads(path.read_text()) for path in sorted(LIBRARY.rglob("*.metadata.json"))]
    for row in rows:
        assert hashlib.sha256((LIBRARY / row["file"]).read_bytes()).hexdigest() == row["sha256"]
        if row["file"].endswith(".html"):
            assert row.get("text_characters", 0) >= 100, row["file"]
    (ROOT / "inventory.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
    lines = ["**公开资料下载目录**", "", "资料下载时间与 SHA-256、最终地址、仓库 commit、PDF 页数保存在同名 metadata.json 文件及 inventory.json 中。HTML 文件为公开网页快照，外部图片和脚本未归档；PDF 为来源提供的原文件。", "",
             "| 资料 | 类型 | 本地文件 | 页数 | 文本字符 | 来源 |", "|---|---|---|---|---|---|"]
    for row in rows:
        path = LIBRARY / row["file"]
        lines.append(f"| {row['title']} | {row['source_type']} | [打开](<{path}>) | {row.get('pages', '—')} | {row.get('text_characters', '—')} | [原始来源]({row['url']}) |")
    (ROOT / "资料目录.md").write_text("\n".join(lines) + "\n")
    print(json.dumps({"files": len(rows), "pdfs": sum(r["file"].endswith(".pdf") for r in rows), "pdf_pages": sum(r.get("pages", 0) for r in rows), "bytes": sum(r["bytes"] for r in rows)}, ensure_ascii=False))


parser = argparse.ArgumentParser()
parser.add_argument("mode", choices=["batch", "repo", "inventory"])
parser.add_argument("value", nargs="?")
args = parser.parse_args()
if args.mode == "batch":
    items = json.loads(Path(args.value).read_text())
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(archive, items))
elif args.mode == "repo":
    archive_repo(args.value)
else:
    inventory()
