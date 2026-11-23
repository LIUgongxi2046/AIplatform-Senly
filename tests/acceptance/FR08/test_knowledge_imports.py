import base64
from pathlib import Path

from starlette.testclient import TestClient

from tests.acceptance.FR08.conftest import headers


def create_import(client: TestClient, source_ref: str, content: str | None) -> dict[str, object]:
    response = client.post(
        "/api/v1/knowledge/imports",
        headers=headers("employee", f"import-{source_ref}"),
        json={
            "collection": "运营知识资料",
            "source_type": "本地文件",
            "source_ref": source_ref,
            "source_version": "v1.0",
            "owner_label": "周敏",
            "organization_scope": "广东运营中心",
            "license": "企业内部使用",
            "region": "华南一区",
            "file_name": "门店运营手册.md",
            "media_type": "text/markdown",
            "content": content,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_parse_requires_content_and_reports_failure(
    knowledge_client: TestClient,
) -> None:
    record = create_import(knowledge_client, "DOC-EMPTY-1", None)
    parsed = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/parse",
        headers=headers("employee", "import-parse-empty-1"),
        json={"parser": "Markdown 标题与文本段"},
    )
    assert parsed.status_code == 202, parsed.text
    assert parsed.json()["status"] == "Failed"
    assert parsed.json()["error_message"] == "当前导入记录没有可提取的正文"

    tasks = knowledge_client.get(
        f"/api/v1/knowledge/imports/{record['import_id']}/parse-tasks",
        headers=headers("employee"),
    )
    assert tasks.status_code == 200
    assert tasks.json()["items"][0]["status"] == "Failed"

    promoted = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/document",
        headers=headers("employee", "import-promote-empty-1"),
        json={"scope": "PERSONAL"},
    )
    assert promoted.status_code == 409
    assert promoted.json()["code"] == "KNOWLEDGE_IMPORT_FAILED"


def test_external_parser_reports_missing_service_without_success(
    knowledge_client: TestClient,
) -> None:
    record = create_import(
        knowledge_client,
        "DOC-OCR-1",
        "# 扫描件说明\n\n本文件需要 OCR 处理。",
    )
    parsed = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/parse",
        headers=headers("employee", "import-parse-ocr-1"),
        json={"parser": "外部 OCR"},
    )
    assert parsed.status_code == 202
    assert parsed.json()["status"] == "Failed"
    assert parsed.json()["error_message"].startswith("外部解析服务未接入")


def test_extraction_uses_real_markdown_paragraph_lines(knowledge_client: TestClient) -> None:
    record = create_import(
        knowledge_client,
        "SIMULATED-MARKDOWN-LOCATOR",
        "# 门店事项：字段核对\n\n"
        "责任人：周敏\n\n"
        "```text\n示例责任人：陈嘉宁\n```\n\n"
        "- 复核岗位：运营主管\n",
    )
    assert record["matrix"] == [
        {
            "field": "责任人",
            "original_locator": "第 3 行",
            "extracted_value": "周敏",
            "reviewed_value": "周敏",
            "basis": "原文一致",
        },
        {
            "field": "复核岗位",
            "original_locator": "第 9 行",
            "extracted_value": "运营主管",
            "reviewed_value": "运营主管",
            "basis": "原文一致",
        },
    ]


