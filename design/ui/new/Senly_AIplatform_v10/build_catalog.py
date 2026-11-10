import csv
import json
import shutil
from pathlib import Path


root = Path(__file__).resolve().parent
with (root.parent / "page-specs.csv").open(encoding="utf-8", newline="") as stream:
    pages = list(csv.DictReader(stream))
assert len(pages) == 206
assert len({page["screen_id"] for page in pages}) == 206
for page in pages:
    if page["screen_id"] == "Y01":
        page["name"] = "HeySenly"
    if page["screen_id"] == "W02":
        page.update({"parent": "", "level": "1", "name": "开始新对话"})
pages.extend(json.loads((root / "additional-pages.json").read_text()))
for record in json.loads((root / "studio-pages.json").read_text()):
    screen_id, parent, name, refs = record
    parent_page = next(page for page in pages if page["screen_id"] == parent)
    pages.append({"screen_id": screen_id, "parent": parent, "level": str(int(parent_page["level"]) + 1), "module": parent_page["module"], "name": name, "requirement_refs": refs, "layout": "studio", "role": "授权员工", "content": name, "primary_action": "保存配置", "profile": "edit"})
assert len({page["screen_id"] for page in pages}) == len(pages)
(root / "catalog.json").write_text(json.dumps(pages, ensure_ascii=False, indent=2) + "\n")
vendor = root / "assets/vendor"
vendor.mkdir(exist_ok=True)
package = root.parents[2] / ".ui-work/browser/node_modules/chart.js"
shutil.copy2(package / "dist/chart.umd.js", vendor / "chart.umd.js")
shutil.copy2(package / "LICENSE.md", vendor / "chart-LICENSE.md")


def write_csv(filename, records):
    with (root / filename).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


write_csv("screen-design-map.csv", [{"source_id": row["requirement_refs"], "screen_id": row["screen_id"], "name": row["name"], "source_type": "INFERRED", "status": "CREATED", "artifact_path": "index.html", "route": "#" + row["screen_id"], "layout": row["layout"], "notes": "HTML业务界面；数据为获准的模拟数据"} for row in pages])
write_csv("page-asset-map.csv", [{"screen_id": row["screen_id"], "asset_id": "brand-logo", "usage": "侧栏品牌"} for row in pages] + [{"screen_id": row["screen_id"], "asset_id": "ip-head", "usage": "侧栏头像与HeySenly"} for row in pages])
print(json.dumps({"pages": len(pages), "catalog": "catalog.json", "chart_version": json.loads((package / "package.json").read_text())["version"]}))
