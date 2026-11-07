import csv
import json
from collections import Counter
from pathlib import Path

from markdown_it import MarkdownIt


root = Path(__file__).resolve().parent
with (root / "page-specs.csv").open(encoding="utf-8", newline="") as stream:
    pages = list(csv.DictReader(stream))
with (root / "core-selection.csv").open(encoding="utf-8", newline="") as stream:
    core = list(csv.DictReader(stream))
by_id = {page["screen_id"]: page for page in pages}
core_by_id = {item["screen_id"]: item for item in core}
assert len(by_id) == len(pages)
assert len(core_by_id) == len(core) == 12
assert set(core_by_id) <= set(by_id)
assert [int(item["order"]) for item in core] == list(range(1, 13))

groups = {
    "01 员工使用与全局入口": ["工作台", "员工工作空间", "应用中心", "全局入口"],
    "02 业务运营与专业服务": ["门店运营", "经营分析", "库存供应链", "药事服务", "客户服务"],
    "03 AI开发与能力管理": ["应用开发", "模型服务", "知识管理", "数据接入", "工具与MCP", "Workflow", "Skills资产"],
    "04 任务运行与管理": ["任务中心", "运行观测", "质量评估", "Token与成本", "组织权限", "终端管理"],
    "05 场景规划与项目交付": ["业务场景"],
    "06 独立助手与移动入口": ["独立桌面助手"],
    "07 账户与系统设置": ["系统入口", "系统设置"],
}
module_groups = {module: name for name, modules in groups.items() for module in modules}
assert set(module_groups) == {page["module"] for page in pages}
assert sum(len(modules) for modules in groups.values()) == len(module_groups)
detail_categories = json.loads((root / "detail-categories.json").read_text(encoding="utf-8"))
detail_ids = {page["screen_id"] for page in pages if page["screen_id"] not in core_by_id and page["level"] != "1"}
assigned_ids = [sid for group in detail_categories for sid in group["screens"]]
assert len(assigned_ids) == len(set(assigned_ids)), "详情分类存在重复页面"
assert set(assigned_ids) == detail_ids, f"详情分类不一致：缺少{sorted(detail_ids - set(assigned_ids))}，额外{sorted(set(assigned_ids) - detail_ids)}"
assert len({group["id"] for group in detail_categories}) == len(detail_categories)
detail_by_id = {sid: group for group in detail_categories for sid in group["screens"]}
for group in detail_categories:
    assert group["representative"] in group["screens"]
batches = json.loads((root / "generation-batches.json").read_text(encoding="utf-8"))
batch_ids = [sid for batch in batches for sid in batch["screens"]]
assert len(batch_ids) == len(set(batch_ids)), "批次中存在重复页面"
assert set(batch_ids) == set(by_id), f"批次覆盖不一致：缺少{sorted(set(by_id) - set(batch_ids))}；额外{sorted(set(batch_ids) - set(by_id))}"
assert [int(batch["batch"]) for batch in batches] == list(range(1, len(batches) + 1))
assert all(6 <= len(batch["screens"]) <= 12 for batch in batches)
batch_by_id = {sid: batch for batch in batches for sid in batch["screens"]}
sequence = {sid: index for index, sid in enumerate(batch_ids, 1)}
for sid in batch_ids:
    parent = by_id[sid]["parent"]
    assert not parent or sequence[parent] < sequence[sid], f"父页面顺序无效：{sid}"
classification = []
for page in pages:
    sid = page["screen_id"]
    page_group = "核心主页面" if sid in core_by_id else "其他模块主页面" if page["level"] == "1" else "详情与操作页面"
    batch = batch_by_id[sid]
    classification.append({"screen_id": sid, "name": page["name"], "category": module_groups[page["module"]], "module": page["module"], "page_group": page_group, "generation_priority": batch["priority"], "batch": batch["batch"], "batch_name": batch["name"], "batch_order": batch["screens"].index(sid) + 1, "global_order": sequence[sid], "core_order": core_by_id[sid]["order"] if sid in core_by_id else "", "level": page["level"], "parent": page["parent"], "prompt_path": f"screens/{sid}.md", "state_prompt_path": f"states/{sid}.md"})
    classification[-1]["detail_category_id"] = detail_by_id[sid]["id"] if sid in detail_by_id else ""
    classification[-1]["detail_category"] = detail_by_id[sid]["name"] if sid in detail_by_id else ""
    assert (root / "screens" / f"{sid}.md").is_file()
    assert (root / "states" / f"{sid}.md").is_file()