def test_pdf_review_preserves_the_original_page_and_extracted_value(
    knowledge_client: TestClient,
) -> None:
    source = Path(__file__).resolve().parents[3] / "design/ui/设计规范.pdf"
    response = knowledge_client.post(
        "/api/v1/knowledge/imports",
        headers=headers("employee", "import-project-ui-specification"),
        json={
            "collection": "项目设计资料",
            "source_type": "本地文件",
            "source_ref": "design/ui/设计规范.pdf",
            "source_version": "2026-11-07",
            "owner_label": "项目设计",
            "organization_scope": "当前项目",
            "license": "项目内部使用",
            "region": "本地",
            "file_name": source.name,
            "media_type": "application/pdf",
            "content_base64": base64.b64encode(source.read_bytes()).decode("ascii"),
        },
    )
    assert response.status_code == 201, response.text
    created = response.json()
    record_path = f"/api/v1/knowledge/imports/{created['import_id']}"
    field, = (item for item in created["matrix"] if item["field"] == "圆角")
    assert field["original_locator"] == "第 3 页，第 12 行"
    assert field["extracted_value"].startswith("小6、中8、大12、胶囊999。")

    fields = created["matrix"]
    parsed = knowledge_client.post(
        f"{record_path}/parse", headers=headers("employee", "pdf-parse-original-pages"),
        json={"parser": "纯文本文本段"},
    )
    assert parsed.status_code == 202, parsed.text
    assert parsed.json()["status"] == "Ready"
    assert parsed.json()["fields"] == fields
    forged_fields = [
        {**item, "original_locator": "第 1 页，第 12 行"} if item == field else item
        for item in fields
    ]
    denied = knowledge_client.post(
        f"{record_path}/extraction", headers=headers("employee", "pdf-review-changed-page"),
        json={"confirmed": True, "fields": forged_fields},
    )
    assert denied.status_code == 409
    assert denied.json()["code"] == "KNOWLEDGE_EXTRACTION_SOURCE_CHANGED"

    corrected = [
        {**item, "reviewed_value": "小圆角 6，中圆角 8，大圆角 12，胶囊圆角 999",
         "basis": "已核对原件第 3 页"} if item == field else item
        for item in fields
    ]
    reviewed = knowledge_client.post(
        f"{record_path}/extraction", headers=headers("employee", "pdf-review-original-page"),
        json={"confirmed": True, "fields": corrected},
    )
    assert reviewed.status_code == 200, reviewed.text
    persisted = knowledge_client.get(record_path, headers=headers("employee"))
    assert persisted.status_code == 200
    assert persisted.json()["matrix"] == corrected


def test_extraction_review_requires_confirmation_and_keeps_fields(
    knowledge_client: TestClient,
) -> None:
    record = create_import(
        knowledge_client,
        "DOC-REVIEW-1",
        "# 门店运营手册\n\n责任人：周敏\n\n复核岗位：运营主管",
    )
    blocked = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/extraction",
        headers=headers("employee", "import-extraction-blocked-1"),
        json={"fields": [], "confirmed": False},
    )
    assert blocked.status_code == 422
    assert blocked.json()["code"] == "KNOWLEDGE_INPUT_INVALID"

    reviewed = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/extraction",
        headers=headers("employee", "import-extraction-1"),
        json={
            "fields": [
                {
                    "field": "责任人",
                    "original_locator": "第 3 行",
                    "extracted_value": "周敏",
                    "reviewed_value": "周敏",
                    "basis": "原文一致",
                },
                {
                    "field": "复核岗位",
                    "original_locator": "第 5 行",
                    "extracted_value": "运营主管",
                    "reviewed_value": "运营主管",
                    "basis": "原文一致",
                },
            ],
            "confirmed": True,
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert [item["field"] for item in reviewed.json()["matrix"]] == ["责任人", "复核岗位"]

    promoted = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/document",
        headers=headers("employee", "import-promote-1"),
        json={
            "scope": "PERSONAL",
            "folder": "运营手册",
            "department_label": "广东运营中心",
            "classification": "internal",
            "allowed_roles": "运营岗位，运营主管",
        },
    )
    assert promoted.status_code == 201, promoted.text
    document = promoted.json()
    assert document["title"] == "运营知识资料"
    assert document["source_name"] == "门店运营手册.md"
    assert document["source_locator"].startswith("导入记录")

    duplicate = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/document",
        headers=headers("employee", "import-promote-2"),
        json={"scope": "PERSONAL", "folder": "运营手册"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "KNOWLEDGE_IMPORT_HANDLED"


def test_cancel_parse_keeps_task_record(knowledge_client: TestClient) -> None:
    record = create_import(
        knowledge_client,
        "DOC-CANCEL-1",
        "# 待取消解析\n\n字段：值",
    )
    parsed = knowledge_client.post(
        f"/api/v1/knowledge/imports/{record['import_id']}/parse",
        headers=headers("employee", "import-parse-cancel-1"),
        json={"parser": "Markdown 标题与文本段"},
    )
    assert parsed.status_code == 202

    cancel = knowledge_client.post(
        f"/api/v1/knowledge/parse-tasks/{parsed.json()['task_id']}/cancel",
        headers=headers("employee", "import-cancel-1"),
    )
    assert cancel.status_code == 409
    assert cancel.json()["code"] == "KNOWLEDGE_PARSE_HANDLED"
