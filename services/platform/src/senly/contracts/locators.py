from unicodedata import normalize

from senly.contracts.models import Locator1, Locator2


def verify_text_locator(normalized_text: str, locator: Locator1, excerpt: str) -> str:
    if normalize("NFC", normalized_text) != normalized_text:
        raise ValueError("引用原文必须使用NFC规范化正文")
    if not 0 <= locator.text_start < locator.text_end <= len(normalized_text):
        raise ValueError("引用码点区间超出原文范围")
    content = normalized_text[locator.text_start : locator.text_end]
    if content != excerpt:
        raise ValueError("引用区间与原文摘录不一致")
    return content


def verify_pdf_locator(locator: Locator2, page_count: int) -> None:
    if not 1 <= locator.page <= page_count:
        raise ValueError("引用页码超出原件范围")
    x0, y0, x1, y1 = (coordinate.root for coordinate in locator.bbox)
    if not 0 <= x0 < x1 <= 1 or not 0 <= y0 < y1 <= 1:
        raise ValueError("PDF引用坐标必须按左上与右下顺序排列")