with (root / "prompt-classification.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(classification[0]))
    writer.writeheader()
    writer.writerows(classification)

priority_counts = Counter(item["page_group"] for item in classification)
category_counts = Counter(item["category"] for item in classification)
text = ["# 页面提示词分类", "", "分类依据当前206项页面清单。原编号、层级、功能范围及状态提示词继续保留。实际生成顺序以[分批生成清单](分批生成清单.md)中的23批为准；按批次、批内顺序生成。", "", "## 页面分组", "", "| 分组 | 范围 | 数量 | 使用方式 |", "|---|---|---:|---|"]
for priority, usage in [("核心主页面", "安排在第01—02批"), ("其他模块主页面", "与对应业务页面安排在同批，优先于子页面"), ("详情与操作页面", "按父页面依赖及连续业务流程分批生成")]:
    text.append(f"| {priority} | 对应清单中的独立界面 | {priority_counts[priority]} | {usage} |")
text.extend(["", "状态提示词关联所属页面，生成顺序跟随对应页面；状态数量独立于206项页面数量。优先顺序用于设计制图，不改变业务建设优先级。", "", "## 七类页面", "", "| 分类 | 页面数量 | 覆盖模块 |", "|---|---:|---|"])
for group, modules in groups.items():
    text.append(f"| {group} | {category_counts[group]} | {'、'.join(modules)} |")
text.extend(["", "## 核心主页面", "", "选择依据：全产品入口、员工直接操作、主要业务使用、共享能力管理及任务费用管理。11个一级页面和1个二级对话页面组成核心集合。", "", "[打开12个核心页面完整提示词](核心主页面提示词.md)。", "", "| 顺序 | 页面 | 选择依据 | 设计重点 |", "|---|---|---|---|"])
for item in core:
    page = by_id[item["screen_id"]]
    text.append(f"| {item['order']} | [{page['screen_id']} {page['name']}](screens/{page['screen_id']}.md) | {item['selection_reason']} | {item['design_focus']} |")
for group in groups:
    text.extend(["", f"## {group}", "", "| 编号 | 页面 | 模块 | 层级 | 生成顺序 |", "|---|---|---|---:|---|"])
    for item in classification:
        if item["category"] == group:
            text.append(f"| {item['screen_id']} | [{item['name']}]({item['prompt_path']}) | {item['module']} | {item['level']} | {item['generation_priority']} / 第{item['batch']}批 / {item['batch_order']} |")
text.extend(["", "## 详情与操作页面的详细分类", "", "[180个详情与操作页面](详情与操作页面分类.md)按主要操作分为14类；每页只计入一个类别，同时保留业务模块、父页面、层级及状态链接。类别编号只用于查找。", "", "| 类别编号 | 类别 | 数量 |", "|---|---|---:|"])
for group in detail_categories:
    text.append(f"| {group['id']} | {group['name']} | {len(group['screens'])} |")
(root / "页面提示词分类.md").write_text("\n".join(text) + "\n", encoding="utf-8")

details = ["# 详情与操作页面分类", "", "范围：180个详情与操作页面。按用户进入页面后的主要操作分类，每页只计入一个类别；所属业务模块、信息层级及原提示词继续保留。组合功能页面按当前主要操作归类，其他操作仍由原页面提示词描述。类别编号独立于页面编号。生成顺序采用[分批生成清单](分批生成清单.md)；每页已标注优先级、批次和批内顺序。", "", "[全部页面分类](页面提示词分类.md) · [详细分类CSV](detail-classification.csv)", "", "## 分类与代表页面", "", "代表页面用于查看该类布局与操作方式，不替代同类其他页面的业务字段和状态。", "", "| 类别编号 | 分类 | 数量 | 代表页面 | 主要设计内容 |", "|---|---|---:|---|---|"]
for group in detail_categories:
    representative = by_id[group["representative"]]
    details.append(f"| {group['id']} | {group['name']} | {len(group['screens'])} | [{representative['screen_id']} {representative['name']}](screens/{representative['screen_id']}.md) | {group['focus']} |")
detail_rows = []
for group in detail_categories:
    details.extend(["", f"## {group['id']} {group['name']}", "", group["rule"], "", "| 页面编号 | 页面提示词 | 业务模块 | 层级 | 父页面 | 状态提示词 | 生成顺序 |", "|---|---|---|---:|---|---|---|"])
    for sid in sorted(group["screens"], key=sequence.get):
        page = by_id[sid]
        parent = by_id[page["parent"]]
        assert (root / "screens" / f"{parent['screen_id']}.md").is_file()
        batch = batch_by_id[sid]
        details.append(f"| {sid} | [{page['name']}](screens/{sid}.md) | {page['module']} | {page['level']} | [{parent['screen_id']} {parent['name']}](screens/{parent['screen_id']}.md) | [全部状态](states/{sid}.md) | {batch['priority']} / 第{batch['batch']}批 / {batch['screens'].index(sid) + 1} |")
        detail_rows.append({"detail_category_id": group["id"], "detail_category": group["name"], "screen_id": sid, "name": page["name"], "module": page["module"], "level": page["level"], "parent_screen_id": page["parent"], "parent_name": parent["name"], "layout": page["layout"], "primary_action": page["primary_action"], "requirement_refs": page["requirement_refs"], "prompt_path": f"screens/{sid}.md", "state_prompt_path": f"states/{sid}.md", "representative": sid == group["representative"]})
        detail_rows[-1].update({"generation_priority": batch["priority"], "batch": batch["batch"], "batch_order": batch["screens"].index(sid) + 1, "global_order": sequence[sid]})
(root / "详情与操作页面分类.md").write_text("\n".join(details) + "\n", encoding="utf-8")
with (root / "detail-classification.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(detail_rows[0]))
    writer.writeheader()
    writer.writerows(detail_rows)

parser = MarkdownIt("commonmark")
bundle = ["# 核心主页面生图提示词", "", "共12个页面，按表中顺序使用。每项提示词包含完整视觉要求，生成时附同一用户参考图片。保持原设计规范及真实数据要求。当前产物为提示词，图片未生成。", "", "[查看全部页面分类](页面提示词分类.md)。", "", "| 顺序 | 编号 | 页面 | 设计重点 |", "|---|---|---|---|"]
for item in core:
    page = by_id[item["screen_id"]]
    bundle.append(f"| {item['order']} | {page['screen_id']} | {page['name']} | {item['design_focus']} |")
for item in core:
    sid = item["screen_id"]
    page = by_id[sid]
    source = (root / "screens" / f"{sid}.md").read_text(encoding="utf-8")
    parsed = parser.parse(source)
    headings = [(token.map[0], parsed[index + 1].content) for index, token in enumerate(parsed) if token.type == "heading_open"]
    matches = [index for index, (_, title) in enumerate(headings) if title == "独立生图提示词"]
    assert len(matches) == 1
    position = matches[0]
    start = headings[position][0] + 1
    end = headings[position + 1][0] if position + 1 < len(headings) else len(source.splitlines())
    prompt = "\n".join(source.splitlines()[start:end]).strip()
    assert prompt and f"页面编号：{sid}" in prompt
    bundle.extend(["", f"## {item['order']:0>2} · {sid} {page['name']}", "", f"设计重点：{item['design_focus']}。", "", f"[原页面](screens/{sid}.md) · [状态提示词](states/{sid}.md)", "", prompt])
(root / "核心主页面提示词.md").write_text("\n".join(bundle) + "\n", encoding="utf-8")
batch_folder = root / "batches"
batch_folder.mkdir(exist_ok=True)
with (root / "state-design-map.csv").open(encoding="utf-8-sig", newline="") as stream:
    state_records = list(csv.DictReader(stream))
assert {item["screen_id"] for item in state_records} == set(by_id)
assert len({(item["screen_id"], item["state_id"]) for item in state_records}) == len(state_records)
essential_states = {"empty", "validation-error", "confirm", "running", "success", "failure", "unknown", "forbidden", "waiting", "stopped", "auth-failed"}
state_schedule = []
for item in state_records:
    sid = item["screen_id"]
    batch = batch_by_id[sid]
    state_schedule.append({"batch": batch["batch"], "generation_priority": batch["priority"], "round": "S1 关键状态" if item["state_id"] in essential_states else "S2 其余适用状态", "screen_id": sid, "state_id": item["state_id"], "prompt_path": item["artifact_path"], "section": sid + " / " + item["state_id"]})
    assert (root / item["artifact_path"]).is_file()
state_schedule.sort(key=lambda item: (item["batch"], item["round"], sequence[item["screen_id"]], item["state_id"]))
with (root / "state-generation-order.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(state_schedule[0]))
    writer.writeheader()
    writer.writerows(state_schedule)
with (root / "generation-order.csv").open("w", encoding="utf-8-sig", newline="") as stream:
    writer = csv.DictWriter(stream, fieldnames=list(classification[0]))
    writer.writeheader()
    writer.writerows(sorted(classification, key=lambda item: item["global_order"]))
schedule = ["# 分批生成设计稿", "", "当前安排覆盖206个页面，分为23批，每批6—12页。实际生成顺序采用批次编号与批内顺序；P0—P3表示制图顺序中的优先级。业务功能范围、正式上线顺序及权限规则继续按PRD执行。", "", "## 执行方式", "", "1. 第01批从H01开始，使用用户参考图与设计规范生成工作台；检查通过后，将该图作为网页页面的共同视觉参考。Y01建立独立助手面板参考。", "2. 按01—23批依次处理，按每批页面顺序逐张生成。每次使用一个页面的完整提示词，附同一IP参考与对应母版；详情页同时参考已经生成的父页面。", "3. 每批先生成页面主设计稿，再按该批状态清单生成S1关键状态，随后生成S2其余适用状态。每个状态单独输出，状态设计继承本页主设计稿。", "4. 检查字体、边距、导航、IP比例、主操作、字段、返回关系和状态反馈；业务流程检查审批依据、停止入口和未知结果。检查通过后继续下一批，同类组件保持一致。", "5. 文件名使用screen_id-main.png及screen_id-state_id.png。图片生成、人工选择及检查结果由实际产物记录，当前清单仅表示安排。", "", "状态清单完整保留已有2765项提示词。S1与S2是同批中的生成次序；缺少某状态的页面不额外添加该状态。主设计稿数量与状态数量分别统计，提示词内容相同的视觉结果是否复用需按实际稿件核查。", "", "[按顺序排列的页面CSV](generation-order.csv) · [状态生成顺序CSV](state-generation-order.csv)", "", "## 批次安排", "", "| 批次 | 优先级 | 主题与完整提示词 | 主页面数 | S1状态数 | S2状态数 | 依赖的前序批次 |", "|---|---|---|---:|---:|---:|---|"]
batch_summary = []
for batch in batches:
    number = batch["batch"]
    members = set(batch["screens"])
    dependencies = {batch_by_id[by_id[sid]["parent"]]["batch"] for sid in members if by_id[sid]["parent"] and by_id[sid]["parent"] not in members}
    if number != "01":
        dependencies.add("01")
    assert all(int(dependency) < int(number) for dependency in dependencies)
    current_states = [item for item in state_schedule if item["batch"] == number]
    s1 = sum(item["round"].startswith("S1") for item in current_states)
    s2 = len(current_states) - s1
    batch_summary.append({"batch": number, "priority": batch["priority"], "name": batch["name"], "pages": len(members), "S1_states": s1, "S2_states": s2, "dependencies": sorted(dependencies)})
    schedule.append(f"| {number} | {batch['priority']} | [{batch['name']}](batches/batch-{number}.md) | {len(members)} | {s1} | {s2} | {'、'.join(sorted(dependencies)) or '无'} |")
    content = [f"# 第{number}批：{batch['name']}", "", f"优先级：{batch['priority']}；主设计稿：{len(members)}页；S1关键状态：{s1}项；S2其余适用状态：{s2}项。", "", "依赖的前序批次：" + ("、".join(sorted(dependencies)) or "无") + "。同批内按下表顺序生成。", "", "设计检查重点：" + batch["focus"], "", "每次仅使用一个完整提示词，附用户IP参考图及适用母版。页面检查通过后生成对应状态。保持现有简约设计、字段与业务要求。", "", "[返回全部批次](../分批生成清单.md)", "", "| 批内顺序 | 页面 | 父页面 | 原提示词与状态 |", "|---|---|---|---|"]
    for index, sid in enumerate(batch["screens"], 1):
        page = by_id[sid]
        parent = page["parent"]
        parent_label = f"{parent} {by_id[parent]['name']}" if parent else "一级入口"
        content.append(f"| {index} | {sid} {page['name']} | {parent_label} | [页面](../screens/{sid}.md) · [状态](../states/{sid}.md) |")
    for index, sid in enumerate(batch["screens"], 1):
        source = (root / "screens" / f"{sid}.md").read_text(encoding="utf-8")
        parsed = parser.parse(source)
        headings = [(token.map[0], parsed[pos + 1].content) for pos, token in enumerate(parsed) if token.type == "heading_open"]
        positions = [pos for pos, (_, title) in enumerate(headings) if title == "独立生图提示词"]
        assert len(positions) == 1
        pos = positions[0]
        start = headings[pos][0] + 1
        end = headings[pos + 1][0] if pos + 1 < len(headings) else len(source.splitlines())
        prompt = "\n".join(source.splitlines()[start:end]).strip()
        assert f"页面编号：{sid}" in prompt
        content.extend(["", f"## {index:02} · {sid} {by_id[sid]['name']}", "", prompt])
    content.extend(["", "## 本批状态生成顺序", "", "每行引用对应状态文件中的完整独立提示词。按S1、S2及页内列出的状态依次生成。", "", "| 次序 | 页面 | 状态名称 | 提示词 |", "|---|---|---|---|"])
    for round_name in ("S1 关键状态", "S2 其余适用状态"):
        for sid in batch["screens"]:
            names = [item["state_id"] for item in current_states if item["screen_id"] == sid and item["round"] == round_name]
            if names:
                content.append(f"| {round_name} | {sid} {by_id[sid]['name']} | {'、'.join(names)} | [完整状态提示词](../states/{sid}.md) |")
    (batch_folder / f"batch-{number}.md").write_text("\n".join(content) + "\n", encoding="utf-8")
schedule.extend(["", "## 第01批页面", "", "工作台H01 → 员工工作空间W01 → 对话W02 → 独立助手Y01 → 应用中心A01 → 任务中心R01。", "", "[打开第01批完整提示词](batches/batch-01.md)。"])
(root / "分批生成清单.md").write_text("\n".join(schedule) + "\n", encoding="utf-8")
result = {"pages_classified": len(classification), "core_pages": len(core), "categories": dict(category_counts), "priorities": dict(priority_counts), "missing_pages": len(set(by_id) - {item['screen_id'] for item in classification}), "core_prompt_sections": len(core), "missing_references": 0}
result["detail_pages"] = len(detail_rows)
result["detail_categories"] = {group["name"]: len(group["screens"]) for group in detail_categories}
result["detail_missing_pages"] = len(detail_ids - set(assigned_ids))
result["detail_duplicate_pages"] = len(assigned_ids) - len(set(assigned_ids))
result["generation_priorities"] = dict(Counter(item["generation_priority"] for item in classification))
result["batches"] = batch_summary
result["batch_pages"] = len(batch_ids)
result["scheduled_states"] = len(state_schedule)
result["parent_order_valid"] = True
assert result["missing_pages"] == 0
(root / "classification-validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=False, indent=2))
