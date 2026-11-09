import csv
import json
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from markdown_it import MarkdownIt
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


root = Path(__file__).resolve().parent
with (root / "page-specs.csv").open(encoding="utf-8", newline="") as stream:
    pages = list(csv.DictReader(stream))
assert pages and all(None not in row and all(v is not None for v in row.values()) for row in pages)
by_id = {row["screen_id"]: row for row in pages}
assert len(by_id) == len(pages)
requirements = {f"FR{i:02}" for i in range(1, 40)}
covered = set()
for row in pages:
    covered.update(row["requirement_refs"].split(";"))
    level = int(row["level"])
    assert 1 <= level <= 9
    assert (not row["parent"] and level == 1) or (row["parent"] in by_id and int(by_id[row["parent"]]["level"]) + 1 == level)
assert requirements == covered
states = json.loads((root / "state-specs.json").read_text())
tokens = json.loads((root / "tokens.json").read_text())
(root / "screens").mkdir(exist_ok=True)
(root / "states").mkdir(exist_ok=True)

base = """生成一张大药业 AI 企业工作界面的高保真 UI 设计图。使用中文，1440×1000，正视平面界面，文字清晰。遵循 Codex 类简约工作界面：白色主区域，#F7F8F8侧栏，#08704F主操作，#18211E主要文字，#5D6963次要文字，#DDE3DF分隔线；侧栏232px、顶栏56px、页面边距32px、区块间距24px。中文PingFang SC，标题24/32、正文14/22、辅助12/18；按钮和输入高36px，表格行48px；圆角8px，卡片12px；仅浮层使用轻量阴影。按当前角色显示获准导航。顶栏显示组织选择、全局搜索、通知和账户。详情显示返回按钮与对象名称，不使用连续面包屑。应用与请求编号置于可展开记录信息区。只显示必要字段、状态、操作、单位及业务依据；不显示欢迎口号、介绍性副标题、重复标题、装饰性说明、渐变背景、玻璃卡片、立体图表、Emoji。用户参考图中的IP固定白色卷发、绿色眼睛、叶片红果和白绿服装，仅欢迎或首次指导按规定尺寸出现；其他页面仅保留28px品牌头像。需要角色时必须附上同一参考图片，不自行改造角色。真实业务内容仅来自随任务提供的授权资料；没有资料时使用明确的空记录、未配置或待核对状态，不编造员工、金额、药品、图表曲线、完成率及审批结果。单次输出一个页面，禁止拼接多个页面。"""

layouts = {
    "overview": "采用工作总览布局，指标为紧凑文字组，下方待办列表与运行状态；图表仅在有真实输入时展示。",
    "list": "采用标题与工具栏、必要筛选、全宽列表；字段作为列标题，行操作位于右侧，不增加重复卡片。",
    "detail": "采用对象标题、状态、必要操作及纵向信息区；关联记录可直接访问，低频技术信息折叠。",
    "form": "采用最大720px宽单列表单，字段标签在上方，相关字段分组，底部固定保存区但不遮挡内容。",
    "editor": "采用主编辑区域与右侧320px属性区；必要版本及验证操作在顶部，窄屏属性区改为抽屉。",
    "conversation": "采用会话列表与最大800px宽对话正文，底部输入区域固定，引用可展开，保持结果可读。",
    "review": "采用左侧原文或依据、右侧核查字段与决定的双栏布局；两栏分别滚动，底部操作固定。",
    "trace": "采用步骤时间线与选中步骤详情，展示可观察事件及证据；不生成模型内部思考内容。",
    "report": "采用筛选与统计口径、真实结果、证据列表；数值显示单位、时区、分母与数据时点。",
    "dialog": "采用当前父页面上的单层480至640px确认弹窗，背景轻度遮罩，明确对象与业务影响。",
    "desktop": "在1440×1000画布中呈现420×720独立助手面板，无中台侧栏；当前员工、任务、模式和采集状态清晰，停止操作始终可达。背景只显示中性桌面，不虚构业务软件内容。",
    "system": "采用居中系统入口，最大480px宽内容，必要品牌与认证或恢复操作，不显示产品宣传。"
}

