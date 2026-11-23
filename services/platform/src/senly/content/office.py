import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO
from uuid import UUID
from zipfile import ZipFile, is_zipfile

import msoffcrypto
from docx import Document
from docx.opc.package import OpcPackage
from openpyxl import load_workbook
from pypdf import PdfReader

from .errors import ContentFailure

DOCX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class SimulatedDocxInspector:
    def __init__(
        self,
        executable: Path,
        executable_sha256: str,
        font_manifest: Path,
        font_manifest_sha256: str,
        sandbox_executable: Path,
        sandbox_executable_sha256: str,
        sandbox_policy: Path,
        sandbox_policy_sha256: str,
        scratch_directory: Path,
        policy_id: UUID,
        policy_version: int,
        max_expanded_bytes: int,
        timeout_seconds: int,
    ) -> None:
        self.executable = executable.resolve(strict=True)
        self.executable_sha256 = executable_sha256
        self.font_manifest = font_manifest.resolve(strict=True)
        self.font_manifest_sha256 = font_manifest_sha256
        self.sandbox_executable = sandbox_executable.resolve(strict=True)
        self.sandbox_executable_sha256 = sandbox_executable_sha256
        self.sandbox_policy = sandbox_policy.resolve(strict=True)
        self.sandbox_policy_sha256 = sandbox_policy_sha256
        self.scratch = scratch_directory.resolve(strict=True)
        if (
            not self.scratch.is_dir()
            or self.scratch.is_relative_to(Path("/tmp"))
            or self.scratch.is_relative_to(Path("/private/tmp"))
            or self.scratch.stat().st_uid != os.getuid()
            or self.scratch.stat().st_mode & 0o077
            or policy_version < 1
            or max_expanded_bytes < 1
            or timeout_seconds < 1
        ):
            raise ValueError("Office检查配置无效")
        self.policy_id = policy_id
        self.policy_version = policy_version
        self.max_expanded_bytes = max_expanded_bytes
        self.timeout_seconds = timeout_seconds

    def verify_environment(self) -> None:
        if file_digest(self.executable) != self.executable_sha256:
            raise ValueError("Office渲染程序版本发生变化")
        if file_digest(self.sandbox_executable) != self.sandbox_executable_sha256:
            raise ValueError("Office网络隔离程序版本发生变化")
        if file_digest(self.sandbox_policy) != self.sandbox_policy_sha256:
            raise ValueError("Office网络隔离政策发生变化")
        if file_digest(self.font_manifest) != self.font_manifest_sha256:
            raise ValueError("Office字体清单发生变化")
        manifest = json.loads(self.font_manifest.read_text(encoding="utf-8"))
        if manifest["data_mode"] != "SIMULATED":
            raise ValueError("Office渲染环境未登记模拟用途")
        roots = {Path(path): present for path, present in manifest["roots"].items()}
        if any(directory.exists() != present for directory, present in roots.items()):
            raise ValueError("Office字体目录发生变化")
        actual = {
            str(path): file_digest(path)
            for directory in roots
            if directory.exists()
            for path in sorted(directory.rglob("*"))
            if path.is_file()
        }
        if actual != manifest["files"]:
            raise ValueError("Office字体或配置发生变化")

    def inspect(
        self,
        content: BinaryIO,
        detected_media_type: str,
        max_pages: int,
        policy_id: UUID,
        policy_version: int,
    ) -> None:
        if policy_id != self.policy_id or policy_version != self.policy_version:
            raise ContentFailure(403, "SOURCE_POLICY_CHANGED", "DOCX渲染政策版本不一致")
        if detected_media_type in {"application/encrypted", "application/x-ole-storage"}:
            content.seek(0)
            if msoffcrypto.OfficeFile(content).is_encrypted():
                raise ContentFailure(422, "CONTENT_ENCRYPTED", "加密文件不能进入当前处理流程")
        if detected_media_type != DOCX_MEDIA_TYPE or max_pages < 1:
            raise ContentFailure(422, "CONTENT_MEDIA_MISMATCH", "DOCX媒体类型不一致")
        content.seek(0)
        if not is_zipfile(content):
            raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "DOCX文件格式无效")
        content.seek(0)
        with ZipFile(content) as archive:
            entries = archive.infolist()
            if any(entry.flag_bits & 1 for entry in entries):
                raise ContentFailure(422, "CONTENT_ENCRYPTED", "加密文件不能进入当前处理流程")
            if sum(entry.file_size for entry in entries) > self.max_expanded_bytes:
                raise ContentFailure(422, "CONTENT_EXPANSION_LIMIT", "DOCX展开大小超过政策")
            if any(entry.filename.lower().endswith("vbaproject.bin") for entry in entries):
                raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "DOCX不能包含宏")
            if archive.testzip() is not None:
                raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "DOCX文件内容损坏")
        content.seek(0)
        document = Document(content)
        package = document.part.package
        if package is None:
            raise ValueError("DOCX文件缺少内容包")
        for part in package.parts:
            if any(relation.is_external for relation in part.rels.values()):
                raise ContentFailure(422, "CONTENT_EXTERNAL_LINK", "DOCX包含外部引用")
        self.render(content, max_pages, "docx", "pdf:writer_pdf_Export")

    def render(self, content: BinaryIO, max_pages: int, extension: str, pdf_filter: str) -> None:
        self.verify_environment()
        content.seek(0)
        with TemporaryDirectory(prefix="office-", dir=self.scratch) as directory:
            workspace = Path(directory)
            source = workspace / ("document." + extension)
            with source.open("wb") as target:
                shutil.copyfileobj(content, target)
            environment = dict(os.environ)
            environment["TMPDIR"] = str(workspace)
            cache = workspace / "cache"
            cache.mkdir(mode=0o700)
            environment["XDG_CACHE_HOME"] = str(cache)
            subprocess.run(
                [
                    str(self.sandbox_executable),
                    "-f",
                    str(self.sandbox_policy),
                    str(self.executable),
                    "-env:UserInstallation=" + (workspace / "profile").as_uri(),
                    "--headless",
                    "--convert-to",
                    pdf_filter,
                    "--outdir",
                    str(workspace),
                    str(source),
                ],
                check=True,
                capture_output=True,
                timeout=self.timeout_seconds,
                env=environment,
            )
            self.verify_environment()
            with (workspace / "document.pdf").open("rb") as rendered:
                pdf = PdfReader(rendered, strict=True)
                if pdf.is_encrypted or not pdf.pages:
                    raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "Office渲染结果无效")
                if len(pdf.pages) > max_pages:
                    raise ContentFailure(422, "CONTENT_PAGE_LIMIT", "文件页数超过当前来源政策")
                for page in pdf.pages:
                    _ = page.mediabox
        content.seek(0)


