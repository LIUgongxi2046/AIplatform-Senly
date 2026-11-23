import csv
import re
from collections import Counter
from pathlib import Path

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[2]
PRD = ROOT / "design/PRD.md"
PAGES = ROOT / "design/prd-prototype-map.csv"
TARGET = ROOT / "docs/verification/s009-cases.csv"
BDD = re.compile(r"(BDD-FR\d{2}-(?:UI\d*|[A-Z]))\b")
CLAUSE = re.compile(r"(?<![A-Za-z])(Given|When|Then)(?![A-Za-z])[：: ]*")


def cases():
    tokens = MarkdownIt("commonmark").enable("table").parse(PRD.read_text())
    with PAGES.open(newline="") as stream:
        pages = list(csv.DictReader(stream))
    ids = set()
    totals: Counter[str] = Counter()
    for token in tokens:
        if token.type != "inline" or not token.content.startswith("**BDD-FR"):
            continue
        match = BDD.search(token.content)
        if match is None or match[1] in ids:
            raise ValueError(f"用例编号无效或重复，PRD 第 {token.map} 行")
        case_id = match[1]
        ids.add(case_id)
        feature = case_id.split("-")[1]
        kind = "UI" if "-UI" in case_id else "BUSINESS"
        clauses = CLAUSE.split(token.content)
        if clauses[1::2] != ["Given", "When", "Then"]:
            raise ValueError(f"{case_id} 缺少完整前提、动作或断言")
        totals[kind] += 1
        page_ids = [
            page["screen_id"] for page in pages
            if case_id in (page["ui_bdd"] + ";" + page["production_bdd"]).split(";")
        ]
        yield {
            "check_id": "S009-" + case_id,
            "acceptance_id": case_id,
            "category": kind,
            "development_task": "S008-" + feature,
            "source": f"design/PRD.md:{token.map[0] + 1}",
            "screens": ";".join(page_ids),
            "given": clauses[2].strip(" ，。；"),
            "when": clauses[4].strip(" ，。；"),
            "then": clauses[6].strip(),
            "environment": "SIMULATED",
            "scope": "INACTIVE" if case_id in {"BDD-FR16-A", "BDD-FR16-B"} else "APPLICABLE",
        }
    if totals != {"BUSINESS": 128, "UI": 47}:
        raise ValueError(f"PRD 用例数与验收范围不一致 {totals}")
    if len(pages) != 288 or len({page["screen_id"] for page in pages}) != 288:
        raise ValueError("页面映射须包含 288 个唯一页面")
    for page in pages:
        page_id = page["screen_id"]
        associated = (page["ui_bdd"] + ";" + page["production_bdd"]).split(";")
        associations = sorted({value for value in associated if value})
        if set(associations) - ids:
            raise ValueError(f"{page_id} 引用未知的用例编号")
        yield {
            "check_id": "S009-PAGE-" + page_id,
            "acceptance_id": ";".join(associations),
            "category": "PAGE",
            "development_task": "S008-" + page["primary_fr"],
            "source": page["source_files"],
            "screens": page_id,
            "given": f'{page["checked_role"]}，前置状态及对象按 {page["route"]}',
            "when": f'访问页面并执行 {page["actions"]}',
            "then": (
                f'核对 {page["visible_elements"]}，按 {page["action_targets"]} '
                "验证跳转和业务消费，保存后刷新回读。"
            ),
            "environment": "SIMULATED",
            "scope": "APPLICABLE",
        }


def main():
    rows = list(cases())
    with TARGET.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    with TARGET.open(newline="") as stream:
        if list(csv.DictReader(stream)) != rows:
            raise ValueError("重新读取用例矩阵时发现字段差异")
    print(dict(Counter(row["category"] for row in rows)))


if __name__ == "__main__":
    main()
