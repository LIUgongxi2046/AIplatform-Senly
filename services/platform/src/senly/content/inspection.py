from collections.abc import Callable, Mapping
from typing import BinaryIO

import magic
from markdown_it import MarkdownIt
from pypdf import PdfReader

from .errors import ContentFailure

type FormatInspector = Callable[[BinaryIO, str, int], None]


def inspect_markdown(content: BinaryIO, detected_media_type: str, max_pages: int) -> None:
    if detected_media_type != "text/plain" or max_pages <= 0:
        raise ContentFailure(422, "CONTENT_MEDIA_MISMATCH", "文件媒体类型与内容不一致")
    MarkdownIt().parse(content.read().decode("utf-8"))


def inspect_text(content: BinaryIO, detected_media_type: str, max_pages: int) -> None:
    if detected_media_type != "text/plain" or max_pages <= 0:
        raise ContentFailure(422, "CONTENT_MEDIA_MISMATCH", "文件媒体类型与内容不一致")
    content.read().decode("utf-8")


def inspect_pdf(content: BinaryIO, detected_media_type: str, max_pages: int) -> None:
    if detected_media_type != "application/pdf" or max_pages <= 0:
        raise ContentFailure(422, "CONTENT_MEDIA_MISMATCH", "文件媒体类型与内容不一致")
    document = PdfReader(content, strict=True)
    if document.is_encrypted:
        raise ContentFailure(422, "CONTENT_ENCRYPTED", "加密文件不能进入当前处理流程")
    if len(document.pages) > max_pages:
        raise ContentFailure(422, "CONTENT_PAGE_LIMIT", "文件页数超过当前来源政策")
    for page in document.pages:
        _ = page.mediabox


def inspect_content(
    content: BinaryIO,
    declared_media_type: str,
    max_pages: int,
    inspectors: Mapping[str, FormatInspector],
) -> None:
    inspector = inspectors.get(declared_media_type)
    if inspector is None:
        raise ContentFailure(422, "CONTENT_FORMAT_UNAVAILABLE", "当前文件格式没有获准检查器")
    content.seek(0)
    detected = magic.Magic(mime=True).from_buffer(content.read(8192))
    content.seek(0)
    inspector(content, detected, max_pages)
    content.seek(0)