mapping = []
state_rows = []
index = ["# 全部功能页面生图提示词", "", "每个页面文件包含完整独立提示词；状态文件包含该页各适用状态的完整独立提示词。使用时附上用户参考图片；所需真实业务数据缺失时保持对应空状态。页面层级为设计信息结构，尚无前端运行路由。", ""]
bundle = ["# 全部页面独立生图提示词", ""]
for row in pages:
    sid = row["screen_id"]
    parent = by_id[row["parent"]]["name"] if row["parent"] else "当前一级入口"
    profile = row["profile"]
    assert profile in {"read", "edit", "write", "run", "auth"}
    prompt = base + "\n\n" + f"页面编号：{sid}。页面标题：{row['name']}。当前模块：{row['module']}。角色：{row['role']}。信息层级：第{row['level']}级。返回目标：{parent}。" + layouts[row["layout"]] + f"\n必须呈现：{row['content']}。主操作：{row['primary_action']}。其余操作依据字段需要使用次按钮或文字操作。"
    if sid in {"Y14", "Y15"}:
        prompt += "\n本页面输出尺寸覆盖全局桌面尺寸，使用390×844移动画面，页面边距16px，触控区域至少44px，无桌面侧栏和悬浮桌面控制按钮。"
    if sid == "H01":
        prompt += "\n本页为视觉母版，IP位于标题区右侧96×96，四项指标与参考图字段一致，正文优先呈现本人待办。"
    body = f"# {sid} {row['name']}\n\n来源：PRD {row['requirement_refs']}；页面组织为交互推导。第{row['level']}级；父页面：{row['parent'] or '无'}。产物：提示词已编写；图片未生成。\n\n## 独立生图提示词\n\n{prompt}\n\n## 交互与状态\n\n入口：{parent}的关联对象或当前模块导航。退出返回原筛选与滚动位置。{row['primary_action']}需要当前角色权限与必要字段完整；涉及原业务系统的动作保持原审批及唯一请求。\n\n状态提示词见 [对应状态](../states/{sid}.md)。\n"
    (root / "screens" / f"{sid}.md").write_text(body)
    selected = dict(states["common"])
    if row["layout"] not in {"list", "report", "overview"}:
        selected.pop("no-match")
    if row["layout"] in {"dialog", "system"}:
        for key in ("empty", "partial", "stale"):
            selected.pop(key)
    if profile != "read":
        selected.update(states[profile])
    if profile == "write":
        selected.update(states["edit"])
    state_body = [f"# {sid} {row['name']}：适用状态", "", "每个状态独立生成一张图片。以下内容均为设计指令，未声称存在对应运行结果。", ""]
    for state, instruction in selected.items():
        state_body.extend([f"## {sid} / {state}", "", prompt + "\n\n本次指定状态：" + state + "。" + instruction, ""])
        state_rows.append({"screen_id": sid, "state_id": state, "artifact_path": f"states/{sid}.md", "status": "CREATED", "artifact_kind": "PROMPT"})
    omitted = set(states["common"]) - set(selected)
    if omitted:
        state_body.extend(["## 不适用状态", "", "本页采用" + row["layout"] + "结构，不适用列表筛选或数据结果状态：" + "、".join(sorted(omitted)) + "。业务操作状态按对应状态族完整提供。", ""])
    (root / "states" / f"{sid}.md").write_text("\n".join(state_body))
    mapping.append({"source_id": "USER_REFERENCE" if sid == "H01" else "PRD", "screen_id": sid, "name": row["name"], "source_type": "EXPLICIT" if sid == "H01" else "INFERRED", "requirement_refs": row["requirement_refs"], "status": "CREATED", "required_states": ";".join(selected), "artifact_path": f"screens/{sid}.md", "parent_screen_id": row["parent"], "level": row["level"], "artifact_kind": "PROMPT", "image_status": "NOT_RUN"})
    index.append(f"- {sid}｜第{row['level']}级｜{row['module']}｜[{row['name']}](screens/{sid}.md)｜[状态](states/{sid}.md)")
    bundle.extend([f"## {sid} · 第{row['level']}级 · {row['name']}", "", prompt, ""])

