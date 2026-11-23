import base64
import binascii
import io
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from zipfile import is_zipfile

from docx import Document
from markdown_it import MarkdownIt
from openpyxl import load_workbook
from pypdf import PdfReader

from .errors import KnowledgeFailure

MARKDOWN_MEDIA_TYPES = {"text/markdown", "text/x-markdown"}
TEXT_MEDIA_TYPES = MARKDOWN_MEDIA_TYPES | {"text/plain"}
PDF_MEDIA_TYPE = "application/pdf"
DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SUPPORTED_MEDIA_TYPES = TEXT_MEDIA_TYPES | {PDF_MEDIA_TYPE, DOCX_MEDIA_TYPE, XLSX_MEDIA_TYPE}
MAX_IMPORT_BYTES = 5 * 1024 * 1024


@dataclass(frozen=True)
class DecodedImport:
    content: str
    pdf_pages: tuple[str, ...] = ()


def extraction_lines(document: DecodedImport, media_type: str) -> Iterator[tuple[str, str]]:
    if document.pdf_pages:
        for page_number, page in enumerate(document.pdf_pages, start=1):
            for line_number, line in enumerate(page.splitlines(), start=1):
                yield f"第 {page_number} 页，第 {line_number} 行", line
        return
    if media_type not in MARKDOWN_MEDIA_TYPES:
        for number, line in enumerate(document.content.splitlines(), start=1):
            yield f"第 {number} 行", line
        return
    for parent, token in pairwise(MarkdownIt().parse(document.content)):
        if parent.type == "paragraph_open" and token.type == "inline" and token.map is not None:
            for number, line in enumerate(token.content.split("\n"), start=token.map[0] + 1):
                yield f"第 {number} 行", line


def decode_import(
    file_name: str,
    media_type: str,
    content: str | None,
    content_base64: str | None,
) -> DecodedImport:
    if media_type not in SUPPORTED_MEDIA_TYPES:
        raise KnowledgeFailure(
            422, "KNOWLEDGE_IMPORT_FORMAT_UNSUPPORTED", "当前文件格式不在支持范围"
        )
    if content is not None and content_base64 is not None:
        raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "正文与文件内容只能提供一项")
    if media_type in TEXT_MEDIA_TYPES:
        if content is None:
            raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_EMPTY", "文本导入需要提供正文")
        document = DecodedImport(content)
    else:
        if content_base64 is None:
            raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_EMPTY", "当前格式需要提供文件内容")
        try:
            payload = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise KnowledgeFailure(
                422, "KNOWLEDGE_IMPORT_FORMAT_INVALID", "文件内容不是有效编码"
            ) from None
        if not payload:
            raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_EMPTY", "文件内容为空")
        if len(payload) > MAX_IMPORT_BYTES:
            raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_TOO_LARGE", "文件超过当前大小限制")
        document = _binary_document(media_type, payload)
    if not document.content.strip():
        raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_EMPTY", "文件没有可提取文本")
    return document


def _binary_document(media_type: str, payload: bytes) -> DecodedImport:
    stream = io.BytesIO(payload)
    if media_type == PDF_MEDIA_TYPE:
        if not payload.startswith(b"%PDF"):
            raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_FORMAT_INVALID", "PDF 文件头无效")
        reader = PdfReader(stream, strict=True)
        if reader.is_encrypted:
            raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_ENCRYPTED", "加密文件不能导入")
        pages = tuple(page.extract_text() for page in reader.pages)
        return DecodedImport("\n".join(pages), pages)
    if not is_zipfile(stream):
        raise KnowledgeFailure(422, "KNOWLEDGE_IMPORT_FORMAT_INVALID", "Office 文件结构无效")
    stream.seek(0)
    if media_type == DOCX_MEDIA_TYPE:
        document = Document(stream)
        blocks = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                blocks.append("\t".join(cell.text for cell in row.cells))
        return DecodedImport("\n".join(blocks))
    workbook = load_workbook(stream, read_only=True, data_only=True)
    blocks: list[str] = []
    for sheet in workbook.worksheets:
        blocks.append(f"# {sheet.title}")
        for row in sheet.iter_rows(values_only=True):
            cells: list[str] = [
                "" if value is None else str(value) for value in row
            ]
            if any(cell.strip() for cell in cells):
                blocks.append("\t".join(cells))
    workbook.close()
    return DecodedImport("\n".join(blocks))
