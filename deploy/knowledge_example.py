import argparse
import json
import ssl
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import httpx
from lxml import html


def write(client, path, body, key):
    response = client.post(path, json=body, headers={
        "Origin": str(client.base_url).rstrip("/"),
        "X-CSRF-Token": client.cookies["senly_csrf"],
        "Idempotency-Key": key,
    })
    response.raise_for_status()
    return response.json()


def login(client, username, password):
    response = client.get("/api/v1/auth/login", follow_redirects=True)
    response.raise_for_status()
    form, = html.fromstring(response.content).xpath("//form[@class='preview-auth-form']")
    fields = {item.name: item.value for item in form.inputs if item.type == "hidden"}
    response = client.post("/__simulation/authorize", data={
        **fields, "username": username, "password": password,
    }, headers={"Origin": str(client.base_url).rstrip("/")}, follow_redirects=True)
    response.raise_for_status()
    session = read(client, "/api/v1/session")
    if session["current_scope"] is None:
        cap = next(item for item in session["capabilities"] if item["action"] == "knowledge.read")
        member = next(item for item in session["memberships"]
                      if item["organization_id"] == cap["organization_id"])
        scope = {key: cap[key] for key in ("environment_id", "organization_id", "purpose")}
        scope.update({key: member[key] for key in ("membership_id", "position_id")})
        scope.update(policy_version=session["policy_version"], expected_scope_version=None)
        session = write(client, "/api/v1/session/scope", scope, str(uuid4()))
    return session["principal"]["principal_id"]


def read(client, path):
    response = client.get(path)
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser(description="通过两个本机模拟账号发布并回读一份知识")
    parser.add_argument("runtime", type=Path)
    args = parser.parse_args()
    private = args.runtime / "private"
    accounts = json.loads((private / "test-accounts.json").read_bytes())
    state = json.loads((args.runtime / "joint-state.json").read_bytes())
    origin = httpx.URL(state["web_origin"])
    if origin.scheme != "https" or origin.host != "localhost" or origin.port is None:
        raise ValueError("模拟平台入口地址无效，请核对本次运行目录")
    base_url = str(origin).rstrip("/")
    tls = ssl.create_default_context(cafile=str(private / "localhost-cert.pem"))
    body = (Path(__file__).resolve().parents[1] / "LICENSE").read_text(encoding="utf-8")
    source = "https://www.apache.org/licenses/LICENSE-2.0.txt"
    digest = sha256(body.encode()).hexdigest()
    today = datetime.now(UTC).date()
    key = "senly-license-demo/" + today.isoformat() + "/" + digest[:16]
    api = "/api/v1/knowledge"

    def check_origin(request):
        if (request.url.scheme, request.url.host, request.url.port) != (
            origin.scheme,
            origin.host,
            origin.port,
        ):
            raise ValueError("本机登录跳转到了其他服务，请核对本次运行目录")

    with ExitStack() as clients:
        def client():
            return clients.enter_context(httpx.Client(
                base_url=base_url, verify=tls, trust_env=False, timeout=30,
                event_hooks={"request": [check_origin]},
            ))

        employee, reviewer = client(), client()
        author = login(employee, "senly.employee", accounts["senly.employee"])
        approver = login(reviewer, "senly.governance", accounts["senly.governance"])
        if author == approver:
            raise ValueError("知识审核需要独立的审核人员")
        draft = write(employee, f"{api}/documents", {
            "scope": "PERSONAL", "title": "Senly 自有代码许可证", "category": "项目资料",
            "folder": "开源示例", "tags": ["Apache-2.0"], "body": body,
            "source_name": "Apache Software Foundation", "source_version": "2.0",
            "source_locator": source,
        }, key + "/create")
        submission = write(employee, f"{api}/documents/{draft['doc_id']}/submit", {
            "doc_version": draft["doc_version"], "audience": "company",
            "effective_from": today.isoformat(),
            "effective_until": (today + timedelta(days=365)).isoformat(),
            "purpose": "在本机演示知识审核并核对公开原文",
        }, key + "/submit")
        published = write(reviewer, f"{api}/submissions/{submission['submission_id']}/review", {
            "snapshot_version": submission["snapshot_version"], "decision": "approve",
            "reason": "核对版本、来源与原文摘要", "evidence_refs": [source, f"sha256:{digest}"],
        }, key + "/review")
        path = f"{api}/documents/{published['published_doc_id']}"
        result = read(employee, path)
        index = read(employee, path + "/index")
        if (result["body"] != body or result["source_locator"] != source
                or result["status"] != "Published" or result["index_state"] != "Ready"
                or index["chunk_count"] < 1):
            raise ValueError("知识正文、来源、发布状态或索引与提交资料不一致")
        print(f"Published / Ready，已核对来源及正文，索引包含 {index['chunk_count']} 个分段。")


if __name__ == "__main__":
    main()
