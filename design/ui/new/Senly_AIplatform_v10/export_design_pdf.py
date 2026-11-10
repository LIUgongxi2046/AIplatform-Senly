from pathlib import Path
from xml.sax.saxutils import escape

from markdown_it import MarkdownIt
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer


root = Path(__file__).resolve().parent
pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
body = ParagraphStyle("body", fontName="STSong-Light", fontSize=10, leading=17, textColor=colors.HexColor("#18211E"), spaceAfter=9)
heading = ParagraphStyle("heading", parent=body, fontSize=15, leading=22, textColor=colors.HexColor("#075D45"), spaceBefore=12)
tokens = MarkdownIt().parse((root / "design-system.md").read_text())
story = []
for index, token in enumerate(tokens):
    if token.type == "inline":
        style = heading if tokens[index - 1].type == "heading_open" else body
        story.append(Paragraph(escape(token.content), style))
        story.append(Spacer(1, 2 * mm))
document = SimpleDocTemplate(str(root / "design-system.pdf"), pagesize=(210 * mm, 297 * mm), rightMargin=20 * mm, leftMargin=20 * mm, topMargin=18 * mm, bottomMargin=18 * mm, title="Senly HTML 设计规范")
document.build(story)
print(root / "design-system.pdf")