def write_csv(name, rows):
    with (root / name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


write_csv("screen-design-map.csv", mapping)
write_csv("state-design-map.csv", state_rows)
write_csv("requirement-coverage.csv", [{"requirement_id": fr, "screen_ids": ";".join(row["screen_id"] for row in pages if fr in row["requirement_refs"].split(";")), "source": "../PRD.md", "coverage_kind": "PROMPT_DESIGN"} for fr in sorted(requirements)])
(root / "全部页面提示词索引.md").write_text("\n".join(index) + "\n")
(root / "全部页面独立提示词.md").write_text("\n".join(bundle).rstrip() + "\n")
counts = dict(sorted(Counter(int(row["level"]) for row in pages).items()))
result = {"pages": len(pages), "levels": counts, "requirements": len(covered), "missing_requirements": sorted(requirements - covered), "state_prompts": len(state_rows), "invalid_parents": 0, "duplicate_ids": 0, "generated_images": 0, "visual_verified": False, "runtime_verified": False}
with (root / "flow-coverage.csv").open(encoding="utf-8", newline="") as stream:
    flows = list(csv.DictReader(stream))
assert {row["workflow"] for row in flows} == {f"WF{i:02}" for i in range(1, 21)}
for row in flows:
    assert set(row["screen_path"].split(";")) <= set(by_id)
    assert set(row["requirement_refs"].split(";")) <= requirements
result["workflows"] = len(flows)
assert set(counts) == set(range(1, 10))
for row in mapping + state_rows:
    assert (root / row["artifact_path"]).is_file()

# PDF 使用成熟 Markdown 解析器读取规范，避免自行解析格式。
pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
style = ParagraphStyle("ChineseBody", fontName="STSong-Light", fontSize=10, leading=16, spaceAfter=6, wordWrap="CJK", alignment=TA_LEFT, textColor=colors.HexColor("#18211E"))
heading = ParagraphStyle("ChineseHeading", parent=style, fontSize=16, leading=23, spaceBefore=12, spaceAfter=10, textColor=colors.HexColor("#075D45"))
parser = MarkdownIt("commonmark").enable("table")
parsed = parser.parse((root / "design-system.md").read_text())
flow = []
in_heading = False
table_rows = None
table_row = None
for token in parsed:
    if token.type == "table_open":
        table_rows = []
    elif token.type == "tr_open":
        table_row = []
    elif token.type == "tr_close":
        table_rows.append(table_row)
    elif token.type == "table_close":
        table = Table(table_rows, colWidths=[85, 180, 234.28], repeatRows=1, hAlign="LEFT")
        table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E4F1EB")), ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#DDE3DF")), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
        flow.extend([table, Spacer(1, 12)])
        table_rows = None
    elif token.type == "heading_open":
        in_heading = True
    elif token.type == "heading_close":
        in_heading = False
    elif token.type == "inline" and token.content:
        paragraph = Paragraph(escape(token.content), heading if in_heading else style)
        if table_rows is not None:
            table_row.append(paragraph)
        else:
            flow.append(paragraph)
pdf_path = root / "设计规范.pdf"
SimpleDocTemplate(str(pdf_path), pagesize=(595.28, 841.89), leftMargin=48, rightMargin=48, topMargin=42, bottomMargin=42, title="大药业 AI 设计规范", author="大药业 AI").build(flow)
pdf = PdfReader(pdf_path)
assert len(pdf.pages) > 0
pdf_text = "\n".join(page.extract_text() for page in pdf.pages)
assert "大药业" in pdf_text and "资产与导出" in pdf_text
result["pdf_pages"] = len(pdf.pages)
(root / "validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(result, ensure_ascii=False, indent=2))
