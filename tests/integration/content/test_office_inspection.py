import os
import subprocess
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import magic
import pytest
from docx import Document
from openpyxl import Workbook
from senly.content.errors import ContentFailure
from senly.content.office import (
    DOCX_MEDIA_TYPE,
    XLSX_MEDIA_TYPE,
    SimulatedDocxInspector,
    SimulatedXlsxInspector,
    file_digest,
)


@pytest.mark.skipif(
    "SENLY_SIMULATED_DOCX_EXECUTABLE" not in os.environ
    or "SENLY_SIMULATED_DOCX_FONT_MANIFEST" not in os.environ
    or "SENLY_SIMULATED_ENCRYPTED_DOCX" not in os.environ,
    reason="SIMULATED DOCX渲染服务未配置",
)
def test_docx_rendering_uses_fixed_environment_and_policy(tmp_path: Path) -> None:
    policy_id = uuid4()
    executable = Path(os.environ["SENLY_SIMULATED_DOCX_EXECUTABLE"])
    font_manifest = Path(os.environ["SENLY_SIMULATED_DOCX_FONT_MANIFEST"])
    inspector = SimulatedDocxInspector(
        executable,
        os.environ.get(
            "SENLY_SIMULATED_DOCX_EXECUTABLE_SHA256",
            "0a2b73a4c4b1a73a855112a1099064c55b96a3fb223a889573126e4569da0f6a",
        ),
        font_manifest,
        "632c31bfc173f127d7fbff665e9ea9fc937cb4e88818ce02534fe7f872934609",
        Path("/usr/bin/sandbox-exec"),
        "6da078bd58b82ff274bc0d6d9b0a067853af676aad2effaf5497e24247926e08",
        Path(__file__).resolve().parents[3] / "deploy/office-network.sb",
        "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08",
        tmp_path,
        policy_id,
        1,
        10_000_000,
        90,
    )
    one_page = Document()
    one_page.add_paragraph("SIMULATED document")
    source = BytesIO()
    one_page.save(source)
    inspector.inspect(source, DOCX_MEDIA_TYPE, 1, policy_id, 1)
    assert source.tell() == 0
    with pytest.raises(ContentFailure, match="政策版本"):
        inspector.inspect(source, DOCX_MEDIA_TYPE, 1, policy_id, 2)
    with pytest.raises(ContentFailure, match="媒体类型"):
        inspector.inspect(source, "application/pdf", 1, policy_id, 1)
    with pytest.raises(ContentFailure, match="格式无效"):
        inspector.inspect(BytesIO(b"invalid"), DOCX_MEDIA_TYPE, 1, policy_id, 1)
    encrypted_path = Path(os.environ["SENLY_SIMULATED_ENCRYPTED_DOCX"])
    with encrypted_path.open("rb") as encrypted:
        media_type = magic.Magic(mime=True).from_buffer(encrypted.read(8192))
        with pytest.raises(ContentFailure, match="加密文件"):
            inspector.inspect(encrypted, media_type, 1, policy_id, 1)
    document = Document()
    document.add_paragraph("SIMULATED page one")
    document.add_page_break()
    document.add_paragraph("SIMULATED page two")
    content = BytesIO()
    document.save(content)
    with pytest.raises(ContentFailure, match="页数"):
        inspector.inspect(content, DOCX_MEDIA_TYPE, 1, policy_id, 1)
    unavailable = Path("/usr/bin/false")
    failing = SimulatedDocxInspector(
        unavailable,
        file_digest(unavailable),
        font_manifest,
        file_digest(font_manifest),
        Path("/usr/bin/sandbox-exec"),
        "6da078bd58b82ff274bc0d6d9b0a067853af676aad2effaf5497e24247926e08",
        Path(__file__).resolve().parents[3] / "deploy/office-network.sb",
        "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08",
        tmp_path,
        policy_id,
        1,
        10_000_000,
        90,
    )
    with pytest.raises(subprocess.CalledProcessError):
        failing.inspect(source, DOCX_MEDIA_TYPE, 1, policy_id, 1)


@pytest.mark.skipif(
    any(
        name not in os.environ
        for name in (
            "SENLY_SIMULATED_DOCX_EXECUTABLE",
            "SENLY_SIMULATED_DOCX_FONT_MANIFEST",
            "SENLY_SIMULATED_XLSX",
            "SENLY_SIMULATED_ENCRYPTED_XLSX",
        )
    ),
    reason="SIMULATED XLSX渲染服务未配置",
)
def test_xlsx_print_pagination_and_encryption(tmp_path: Path) -> None:
    policy_id = uuid4()
    inspector = SimulatedXlsxInspector(
        Path(os.environ["SENLY_SIMULATED_DOCX_EXECUTABLE"]),
        os.environ.get(
            "SENLY_SIMULATED_DOCX_EXECUTABLE_SHA256",
            "0a2b73a4c4b1a73a855112a1099064c55b96a3fb223a889573126e4569da0f6a",
        ),
        Path(os.environ["SENLY_SIMULATED_DOCX_FONT_MANIFEST"]),
        "632c31bfc173f127d7fbff665e9ea9fc937cb4e88818ce02534fe7f872934609",
        Path("/usr/bin/sandbox-exec"),
        "6da078bd58b82ff274bc0d6d9b0a067853af676aad2effaf5497e24247926e08",
        Path(__file__).resolve().parents[3] / "deploy/office-network.sb",
        "5c358b8d847211333e7ba22df82d84f796b5f30a41a2682209a949d783adbd08",
        tmp_path,
        policy_id,
        1,
        10_000_000,
        90,
    )
    with Path(os.environ["SENLY_SIMULATED_XLSX"]).open("rb") as source:
        inspector.inspect(source, XLSX_MEDIA_TYPE, 2, policy_id, 1)
        assert source.tell() == 0
        with pytest.raises(ContentFailure, match="页数"):
            inspector.inspect(source, XLSX_MEDIA_TYPE, 1, policy_id, 1)
        with pytest.raises(ContentFailure, match="政策版本"):
            inspector.inspect(source, XLSX_MEDIA_TYPE, 2, policy_id, 2)
    with Path(os.environ["SENLY_SIMULATED_ENCRYPTED_XLSX"]).open("rb") as encrypted:
        detected = magic.Magic(mime=True).from_buffer(encrypted.read(8192))
        with pytest.raises(ContentFailure, match="加密文件"):
            inspector.inspect(encrypted, detected, 2, policy_id, 1)
    with pytest.raises(ContentFailure, match="格式无效"):
        inspector.inspect(BytesIO(b"invalid"), XLSX_MEDIA_TYPE, 2, policy_id, 1)
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet["A1"] = "SIMULATED"
    sheet["A1"].hyperlink = "https://example.invalid/"
    external = BytesIO()
    workbook.save(external)
    with pytest.raises(ContentFailure, match="外部引用"):
        inspector.inspect(external, XLSX_MEDIA_TYPE, 2, policy_id, 1)