class SimulatedXlsxInspector(SimulatedDocxInspector):
    def inspect(
        self,
        content: BinaryIO,
        detected_media_type: str,
        max_pages: int,
        policy_id: UUID,
        policy_version: int,
    ) -> None:
        if policy_id != self.policy_id or policy_version != self.policy_version:
            raise ContentFailure(403, "SOURCE_POLICY_CHANGED", "XLSX渲染政策版本不一致")
        if detected_media_type in {"application/encrypted", "application/x-ole-storage"}:
            content.seek(0)
            if msoffcrypto.OfficeFile(content).is_encrypted():
                raise ContentFailure(422, "CONTENT_ENCRYPTED", "加密文件不能进入当前处理流程")
        if detected_media_type != XLSX_MEDIA_TYPE or max_pages < 1:
            raise ContentFailure(422, "CONTENT_MEDIA_MISMATCH", "XLSX媒体类型不一致")
        content.seek(0)
        if not is_zipfile(content):
            raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "XLSX文件格式无效")
        content.seek(0)
        with ZipFile(content) as archive:
            entries = archive.infolist()
            if any(entry.flag_bits & 1 for entry in entries):
                raise ContentFailure(422, "CONTENT_ENCRYPTED", "加密文件不能进入当前处理流程")
            if sum(entry.file_size for entry in entries) > self.max_expanded_bytes:
                raise ContentFailure(422, "CONTENT_EXPANSION_LIMIT", "XLSX展开大小超过政策")
            if any(entry.filename.lower().endswith("vbaproject.bin") for entry in entries):
                raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "XLSX不能包含宏")
            if archive.testzip() is not None:
                raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "XLSX文件内容损坏")
        content.seek(0)
        package = OpcPackage.open(content)
        if any(relation.is_external for relation in package.rels.values()):
            raise ContentFailure(422, "CONTENT_EXTERNAL_LINK", "XLSX包含外部引用")
        for part in package.parts:
            if any(relation.is_external for relation in part.rels.values()):
                raise ContentFailure(422, "CONTENT_EXTERNAL_LINK", "XLSX包含外部引用")
        content.seek(0)
        workbook = load_workbook(content, read_only=False, data_only=False, keep_links=False)
        try:
            if not workbook.sheetnames:
                raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "XLSX没有工作表")
            for sheet in workbook.worksheets:
                if not sheet.title:
                    raise ContentFailure(422, "CONTENT_FORMAT_INVALID", "XLSX工作表名称无效")
        finally:
            workbook.close()
        self.render(
            content,
            max_pages,
            "xlsx",
            'pdf:calc_pdf_Export:{"SinglePageSheets":{"type":"boolean","value":"false"}}',
        )
