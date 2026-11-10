#!/usr/bin/env python3
"""Prepare or regenerate the v10 delivery maps from completed v10 reports.

Default mode is read-only: show the planned changes and missing prerequisites.
Do not use --apply until the root agent confirms that all v10 reports are final.
No historical test counts are used as v10 evidence. The frozen v9 CSV files are
used only to preserve the 288 page identities and 588 existing asset relations.

Only these files can be written:
  route-design-map.csv, screen-design-map.csv, page-asset-map.csv,
  page-coverage-v10.csv, revision-feedback-v10.csv.

Browser visual, real audio, native applications and external services are not
validated by this script. Every generated visual_verification is NOT_RUN.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "baseline-evidence" / "v9"
OUTPUTS = (
    "route-design-map.csv", "screen-design-map.csv", "page-asset-map.csv",
    "page-coverage-v10.csv", "revision-feedback-v10.csv",
)
COMMON_EVIDENCE = (
    "tests/v10-surface-audit.json",
    "tests/navigation-v10-results.json", "tests/navigation-v10-coverage.json",
    "tests/layout-v10-results.json", "tests/layout-v10-coverage.json",
)
SPECIAL_REPORTS = {
    "tools": "tests/tools-routing-v10-results.json",
    "evaluation": "tests/evaluation-routing-v10-results.json",
    "heysenly": "tests/heysenly-v10-results.json",
    "content": "tests/content-integrity-v10-results.json",
}
REQUIRED_REPORTS = COMMON_EVIDENCE + tuple(SPECIAL_REPORTS.values())
IMMUTABLE_MAP_FIELDS = (
    "screen_id", "name", "requirement_refs", "source_type", "presentation",
    "status", "source_id", "artifact_path", "artifact_fragment",
)
TOOLS_PAGES = {"T01", "T02", "T03", "T04", "T05", "T06", "T09", "T10", "T11", "T12", "T13", "T14"}
EVALUATION_PAGES = {f"J{i:02}" for i in range(1, 9)}
HEY_SCENE_PAGES = {"Y16", "Y19"}
WORKSPACE_PAGES = {"H01", "W01", "W06", "W12", "W10"}

# Confirmed delivery: the installer itself has no verified release yet. The
# available download is the installation guide, not a fabricated executable.
CLIENT_DELIVERY = {
    "result": "HeySenly首页增加客户端下载入口，打开Windows/macOS设备选择面板；当前安装包待发布，不生成虚假安装包链接，可下载Markdown安装说明。",
    "sources": ["heysenly-v3.js", "heysenly-v3.css"],
    "evidence": ["tests/heysenly-v10-results.json"],
    "limitation": "Node/jsdom核对客户端入口、设备选择、待发布状态及说明文件导出；安装包尚未发布，真实安装包下载/安装/浏览器视觉 NOT_RUN。",
}

TOOLS_NOTES = {
    "T01": "目录搜索、分类和状态范围保留；15个原工具按已登记协议进入各自定义、约束和文档，不新增虚构REST接口。",
    "T02": "工具定义拒绝显式空或未知tool；Schema、操作标识和文档入口绑定同一工具，保留原始已发布契约。",
    "T03": "权限与约束页保留工具身份、原Scope与资源范围；文档入口和返回来源不串工具。",
    "T04": "验证用例页的文档入口保留当前工具和来源，技术工具的请求标识与Scope不被文字清理改写。",
    "T05": "旧接口文档路由按明确tool解析唯一已登记API；空、未知、矛盾或无REST登记对象明确不可用，不降为全接口目录。",
    "T06": "REST调试页头与二级接口文档入口指向同一工具API，修复经营指标与库存工具的裸T05跳转，返回恢复原调试对象。",
    "T09": "MCP调试只提供已登记操作与原Schema，相关REST文档保留工具绑定；未登记能力不借用其他工具。",
    "T10": "接口版本页保留明确API、工具来源与文档环境；旧tool别名按唯一绑定解析，无对应接口时明确不可用。",
    "T11": "接口中心沿用12个项目运行API与8个工具REST API的原登记，不为非REST工具添加虚构接口。",
    "T12": "接口详情的名称、方法、路径、Scope与版本保持同一API，跨栏目保留环境及原工具返回来源。",
    "T13": "接口文档与当前工具的API、方法、路径、输入字段、示例和导出保持一致；拒绝tool/API冲突，保留技术标识原文。",
    "T14": "访问授权保留当前API与筛选环境，申请默认继承明确选择的合法环境；开发提交为待审批，不能自行批准。",
}
EVALUATION_NOTES = {
    "J01": "区分测试与评估中心和项目工作区两种来源，选择明确项目后进入同一项目的评估栏目。",
    "J02": "样本集、版本与历史快照按项目绑定，历史快照只读；缺少可用知识来源时保留空样本与准备入口，不借用其他项目。",
    "J03": "评估运行固定当前项目、样本集版本和评分规则版本，执行结果形成独立实验记录；无样本或缺少旧规则正文时提供明确恢复入口。",
    "J04": "评估报告按明确项目与实验显示样本结果和证据，拒绝不存在或跨项目的实验引用。",
    "J05": "实验比较恢复URL指定的baseline与candidate，并核对两侧实验的项目与快照范围。",
    "J06": "评分规则及版本按项目管理，完整历史快照只读；旧实验仅记录版本与指纹时如实保留，不补造历史规则正文。",
    "J07": "人工复核保留明确sample与experiment，并恢复URL中的筛选和页码，不静默回落其他样本。",
    "J08": "已绑定的线上反馈、来源Run和评估样本沿同一项目关联；未绑定作业保留自身来源和项目选择入口，不借用其他项目或改写原Run费用。",
}
HEY_SCENE_NOTES = {
    "Y16": "WPS场景采用蓝色应用框架，保留原IP、文档内容、框选提示与右侧助手交互。",
    "Y19": "税务场景使用Chrome风格浏览器框架，包含内部页签、历史导航、申报表单、核验、预览、草稿保存、底稿历史、提交确认与待缴款窗口；不宣称真实申报执行。",
}
COVERAGE_FIELDS = (
    "screen_id", "name", "module", "checked_role", "heading", "status",
    "text_characters", "table_rows", "populated_controls", "interactive_controls",
    "role_page_states", "visual_verification", "notes", "checked_roles",
    "object_families", "observed_return_targets", "parameterized_states",
    "internal_anchor_relations", "spacing_surfaces", "spacing_containers",
    "spacing_boundaries", "feedback_refs", "implementation_sources", "verification_evidence",
)
FEEDBACK_FIELDS = ("反馈编号", "角色", "问题", "调整结果", "页面入口", "实现来源", "验证专项", "验收证据", "验证范围与限制")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def read_json(name: str) -> dict:
    with (ROOT / name).open(encoding="utf-8") as stream:
        return json.load(stream)


def static_inputs() -> tuple[dict, list[str]]:
    inputs = {}
    for name in OUTPUTS[:3]:
        inputs[name] = read_csv(BASELINE / name)
        current_fields, current_rows = read_csv(ROOT / name)
        fields, original_rows = inputs[name]
        require(current_fields == fields, f"Changed CSV columns: {name}")
        require(len(current_rows) == len(original_rows), f"Changed CSV length: {name}")
        if name == "page-asset-map.csv":
            require(len(original_rows) == 588, "Expected 588 existing asset relations")
            require([(r["screen_id"], r["asset_id"]) for r in current_rows] == [(r["screen_id"], r["asset_id"]) for r in original_rows], "Asset relation identity or order changed")
            require(all(a["usage"] == b["usage"] for a, b in zip(current_rows, original_rows) if a["screen_id"] not in HEY_SCENE_PAGES), "Unrelated asset usage changed")
        else:
            require(len(original_rows) == 288, f"Expected 288 pages in {name}")
            for current, original in zip(current_rows, original_rows):
                require(all(current[k] == original[k] for k in IMMUTABLE_MAP_FIELDS), f"Page identity/source/status/path changed: {name} {original['screen_id']}")
    route = inputs["route-design-map.csv"][1]
    screen = inputs["screen-design-map.csv"][1]
    ids = [row["screen_id"] for row in route]
    require(len(set(ids)) == 288, "Duplicate page identities")
    require([r["screen_id"] for r in screen] == ids, "Route/screen map order mismatch")
    return inputs, ids


def suite_counts(report: dict, name: str) -> tuple[int, int]:
    summary = report.get("summary", report)
    passed, failed = summary.get("passed"), summary.get("failed")
    require(type(passed) is int and passed > 0, f"Missing completed pass count: {name}")
    require(type(failed) is int and failed == 0, f"Report has failures: {name}")
    for key in ("errors", "uncaught", "scriptErrors", "surfaceFailures", "spacingIssues"):
        require(not report.get(key) and not summary.get(key), f"Report has {key}: {name}")
    require(str(report.get("status", "")).lower() not in {"failed", "fail"}, f"Report is failed: {name}")
    return passed, failed


def reports_ready(ids: list[str]) -> dict:
    require(CLIENT_DELIVERY is not None, "Desktop-client delivery behavior is not yet confirmed by root")
    for key in ("result", "sources", "evidence", "limitation"):
        require(bool(CLIENT_DELIVERY.get(key)), "Incomplete client delivery specification: " + key)
    paths = list(dict.fromkeys([*REQUIRED_REPORTS, *CLIENT_DELIVERY["evidence"]]))
    missing = [name for name in paths if not (ROOT / name).is_file()]
    require(not missing, "Missing completed v10 evidence: " + "; ".join(missing))
    reports = {name: read_json(name) for name in paths if name.endswith(".json")}
    for name in (COMMON_EVIDENCE[1], COMMON_EVIDENCE[3], *SPECIAL_REPORTS.values()):
        suite_counts(reports[name], name)
    require(reports[COMMON_EVIDENCE[1]].get("suite") == "navigation-v10", "Navigation report is not v10")
    require(reports[COMMON_EVIDENCE[3]].get("suite") == "layout-v10", "Layout report is not v10")
    require(reports[SPECIAL_REPORTS["tools"]].get("mode") == "v10-verification", "Tool report is not v10 verification")
    require(reports[SPECIAL_REPORTS["heysenly"]].get("suite") == "heysenly-v10", "HeySenly report is not v10")
    require(any("客户端" in row.get("name", "") for row in reports[SPECIAL_REPORTS["heysenly"]].get("results", [])), "HeySenly report predates the desktop-client checks")
    require(reports[SPECIAL_REPORTS["content"]].get("suite") == "content-integrity-v10", "Technical content report is not v10")
    surface = reports[COMMON_EVIDENCE[0]]
    require("V10" in surface.get("type", ""), "Surface report is not v10")
    require(surface.get("routes") == 288, "Surface audit has incomplete catalog")
    for key in ("failedRoutes", "markers", "missingAssets", "missingLinks", "launcherIssues", "technicalNotes", "uncaught"):
        require(not surface.get(key), "Surface audit has " + key)
    for name, rows in (("surface", surface.get("results", [])), ("surface metadata", surface.get("metadata", [])), ("navigation pages", reports[COMMON_EVIDENCE[2]].get("pages", [])), ("layout pages", reports[COMMON_EVIDENCE[4]].get("pages", []))):
        require([row["id"] for row in rows] == ids, f"{name} must preserve all 288 original page IDs and order")
        require(all(row.get("status", "PASS") == "PASS" for row in rows), f"{name} has non-PASS entries")
    navigation, layout = reports[COMMON_EVIDENCE[2]], reports[COMMON_EVIDENCE[4]]
    require(all(row.get("status") == "PASS" for row in navigation["surface"]), "Role page states include failures")
    require(set(row["id"] for row in navigation["surface"]) == set(ids), "Role coverage omits registered pages")
    require(reports[COMMON_EVIDENCE[1]]["rolePageStates"] == len(navigation["surface"]), "Navigation state count mismatch")
    require(reports[COMMON_EVIDENCE[1]]["anchorRelations"] == len(navigation["edges"]), "Navigation edge count mismatch")
    require(reports[COMMON_EVIDENCE[1]]["targetedStates"] == len(navigation["journeys"]), "Targeted navigation state count mismatch")
    require(reports[COMMON_EVIDENCE[3]]["surfaceInstances"] == sum(row["surfaces"] for row in layout["pages"]), "Layout surface count mismatch")
    require(reports[COMMON_EVIDENCE[3]]["boundaryChecks"] == len(layout["boundaries"]), "Layout boundary count mismatch")
    return reports


def unique(items) -> list:
    return list(dict.fromkeys(items))


def page_plan(screen_id: str) -> tuple[str, list[str], list[str], list[str]]:
    sources = ["navigation-v7.js", "navigation-v7.css", "layout-v9.css"]
    evidence = list(COMMON_EVIDENCE)
    feedback = []
    if screen_id in TOOLS_PAGES:
        note = TOOLS_NOTES[screen_id]
        sources += ["developer-experience-v7.js", "capability-scenarios-v4.js", "tools-studio.js", "studio.js", "experience-v3.js"]
        evidence += [SPECIAL_REPORTS["tools"], SPECIAL_REPORTS["content"]]
        feedback.append("1")
    elif screen_id in EVALUATION_PAGES:
        note = EVALUATION_NOTES[screen_id]
        sources += ["developer-experience-v7.js", "developer-experience-v7.css", "knowledge-contracts.js", "capability-scenarios-v4.js"]
        evidence.append(SPECIAL_REPORTS["evaluation"])
        feedback.append("2")
    elif screen_id in HEY_SCENE_PAGES:
        note = HEY_SCENE_NOTES[screen_id]
        sources += ["heysenly-v3.js", "heysenly-v3.css"]
        evidence.append(SPECIAL_REPORTS["heysenly"])
        feedback.append("3")
    elif screen_id == "Y01":
        require(CLIENT_DELIVERY is not None, "Client description is pending")
        note = CLIENT_DELIVERY["result"]
        sources += CLIENT_DELIVERY["sources"]
        evidence += CLIENT_DELIVERY["evidence"]
        feedback.append("4")
    else:
        note = "沿用既有业务内容、对象身份及角色范围；本轮重新核对注册路由、内部目标、内容和间距规则。"
    if screen_id in WORKSPACE_PAGES:
        sources += ["workspace-shell-v9.js", "workspace-shell-v9.css"]
    return "第十稿：" + note + " 仅有DOM/状态/CSSOM证据；浏览器视觉 NOT_RUN。", unique(sources), unique(evidence), feedback


def build_outputs(inputs: dict, ids: list[str], reports: dict) -> dict[str, tuple[list[str], list[dict]]]:
    nav = reports[COMMON_EVIDENCE[2]]
    surface = {row["id"]: row for row in reports[COMMON_EVIDENCE[0]]["results"]}
    metadata = {row["id"]: row for row in reports[COMMON_EVIDENCE[0]]["metadata"]}
    layout = {row["id"]: row for row in reports[COMMON_EVIDENCE[4]]["pages"]}
    roles, edges, journeys = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in nav["surface"]:
        roles[row["id"]].append(row)
    for row in nav["edges"]:
        edges[row["from"]].append(row)
    for row in nav["journeys"]:
        journeys[row["href"].lstrip("#").split("?", 1)[0]].append(row)
    result = {}
    for name in OUTPUTS[:2]:
        fields, rows = inputs[name]
        updated = []
        for original in rows:
            row = dict(original)
            screen_id = row["screen_id"]
            note, sources, evidence, _ = page_plan(screen_id)
            for source in sources:
                require((ROOT / source).is_file(), f"Missing implementation source for {screen_id}: {source}")
            # Retain earlier design decisions, replace the prior revision's
            # verification narrative rather than relabel its counts as v10.
            base_note = row["notes"].split(" 第九稿：", 1)[0].split(" 第十稿：", 1)[0]
            row["notes"] = base_note + " " + note
            page_layout = layout[screen_id]
            row["verification_scope"] = (
                f"v10 Node/jsdom：本页{len(roles[screen_id])}个角色状态与注册路由检查；"
                f"CSSOM：{page_layout['surfaces']}个表面、{page_layout['boundaries']}处相邻边界；"
                f"本轮记录{len(journeys[screen_id])}条专项导航访问；证据：" + ";".join(evidence)
                + "；浏览器视觉 NOT_RUN（无浏览器几何、截图或像素验证）"
            )
            require(all(row[k] == original[k] for k in IMMUTABLE_MAP_FIELDS), "Immutable map field changed")
            updated.append(row)
        result[name] = (fields, updated)
    asset_fields, assets = inputs["page-asset-map.csv"]
    asset_rows = [dict(row) for row in assets]
    usages = {
        "Y16": "保留原IP头像；WPS蓝色界面框选区域旁的鼠标指引与右侧助手身份头像",
        "Y19": "保留原IP头像；Chrome风格税务填报界面中的框选鼠标指引与右侧助手身份头像",
    }
    for row in asset_rows:
        if row["asset_id"] == "ip-head" and row["screen_id"] in usages:
            row["usage"] = usages[row["screen_id"]]
    require(len(asset_rows) == 588, "Asset relation count changed")
    result["page-asset-map.csv"] = (asset_fields, asset_rows)
    names = {row["screen_id"]: row["name"] for row in inputs["route-design-map.csv"][1]}
    coverage = []
    for screen_id in ids:
        observed, page_layout, role_rows = surface[screen_id], layout[screen_id], roles[screen_id]
        note, sources, evidence, refs = page_plan(screen_id)
        coverage.append(dict(zip(COVERAGE_FIELDS, [
            screen_id, names[screen_id], metadata[screen_id].get("module", ""), observed["workbench"], observed["heading"], observed["status"],
            observed["characters"], observed["tableRows"], observed["populatedControls"], observed["interactiveControls"], len(role_rows), "NOT_RUN", note,
            ";".join(unique(row["role"] for row in role_rows)), ";".join(unique(row["objectFamily"] for row in role_rows if row.get("objectFamily"))),
            ";".join(row["role"] + ":" + (row.get("back") or "无返回") for row in role_rows), len(journeys[screen_id]), len(edges[screen_id]),
            page_layout["surfaces"], page_layout["containers"], page_layout["boundaries"], ";".join(refs), ";".join(sources), ";".join(evidence),
        ])))
    result["page-coverage-v10.csv"] = (list(COVERAGE_FIELDS), coverage)
    counts = {key: suite_counts(reports[name], name)[0] for key, name in SPECIAL_REPORTS.items()}
    feedback_rows = [
        ["1", "开发角色；具备接口管理范围的管理角色", "工具与MCP中的查询经营指标等工具进入接口文档时路由错误", "统一工具各栏目中的文档入口，绑定原登记API并保留环境和来源；拒绝空、未知和矛盾对象，原技术标识与已发布契约保持。", "T01–T06；T09–T14", "developer-experience-v7.js；navigation-v7.js；studio.js；experience-v3.js", f"tools-routing-v10：{counts['tools']}/{counts['tools']}；content-integrity-v10：{counts['content']}/{counts['content']}", SPECIAL_REPORTS["tools"] + "；" + SPECIAL_REPORTS["content"], "实际DOM点击、返回、环境、授权、Schema、示例和导出一致；只核对已登记REST接口。浏览器视觉/真实服务 NOT_RUN。"],
        ["2", "开发角色；具备项目评估范围的管理角色", "测试与评估模块页面与项目、样本和实验的下钻关联不完整", "按中心与项目两种来源组织J01–J08，样本集、评分规则、实验、比较和人工复核使用明确项目与版本；异常参数不借用旧对象，缺少可用来源时保留空样本及准备入口，未绑定反馈保留原Run。", "J01–J08；D02?project=inventory", "developer-experience-v7.js；developer-experience-v7.css；navigation-v7.js；knowledge-contracts.js；capability-scenarios-v4.js", f"evaluation-routing-v10：{counts['evaluation']}/{counts['evaluation']}", SPECIAL_REPORTS["evaluation"] + "；" + COMMON_EVIDENCE[1], "Node/jsdom中的项目、版本、样本、实验和来源路由验证；历史运行及费用按专项记录核对。浏览器视觉/真实模型服务 NOT_RUN。"],
        ["3", "HeySenly使用者", "WPS场景改为蓝色，税务场景呈现Chrome浏览器中的真实应用层级", "WPS使用蓝色应用框架；税务界面补充Chrome风格页签与导航、申报表单、核验、预览、保存、底稿历史、提交确认和待缴款窗口。原IP及右侧助手保留。", "Y16；Y19", "heysenly-v3.js；heysenly-v3.css", f"heysenly-v10：{counts['heysenly']}/{counts['heysenly']}", SPECIAL_REPORTS["heysenly"], "验证可见DOM控件、内部导航与状态、源数据和CSSOM；浏览器视觉/真实语音/原生应用/外部申报 NOT_RUN。"],
        ["4", "HeySenly使用者", "HeySenly页面补充桌面客户端下载按钮", CLIENT_DELIVERY["result"], "Y01", "；".join(CLIENT_DELIVERY["sources"]), f"heysenly-v10：{counts['heysenly']}/{counts['heysenly']}（含客户端入口）", "；".join(CLIENT_DELIVERY["evidence"]), CLIENT_DELIVERY["limitation"]],
    ]
    result["revision-feedback-v10.csv"] = (list(FEEDBACK_FIELDS), [dict(zip(FEEDBACK_FIELDS, row)) for row in feedback_rows])
    require([r["screen_id"] for r in coverage] == ids, "Coverage page order changed")
    require(all(r["visual_verification"] == "NOT_RUN" for r in coverage), "Visual verification must remain NOT_RUN")
    require(set(result) == set(OUTPUTS), "Unexpected output file")
    return result


def write_outputs(outputs: dict) -> None:
    rendered = {}
    for name, (fields, rows) in outputs.items():
        buf = io.StringIO(newline="")
        writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
        rendered[name] = buf.getvalue()
    for name, text in rendered.items():
        destination = ROOT / name
        temporary = destination.with_name(destination.name + ".v10tmp")
        temporary.write_text(text, encoding="utf-8", newline="")
        os.replace(temporary, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Generate all five CSVs after final reports and desktop-client behavior have been confirmed")
    args = parser.parse_args()
    inputs, ids = static_inputs()
    if not args.apply:
        print(json.dumps({"mode": "PREPARED_ONLY_NO_WRITES", "protectedPages": len(ids), "protectedAssetRelations": len(inputs['page-asset-map.csv'][1]), "plannedFeedback": ["1 工具/API关联", "2 J01–J08评估全链路", "3 HeySenly WPS蓝色/Chrome税务", "4 HeySenly客户端入口与安装说明，安装包待发布"], "outputs": OUTPUTS, "requiredReports": [{"path": name, "present": (ROOT / name).is_file()} for name in REQUIRED_REPORTS], "desktopClientSpecification": "CONFIRMED" if CLIENT_DELIVERY else "PENDING", "browserVisual": "NOT_RUN", "nextStep": "Wait for root confirmation that all reports and desktop-client behavior are final; then use --apply."}, ensure_ascii=False, indent=2))
        return
    reports = reports_ready(ids)
    outputs = build_outputs(inputs, ids, reports)
    write_outputs(outputs)
    # Read back the protected fields and relation identities after writing.
    static_inputs()
    print(json.dumps({"mode": "GENERATED", "pages": len(ids), "assetRelations": 588, "feedbackRows": 4, "outputs": list(outputs), "browserVisual": "NOT_RUN"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
