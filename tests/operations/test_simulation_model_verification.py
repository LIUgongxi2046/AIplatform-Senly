import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from deploy.database import ManagedPostgres, create_runtime_roles, require_success
from deploy.evidence import RecordedCommand, record_command
from deploy.simulation import read_private, write_private
from tests.operations.test_simulation import select_notification_scope


@dataclass(frozen=True)
class AgentRecoveryInput:
    node_id: str
    graph: dict[str, Any]
    variables: dict[str, Any]


def wait_for_service(process: subprocess.Popen[bytes], port: int, timeout: int) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        assert process.poll() is None, "SIMULATED 服务退出，见 service.log"
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.2)
    raise TimeoutError("SIMULATED 服务启动超时")


def verify_interrupted_workflow_model(
    client: httpx.Client, engine: Engine, debug_path: str, original_request: dict[str, Any],
    control_headers: dict[str, str], provider_results: Path,
    halt: Callable[[], None], restart: Callable[[], None],
    state: dict[str, str], session_headers: dict[str, str],
) -> list[dict[str, Any]]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}
    control = "/__simulation/control"
    evidence: list[dict[str, Any]] = []
    for observed_state in ("Sending", "Sent", "BeforeSend", "RevokedSession"):
        key = f"SIMULATED-process-model/{observed_state}"
        revoked = observed_state == "RevokedSession"
        before_send = observed_state in {"BeforeSend", "RevokedSession"}
        run_deadline = datetime.now(UTC) + timedelta(seconds=150 if revoked else 300)
        body = {
            **original_request,
            "deadline_at": run_deadline.isoformat(),
        }
        original_calls = {path.stem for path in provider_results.glob("*.json")}
        configured = client.post(control, json={
            "operation": "set_model_provider_outcome",
            "provider_outcome": "Completed" if before_send else "HoldResponse",
        }, headers=control_headers)
        assert configured.status_code == 200, configured.text
        with httpx.Client(
            base_url=client.base_url, cookies=client.cookies, trust_env=False, timeout=20.0,
        ) as requesting, ThreadPoolExecutor(max_workers=1) as executor:
            with engine.begin() as blocker:
                if before_send:
                    blocker.exec_driver_sql("LOCK TABLE metering.model_call IN SHARE MODE")
                running = executor.submit(
                    requesting.post, debug_path, json=body,
                    headers={**headers, "Idempotency-Key": key},
                )
                deadline = time.monotonic() + 12
                released = False
                while time.monotonic() < deadline:
                    assert not running.done(), running.result().text
                    row = blocker.execute(text("""
                        SELECT r.run_id,j.lease_until,j.job_id,c.call_id,c.send_state
                        FROM runtime.run r JOIN runtime.step s
                          USING(environment_id,organization_id,run_id)
                        JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id)
                        LEFT JOIN metering.model_call c
                          USING(environment_id,organization_id,run_id,step_id)
                        WHERE r.client_key=:key AND s.node_key='model' AND j.status='Leased'
                    """), {"key": key}).one_or_none()
                    if row is not None:
                        additional = {path.stem for path in provider_results.glob("*.json")}
                        admitted = row.call_id is not None and str(row.call_id) in additional
                        if before_send and row.call_id is None:
                            assert additional == original_calls
                            break
                        if observed_state == "Sending" and row.send_state == "Sending" and admitted:
                            break
                        if (
                            observed_state == "Sent" and row.send_state == "Sending"
                            and admitted and not released
                        ):
                            blocker.exec_driver_sql("LOCK TABLE runtime.result IN SHARE MODE")
                            release = client.post(control, json={
                                "operation": "set_model_provider_outcome",
                                "provider_outcome": "Completed",
                            }, headers=control_headers)
                            assert release.status_code == 200, release.text
                            released = True
                        if observed_state == "Sent" and row.send_state == "Sent" and released:
                            break
                    time.sleep(0.05)
                else:
                    pytest.fail(f"原工作流未达到 {observed_state} 中断条件")
                halt()
            with pytest.raises((httpx.RemoteProtocolError, httpx.ReadError)):
                running.result(timeout=10)
        assert row is not None
        if revoked:
            with engine.begin() as recovery_gate:
                recovery_gate.execute(text("""
                    SELECT run_id FROM runtime.run WHERE run_id=:run FOR UPDATE
                """), {"run": row.run_id}).one()
                restart()
                renewed = client.post(control, json={"operation": "switch_primary"},
                                      headers=control_headers)
                assert renewed.status_code == 200, renewed.text
                assert client.get(debug_path, params={"run_id": str(row.run_id)}).status_code == 401
                saved = json.loads(read_private(provider_results.parent / "browser-session.json"))
                cookies = {item["name"]: item["value"] for item in saved["cookies"]}
                client.cookies.update(cookies)
                for request_headers in (headers, session_headers, control_headers):
                    request_headers["X-CSRF-Token"] = cookies["senly_csrf"]
                select_notification_scope(
                    client, state, headers, "SIMULATED-recovered-primary-scope",
                )
            remaining = (row.lease_until - datetime.now(UTC)).total_seconds()
            time.sleep(max(0, remaining) + 1)
            assert datetime.now(UTC) < run_deadline
            with engine.connect() as connection:
                current = connection.execute(text("""
                    SELECT r.status,j.fence FROM runtime.run r
                    JOIN runtime.job j USING(environment_id,organization_id,run_id)
                    WHERE j.job_id=:job
                """), {"job": row.job_id}).one()
            assert current == ("Running", 1)
        else:
            restart()
        remaining = (row.lease_until - datetime.now(UTC)).total_seconds()
        if revoked:
            remaining = (run_deadline - datetime.now(UTC)).total_seconds()
        path = f"{debug_path}/{row.run_id}/resume"
        deadline = time.monotonic() + max(0, remaining) + 12
        while time.monotonic() < deadline:
            history = client.get(debug_path, params={"run_id": str(row.run_id)}, timeout=20)
            assert history.status_code == 200, history.text
            result = next(
                item for item in history.json()["items"] if item["run_id"] == str(row.run_id)
            )
            if result["execution_state"] != "Running":
                break
            time.sleep(0.15)
        else:
            pytest.fail(f"重启后的 Worker 未自动恢复 {observed_state} 模型步骤")
        assert result["run_id"] == str(row.run_id)
        workflow = result["report"]["workflow"]
        assert workflow["revision_ref"]
        model = next(step for step in workflow["steps"] if step["node_id"] == "model")
        if revoked:
            assert result["execution_state"] == "Expired"
            assert model["state"] == "Expired"
        elif observed_state == "Sending":
            assert result["execution_state"] == "Failed"
            assert model["output"] == {"call_id": str(row.call_id), "send_state": "SendUnknown"}
        else:
            assert result["execution_state"] == "Succeeded"
            assert workflow["output"] == {"total": 42, "accepted": True}
            if observed_state == "Sent":
                assert model["output"]["call_id"] == str(row.call_id)
        after = {path.stem for path in provider_results.glob("*.json")}
        assert after - original_calls == (set() if revoked else {model["output"]["call_id"]})
        replay = client.post(path, headers=headers)
        assert replay.status_code == 200 and replay.json() == result
        if not revoked:
            assert read_private(
                provider_results / f"{model['output']['call_id']}.invocations"
            ) == b"1"
        with engine.connect() as connection:
            attempts = connection.execute(text("""
                SELECT fence,status FROM runtime.step_attempt WHERE job_id=:job ORDER BY fence
            """), {"job": row.job_id}).all()
        expected_attempt = "Failed" if observed_state == "Sending" else "Succeeded"
        assert attempts == (
            [(1, "Cancelled")] if revoked else [(1, "Expired"), (2, expected_attempt)]
        )
        evidence.append({
            "phase": observed_state, "run_id": str(row.run_id), "job_id": str(row.job_id),
            "execution_state": result["execution_state"],
            "attempts": [{"fence": item.fence, "status": item.status} for item in attempts],
            "call_id": None if revoked else model["output"]["call_id"],
        })
    return evidence


def verify_workflow_variables(
    client: httpx.Client, application: str, original: dict[str, Any],
    headers: dict[str, str], principal_id: str, organization_id: str,
    browser_check: Callable[[], None] | None = None,
) -> dict[str, Any]:
    variables = [
        {"name": "store_code", "scope": "INPUT", "type": "string", "required": True,
         "default_value": "门店甲", "purpose": "指定门店"},
        {"name": "total", "scope": "INPUT", "type": "integer", "required": True,
         "default_value": 0, "purpose": "汇总数量"},
        {"name": "threshold.maximum", "scope": "ENVIRONMENT", "type": "number", "required": False,
         "default_value": 7, "purpose": "汇总阈值"},
        {"name": "note", "scope": "SESSION", "type": "string", "required": False,
         "default_value": "当前会话", "purpose": "会话提示"},
        {"name": "credential", "scope": "ENVIRONMENT", "type": "secret", "required": False,
         "credential_ref": "SIMULATED-CREDENTIAL-REF", "purpose": "工具凭证引用"},
    ]
    graph: dict[str, Any] = {
        "mode": "Workflow", "nodes": [
            {"id": "start", "kind": "start", "title": "登记输入", "x": 100, "y": 100},
            {"id": "end", "kind": "end", "title": "回读变量", "x": 300, "y": 100,
             "configuration": {"输出变量": (
                 "total={{start.total}},store={{start.store_code}},threshold={{env.threshold.maximum}},"
                 "owner={{sys.user_id}},note={{conversation.note}},"
                 "run={{sys.run_id}},organization={{sys.organization_id}},"
                 "application={{sys.application_id}},session={{sys.session_id}}"
             )}},
        ], "edges": [{"id": "a", "source_id": "start", "target_id": "end", "condition": "完成"}],
    }
    revision = original["application_revision"]
    debug = application + "/debug-runs"
    workflow = application + "/workflow"

    def save(body: dict[str, Any], key: str) -> httpx.Response:
        nonlocal revision
        response = client.put(workflow, json=body, headers={
            **headers, "If-Match": f'"{revision}"', "Idempotency-Key": "SIMULATED-f09/" + key,
        }, timeout=20)
        if response.status_code == 200:
            revision = response.json()["application_revision"]
        return response

    def run(key: str, inputs: dict[str, Any]) -> httpx.Response:
        return client.post(debug, json={
            "application_revision": revision, "scope": "workflow", "scenario": "standard",
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=2)).isoformat(), "input": inputs,
        }, headers={**headers, "Idempotency-Key": "SIMULATED-f09/" + key}, timeout=20)

    stored = save({**graph, "variables": variables}, "save")
    assert stored.status_code == 200, stored.text
    reread = client.get(workflow)
    assert reread.status_code == 200 and reread.json() == stored.json(), reread.text
    assert reread.json()["workflow"]["variables"] == variables
    assert reread.json()["system_variables"] == original["system_variables"]
    assert all("default_value" not in item for item in original["system_variables"])
    preserve = save(graph, "old-editor")
    assert preserve.status_code == 200, preserve.text
    assert preserve.json()["workflow"]["variables"] == variables
    response = run("defaults", {
        "user_id": str(uuid4()), "sys": {"user_id": str(uuid4()), "run_id": str(uuid4())},
    })
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["execution_state"] == "Succeeded", result
    assert result["report"]["workflow"]["output"] == {
        "total": 0, "store": "门店甲", "threshold": 7,
        "owner": principal_id, "note": "当前会话",
        "run": result["run_id"], "organization": organization_id,
        "application": application.split("/")[-1], "session": result["session_id"],
    }
    invalid = run("input-type", {"total": True})
    assert invalid.status_code == 201, invalid.text
    assert invalid.json()["report"]["issues"] == [{"path": ["total"], "keyword": "type"}]
    assert invalid.json()["report"]["workflow"]["steps"][-1]["state"] == "Pending"
    rejected = save({**graph, "variables": [*variables[:-1], {
        **variables[-1], "default_value": "SIMULATED-DENIED-PLAINTEXT",
    }]}, "deny-plaintext")
    assert rejected.status_code == 422, rejected.text
    assert "SIMULATED-DENIED-PLAINTEXT" not in rejected.text
    if browser_check is not None:
        browser_check()
        latest = client.get(workflow)
        assert latest.status_code == 200, latest.text
        revision = latest.json()["application_revision"]

    secret_reference: dict[str, Any] = {**graph, "nodes": [graph["nodes"][0], {
        **graph["nodes"][1], "configuration": {"输出变量": "total={{env.credential}}"},
    }]}
    unsafe = save({**secret_reference, "variables": variables}, "deny-secret-graph")
    assert unsafe.status_code == 200, unsafe.text
    denied = run("deny-secret-template", {})
    assert denied.status_code == 422, denied.text
    assert denied.json()["code"] == "DEBUG_WORKFLOW_VARIABLE_UNAVAILABLE"
    assert "SIMULATED-CREDENTIAL-REF" not in denied.text
    restored = save({**original["workflow"], "mode": original["mode"],
                     "variables": original["workflow"].get("variables", [])}, "restore")
    assert restored.status_code == 200, restored.text
    return restored.json()


def verify_workflow_session_assignments(
    client: httpx.Client, engine: Engine, state: dict[str, Any], application: str,
    original: dict[str, Any], headers: dict[str, str], controls: dict[str, str],
    session_files: Path, browser_check: Callable[[], None] | None = None,
) -> dict[str, Any]:
    variables: list[dict[str, Any]] = [
        {"name": "total", "scope": "INPUT", "type": "number", "required": True,
         "default_value": 0, "purpose": "报告汇总值"},
        {"name": "report", "scope": "SESSION", "type": "string", "required": False,
         "default_value": "尚无报告", "purpose": "最近报告"},
        {"name": "report.history", "scope": "SESSION", "type": "array[string]",
         "required": False, "default_value": [], "purpose": "当前会话报告"},
    ]
    nodes = [
        {"id": "start", "kind": "start", "title": "登记报告", "x": 100, "y": 100},
        {"id": "replace", "kind": "variable-assigner", "title": "覆盖报告", "x": 260, "y": 100,
         "configuration": {"目标变量": "conversation.report", "赋值方式": "覆盖",
                           "值": "{{start.report}}"}},
        {"id": "append", "kind": "assigner", "title": "追加记录", "x": 420, "y": 100,
         "configuration": {"目标变量": "conversation.report.history", "赋值方式": "追加",
                           "值": "{{conversation.report}}"}},
        {"id": "end", "kind": "end", "title": "回读会话记录", "x": 580, "y": 100,
         "configuration": {"输出变量": (
             "total={{start.total}},output={{append.value}},current={{conversation.report}},"
             "history={{conversation.report.history}}"
         )}},
    ]
    edges = [
        {"id": "b", "source_id": "replace", "target_id": "append", "condition": "完成"},
        {"id": "c", "source_id": "append", "target_id": "end", "condition": "完成"},
    ]
    graph = {"mode": "Workflow", "nodes": nodes, "variables": variables,
             "edges": [{"id": "a", "source_id": "start", "target_id": "replace",
                        "condition": "完成"}, *edges]}
    workflow_path, debug_path = application + "/workflow", application + "/debug-runs"
    revision = original["application_revision"]

    def save(body: dict[str, Any], name: str) -> dict[str, Any]:
        nonlocal revision
        response = client.put(workflow_path, json=body, headers={
            **headers, "If-Match": f'"{revision}"', "Idempotency-Key": "SIMULATED-session/" + name,
        }, timeout=20)
        assert response.status_code == 200, response.text
        revision = response.json()["application_revision"]
        return response.json()

    def request(report: str | bool, session_id: str | None = None) -> dict[str, Any]:
        return {
            "application_revision": revision, "scope": "workflow", "scenario": "standard",
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
            "input": {"store_code": "门店甲", "report": report}, "session_id": session_id,
        }

    def submit(key: str, body: dict[str, Any], status: int = 201) -> dict[str, Any]:
        response = client.post(debug_path, json=body, headers={
            **headers, "Idempotency-Key": "SIMULATED-session/" + key,
        }, timeout=20)
        assert response.status_code == status, response.text
        return response.json()

    def check(run: dict[str, Any], value: str, history: list[str]) -> None:
        assert run["execution_state"] == "Succeeded", run
        assert run["report"]["workflow"]["output"] == {
            "total": 0, "output": history, "current": value, "history": history,
        }

    save(graph, "prepare")
    initial = request("第一次报告")
    first = submit("first", initial)
    check(first, "第一次报告", ["第一次报告"])
    assert submit("first", initial) == first
    session_id = first["session_id"]
    second = submit("second", request("第二次报告", session_id))
    prior = ["第一次报告", "第二次报告"]
    check(second, "第二次报告", prior)
    original_run = client.get(debug_path, params={"run_id": first["run_id"]})
    assert original_run.status_code == 200, original_run.text
    assert original_run.json()["items"] == [first]
    first_page = client.get(debug_path, params={"limit": 1})
    assert first_page.status_code == 200, first_page.text
    assert first_page.json()["items"] == [second]
    cursor = first_page.json()["next_cursor"]
    assert isinstance(cursor, str) and cursor
    missing_run = client.get(debug_path, params={"run_id": str(uuid4())})
    assert missing_run.status_code == 200 and missing_run.json()["items"] == [], missing_run.text
    separate = submit("independent", request("独立报告"))
    assert separate["session_id"] != session_id
    check(separate, "独立报告", ["独立报告"])
    second_page = client.get(debug_path, params={"limit": 1, "cursor": cursor})
    assert second_page.status_code == 200, second_page.text
    assert second_page.json()["items"] == [first]
    mixed = client.get(debug_path, params={"cursor": cursor, "run_id": first["run_id"]})
    assert mixed.status_code == 422, mixed.text
    invalid_cursor = client.get(debug_path, params={"cursor": "SIMULATED-invalid-cursor"})
    assert invalid_cursor.status_code == 410, invalid_cursor.text
    invalid = submit("type", request(False, session_id))
    assert invalid["execution_state"] == "Failed", invalid
    assert invalid["report"]["issues"] == [
        {"path": ["replace", "report"], "keyword": "assignment_type"},
    ]
    assert next(
        step for step in invalid["report"]["workflow"]["steps"] if step["node_id"] == "append"
    )["state"] == "Pending"
    submit("unknown-scope", request("拒绝范围", str(uuid4())), 403)
    if browser_check is not None:
        for index in range(20):
            historical = submit(f"history-{index}", request(f"历史报告 {index}"))
            assert historical["execution_state"] == "Succeeded", historical
        browser_check()

    review = {
        "id": "confirm", "kind": "human-input", "title": "确认会话写入", "x": 180, "y": 230,
        "configuration": {
            "送达方式": "Web 应用", "接收人": state["secondary_principal_id"],
            "表单": "确认当前报告", "处理动作": "批准:approve,退回:reject", "等待小时": "1",
        },
    }
    save({**graph, "nodes": [*nodes, review], "edges": [
        {"id": "r1", "source_id": "start", "target_id": "confirm", "condition": "完成"},
        {"id": "r2", "source_id": "confirm", "target_id": "replace", "condition": "完成"},
        *edges,
    ]}, "prepare-concurrent")
    waiting = [
        submit("review-" + str(index), request(value, session_id))
        for index, value in enumerate(("通过报告", "迟到报告"), start=1)
    ]
    assert all(item["execution_state"] == "WaitingHuman" for item in waiting)
    for item in waiting:
        (wait_id,) = [
            step["wait_id"] for step in item["report"]["workflow"]["steps"]
            if step["node_id"] == "confirm"
        ]
        prepared = client.post("/__simulation/control", json={
            "operation": "prepare_workflow_debug_reviewer", "text": wait_id,
        }, headers=controls)
        assert prepared.status_code == 200, prepared.text
        cookies = json.loads(read_private(session_files / f"workflow-reviewer-{wait_id}.json"))
        reviewer_headers = {
            "Origin": headers["Origin"], "X-CSRF-Token": cookies["senly_csrf"],
            "Idempotency-Key": f"SIMULATED-session-decision/{wait_id}",
        }
        with httpx.Client(base_url=client.base_url, cookies=cookies, trust_env=False) as reviewer:
            select_notification_scope(reviewer, state, reviewer_headers, f"session/{wait_id}")
            assert reviewer.get(debug_path).status_code == 403
            wait = reviewer.get(f"/api/v1/runs/{item['run_id']}/waits")
            assert wait.status_code == 200, wait.text
            (record,) = wait.json()["items"]
            response = reviewer.post(f"/api/v1/waits/{wait_id}/decisions", json={
                "decision": {"kind": "APPROVE"}, "parameter_hash": record["parameter_hash"],
                "expected_version": record["version"], "evidence_refs": [],
            }, headers=reviewer_headers, timeout=20)
            assert response.status_code == 201, response.text
    history = client.get(debug_path)
    assert history.status_code == 200, history.text
    refreshed = {item["run_id"]: item for item in history.json()["items"]}
    check(refreshed[waiting[0]["run_id"]], "通过报告", [*prior, "通过报告"])
    late = refreshed[waiting[1]["run_id"]]
    assert late["execution_state"] == "Failed", late
    assert late["report"]["issues"] == [
        {"path": ["replace", "report"], "keyword": "session_version"},
    ]
    with engine.connect() as connection:
        current = connection.execute(text("""
            SELECT version, variables, created_by, updated_at >= created_at AS ordered_times
            FROM runtime.workflow_session_variables
            WHERE session_id=:session AND application_id=:application
        """), {"session": session_id, "application": application.split("/")[-1]}).one()
        privileges = connection.execute(text("""
            SELECT
                has_column_privilege(
                    'senly_c03_runtime','runtime.workflow_session_variables','variables','UPDATE'),
                has_column_privilege(
                    'senly_c03_runtime','runtime.workflow_session_variables','purpose','UPDATE'),
                has_table_privilege(
                    'senly_fr07_gateway','runtime.workflow_session_variables','SELECT')
        """)).one()
    assert current.version == 6
    assert current.variables == {"report": "通过报告", "report.history": [*prior, "通过报告"]}
    assert str(current.created_by) == state["principal_id"] and current.ordered_times
    assert privileges == (True, False, False)
    return save({**original["workflow"], "mode": original["mode"],
                 "variables": original["workflow"].get("variables", [])}, "restore")


def verify_workflow_aggregation(
    client: httpx.Client, application: str, original: dict[str, Any],
    headers: dict[str, str], browser_check: Callable[[], None] | None = None,
) -> dict[str, Any]:
    graph: dict[str, Any] = {"mode": "Workflow", "nodes": [
        {"id": "start", "kind": "start", "title": "经营输入", "x": 100, "y": 150},
        {"id": "choose", "kind": "if-else", "title": "是否有销售", "x": 250, "y": 150,
         "configuration": {"变量": "{{start.total}}", "运算符": "大于", "比较值": "0"}},
        {"id": "sales", "kind": "template-transform", "title": "销售摘要", "x": 400, "y": 80,
         "configuration": {"模板": "销售 {{start.total}}"}},
        {"id": "stock", "kind": "template-transform", "title": "库存摘要", "x": 400, "y": 220,
         "configuration": {"模板": "库存 {{start.on_hand}}"}},
        {"id": "aggregate", "kind": "variable-aggregator", "title": "经营结果", "x": 550, "y": 150,
         "configuration": {"变量分组": "经营结果", "输出类型": "array",
                           "输入": "{{stock.text}}, {{sales.text}}, {{start.store_code}}"}},
        {"id": "end", "kind": "end", "title": "汇总交付", "x": 700, "y": 150,
         "configuration": {"输出变量": "total={{start.total}},summary={{aggregate.output}}"}},
    ], "edges": [
        {"id": "a", "source_id": "start", "target_id": "choose", "condition": "完成"},
        {"id": "b", "source_id": "choose", "target_id": "sales", "condition": "IF"},
        {"id": "c", "source_id": "choose", "target_id": "stock", "condition": "ELSE"},
        {"id": "d", "source_id": "sales", "target_id": "aggregate", "condition": "完成"},
        {"id": "e", "source_id": "stock", "target_id": "aggregate", "condition": "完成"},
        {"id": "f", "source_id": "aggregate", "target_id": "end", "condition": "完成"},
    ]}
    revision = original["application_revision"]
    path = application + "/debug-runs"

    def save(body: dict[str, Any], key: str) -> dict[str, Any]:
        nonlocal revision
        response = client.put(application + "/workflow", json=body, headers={
            **headers, "If-Match": f'"{revision}"', "Idempotency-Key": "SIMULATED-aggregate/" + key,
        }, timeout=20)
        assert response.status_code == 200, response.text
        result = response.json()
        revision = result["application_revision"]
        return result

    def run(key: str, total: int) -> dict[str, Any]:
        response = client.post(path, json={
            "application_revision": revision, "scope": "workflow", "scenario": "standard",
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=2)).isoformat(),
            "input": {"store_code": "门店甲", "total": total, "on_hand": 0,
                      "sales": {"gross": total}, "stock": {"on_hand": 0}},
        }, headers={**headers, "Idempotency-Key": "SIMULATED-aggregate/" + key}, timeout=20)
        assert response.status_code == 201, response.text
        return response.json()

    save(graph, "graph")
    for key, total, selected, skipped in (
        ("sales", 23, "销售 23", "stock.text"), ("stock", 0, "库存 0", "sales.text"),
    ):
        result = run(key, total)
        assert result["execution_state"] == "Succeeded", result
        trace = result["report"]["workflow"]
        assert trace["output"] == {"total": total, "summary": [selected, "门店甲"]}
        aggregate = next(step for step in trace["steps"] if step["node_id"] == "aggregate")
        assert aggregate["output"]["group"] == "经营结果"
        assert [source["reference"] for source in aggregate["output"]["sources"]
                if source["state"] == "Skipped"] == [skipped]
    if browser_check is not None:
        browser_check()

    config = graph["nodes"][4]["configuration"]
    config.update({"输出类型": "object", "输入": "{{start.sales}}, {{start.stock}}"})
    save(graph, "object-graph")
    merged = run("merge", 23)
    assert merged["execution_state"] == "Succeeded", merged
    assert merged["report"]["workflow"]["output"] == {
        "total": 23, "summary": {"gross": 23, "on_hand": 0},
    }
    config["输入"] = "{{start.sales}}, {{start.unavailable}}"
    save(graph, "missing-graph")
    missing = run("missing", 23)
    assert missing["execution_state"] == "Failed", missing
    assert missing["report"]["issues"] == [{
        "path": ["aggregate", "start.unavailable"], "keyword": "aggregation_source_missing",
    }]
    assert missing["report"]["workflow"]["steps"][-1]["state"] == "Pending"
    history = client.get(path, timeout=20)
    assert history.status_code == 200 and missing in history.json()["items"], history.text
    return save({**original["workflow"], "mode": original["mode"]}, "restore")


def verify_structured_model_nodes(
    client: httpx.Client, engine: Engine, application: str,
    original: dict[str, Any], control_headers: dict[str, str],
    browser_check: Callable[[], None] | None = None,
) -> dict[str, Any]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}
    configured = client.post("/__simulation/control", json={
        "operation": "set_model_provider_outcome", "provider_outcome": "Completed",
    }, headers=control_headers)
    assert configured.status_code == 200, configured.text
    graph: dict[str, Any] = {"mode": "Workflow", "nodes": [
        {"id": "start", "kind": "start", "title": "员工问题", "x": 100, "y": 150},
        {"id": "classify", "kind": "question-classifier", "title": "问题分类", "x": 240, "y": 150,
         "configuration": {"输入": "{{start.query}}", "categories": ["库存查询", "知识查询"],
                           "指令": "根据员工问题选择业务分类"}},
        {"id": "extract", "kind": "parameter-extractor", "title": "提取库存参数",
         "x": 380, "y": 150,
         "configuration": {"输入": "{{start.query}}", "提取模式": "Function Calling",
                           "参数": "store_id:string, quantity:number"}},
        {"id": "detail", "kind": "template-transform", "title": "参数文本", "x": 520, "y": 150,
         "configuration": {
             "模板": "{{extract.output.store_id}} / {{extract.output.quantity}}",
         }},
        {"id": "end", "kind": "end", "title": "交付结果", "x": 660, "y": 150,
         "configuration": {"输出变量": "total={{start.total}},category={{classify.category}}"}},
    ], "edges": [
        {"id": "a", "source_id": "start", "target_id": "classify", "condition": "完成"},
        {"id": "inventory", "source_id": "classify", "target_id": "extract",
         "condition": "库存查询"},
        {"id": "knowledge", "source_id": "classify", "target_id": "end",
         "condition": "知识查询"},
        {"id": "d", "source_id": "extract", "target_id": "detail", "condition": "完成"},
        {"id": "e", "source_id": "detail", "target_id": "end", "condition": "完成"},
    ]}
    saved = client.put(application + "/workflow", json=graph, headers={
        **headers, "If-Match": f'"{original["application_revision"]}"',
        "Idempotency-Key": "SIMULATED-structured-model-graph",
    })
    assert saved.status_code == 200, saved.text
    revision = saved.json()["application_revision"]
    path = application + "/debug-runs"

    def run(key: str, query: str) -> dict[str, Any]:
        response = client.post(path, json={
            "application_revision": revision, "scope": "workflow", "scenario": "standard",
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=2)).isoformat(),
            "input": {"store_code": "SIMULATED-D03", "total": 7, "query": query},
        }, headers={**headers, "Idempotency-Key": "SIMULATED-structured-model/" + key}, timeout=40)
        assert response.status_code == 201, response.text
        return response.json()

    def calls(result: dict[str, Any]) -> list[str]:
        with engine.connect() as connection:
            return list(connection.execute(text("""
                SELECT s.node_key FROM metering.model_call c JOIN runtime.step s
                    USING(environment_id, organization_id, run_id, step_id)
                WHERE c.run_id=:run AND c.send_state='Sent' ORDER BY s.node_key
            """), {"run": result["run_id"]}).scalars())

    inventory = run("inventory", "库存查询 门店甲 8")
    workflow = inventory["report"]["workflow"]
    assert inventory["execution_state"] == "Succeeded", json.dumps(inventory, ensure_ascii=False)
    assert workflow["output"] == {"total": 7, "category": "库存查询"}
    edges = {edge["edge_id"]: edge["state"] for edge in workflow["edges"]}
    assert (edges["inventory"], edges["knowledge"]) == ("Selected", "Skipped")
    steps = {step["node_id"]: step for step in workflow["steps"]}
    assert steps["extract"]["output"]["output"] == {"store_id": "门店甲", "quantity": 8}
    assert steps["detail"]["output"]["text"] == "门店甲 / 8"
    assert calls(inventory) == ["classify", "extract"]

    knowledge = run("knowledge", "知识查询 日报规范")
    workflow = knowledge["report"]["workflow"]
    assert knowledge["execution_state"] == "Succeeded", knowledge
    assert workflow["output"] == {"total": 7, "category": "知识查询"}
    assert [step["node_id"] for step in workflow["steps"] if step["state"] == "Skipped"] == [
        "extract", "detail",
    ]
    assert calls(knowledge) == ["classify"]

    invalid = run("invalid-category", "未登记类别")
    assert invalid["execution_state"] == "Failed", invalid
    assert invalid["report"]["issues"] == [{
        "path": ["classify", "output", "category"], "keyword": "enum",
    }]
    assert calls(invalid) == ["classify"]
    missing = run("missing-parameter", "库存查询 门店甲 未知")
    assert missing["execution_state"] == "Failed", missing
    assert missing["report"]["issues"] == [{"path": ["extract", "output"], "keyword": "required"}]
    assert missing["report"]["workflow"]["steps"][-1]["state"] == "Pending"
    assert calls(missing) == ["classify", "extract"]
    history = client.get(path, timeout=20)
    assert history.status_code == 200, history.text
    assert inventory in history.json()["items"]
    if browser_check is not None:
        browser_check()
    restored = client.put(application + "/workflow", json={
        **original["workflow"], "mode": original["mode"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-structured-model-next-workflow",
                "If-Match": f'"{revision}"'})
    assert restored.status_code == 200, restored.text
    return restored.json()


def verify_workflow_agent(
    client: httpx.Client, engine: Engine, state: dict[str, str], application: str,
    original_workflow: dict[str, Any],
    control_headers: dict[str, str], provider_results: Path,
    browser_check: Callable[[str], None] | None = None,
) -> tuple[dict[str, Any], AgentRecoveryInput]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}

    def control(operation: str, **fields: str) -> dict[str, Any]:
        response = client.post("/__simulation/control", json={"operation": operation, **fields},
                               headers=control_headers, timeout=45)
        assert response.status_code == 200, response.text
        return response.json()

    source_run = control("new_fulfillment_run")
    control("fulfillment_source_state", text="normal")
    listing = client.get("/api/v1/fulfillment/submissions?case_number=INV-0248")
    assert listing.status_code == 200, listing.text
    preflight = listing.json()
    submitted = client.post("/api/v1/fulfillment/submissions", json={
        "case_number": preflight["case_number"], "approval_id": preflight["approval_id"],
        "approval_parameter_digest": preflight["approval_parameter_digest"],
        "reason": "SIMULATED核对原审批并登记单据", "verified": True,
        "run_ref": source_run["run_id"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-original-action"})
    assert submitted.status_code == 201, submitted.text
    action_id = submitted.json()["request_id"]
    control("grant_action_read", text=action_id)
    select_notification_scope(client, state, headers, "SIMULATED-agent-scope")
    source = client.get(f"/api/v1/actions/{action_id}")
    assert source.status_code == 200 and source.json()["status"] == "Verified", source.text
    saved = client.put(application + "/workflow", json={
        "mode": "Workflow", "nodes": [
            {"id": "start", "kind": "start", "title": "核对输入", "x": 130, "y": 130},
            {"id": "agent", "kind": "agent", "title": "原单据核对", "x": 270, "y": 130,
             "configuration": {
                 "策略": "Function Calling", "模型": state["model_id"], "工具": "query_action",
                 "最大迭代": "3", "指令": "核对原动作 {{start.action_id}} 的来源回执",
             }},
            {"id": "end", "kind": "end", "title": "交付核对结果", "x": 410, "y": 130,
             "configuration": {
                 "输出变量": "total={{start.total}},accepted={{agent.output.accepted}}",
             }},
        ], "edges": [
            {"id": "a", "source_id": "start", "target_id": "agent", "condition": "完成"},
            {"id": "b", "source_id": "agent", "target_id": "end", "condition": "完成"},
        ],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-save",
                "If-Match": f'"{original_workflow["application_revision"]}"'})
    assert saved.status_code == 200, saved.text
    control("set_model_provider_outcome", provider_outcome="Completed")
    calls_before = {item.stem for item in provider_results.glob("*.json")}
    path = application + "/debug-runs"
    variables = {"store_code": "SIMULATED-D03", "total": 42, "action_id": action_id}
    body = {
        "application_revision": saved.json()["application_revision"], "scope": "workflow",
        "scenario": "standard",
        "deadline_at": (datetime.now(UTC) + timedelta(minutes=3)).isoformat(),
        "input": variables,
    }
    command = {**headers, "Idempotency-Key": "SIMULATED-agent-lookup"}
    executed = client.post(path, json=body, headers=command, timeout=30)
    assert executed.status_code == 201, executed.text
    completed = executed.json()
    assert completed["execution_state"] == "Succeeded", completed
    workflow = completed["report"]["workflow"]
    assert workflow["output"] == {"total": 42, "accepted": True}
    node = next(step for step in workflow["steps"] if step["node_id"] == "agent")
    calls = node["output"]["call_ids"]
    assert len(calls) == 2
    assert {item.stem for item in provider_results.glob("*.json")} - calls_before == set(calls)
    (tool,) = node["output"]["tools"]
    assert tool["tool_id"] == "query_action"
    with engine.connect() as connection:
        evidence = connection.execute(text("""
            SELECT result FROM runtime.workflow_tool_observation
              WHERE run_id=:run AND observation_id=:ref
        """), {"run": completed["run_id"], "ref": tool["result_ref"]}).scalar_one()
    assert evidence == source.json()
    replay = client.post(path, json=body, headers=command)
    assert replay.status_code == 201 and replay.json() == completed
    assert all(read_private(provider_results / f"{call}.invocations") == b"1" for call in calls)

    if browser_check is not None:
        browser_check(action_id)
        saved = client.get(application + "/workflow")
        assert saved.status_code == 200, saved.text

    recovery = AgentRecoveryInput("agent", saved.json()["workflow"], variables)
    limited_graph = saved.json()["workflow"]
    agent = next(item for item in limited_graph["nodes"] if item["id"] == "agent")
    agent["configuration"]["最大迭代"] = "1"
    limited = client.put(application + "/workflow", json={**limited_graph, "mode": "Workflow"},
                         headers={**headers, "Idempotency-Key": "SIMULATED-agent-limit-save",
                                  "If-Match": f'"{saved.json()["application_revision"]}"'})
    assert limited.status_code == 200, limited.text
    stopped = client.post(path, json={**body,
        "application_revision": limited.json()["application_revision"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-limit"})
    assert stopped.status_code == 201, stopped.text
    failure = stopped.json()
    assert failure["execution_state"] == "Failed"
    assert failure["report"]["issues"] == [{"path": ["agent"], "keyword": "agent_iteration_limit"}]
    assert failure["report"]["workflow"]["steps"][-1]["state"] == "Pending"
    assert failure["report"]["workflow"]["steps"][1]["output"]["tools"] == []

    for_revocation = client.put(application + "/workflow", json={
        **saved.json()["workflow"], "mode": "Workflow",
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-revoke-save",
                "If-Match": f'"{limited.json()["application_revision"]}"'})
    assert for_revocation.status_code == 200, for_revocation.text
    control("revoke_action_read", text=action_id)
    select_notification_scope(client, state, headers, "SIMULATED-agent-revoked-action-scope")
    rejected = client.post(path, json={
        **body, "application_revision": for_revocation.json()["application_revision"],
    }, headers={
        **headers, "Idempotency-Key": "SIMULATED-agent-revoked-action",
    })
    assert rejected.status_code == 201, rejected.text
    rejected_run = rejected.json()
    assert rejected_run["execution_state"] == "Failed"
    assert rejected_run["report"]["issues"] == [{"path": ["agent"], "keyword": "agent_tool_denied"}]
    assert rejected_run["report"]["workflow"]["steps"][-1]["state"] == "Pending"
    with engine.connect() as connection:
        no_observations = connection.execute(text("""
            SELECT count(*) FROM runtime.workflow_tool_observation WHERE run_id IN (:limit,:denied)
        """), {"limit": failure["run_id"], "denied": rejected_run["run_id"]}).scalar_one()
    assert no_observations == 0

    restored = client.put(application + "/workflow", json={
        **original_workflow["workflow"], "mode": original_workflow["mode"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-next-workflow",
                "If-Match": f'"{for_revocation.json()["application_revision"]}"'})
    assert restored.status_code == 200, restored.text
    control("new_run")
    select_notification_scope(client, state, headers, "SIMULATED-agent-auxiliary-run-scope")
    return restored.json(), recovery


def verify_workflow_agent_v2(
    client: httpx.Client, engine: Engine, state: dict[str, str], application: str,
    original: dict[str, Any], budget_id: str, control_headers: dict[str, str],
) -> tuple[dict[str, Any], AgentRecoveryInput]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}
    prepared = client.post("/__simulation/control", json={
        "operation": "prepare_project_agent_skills", "text": budget_id,
    }, headers=control_headers, timeout=45)
    assert prepared.status_code == 200, prepared.text
    assets = prepared.json()
    select_notification_scope(client, state, headers, "SIMULATED-agent-v2-scope")
    current = client.get(application)
    assert current.status_code == 200, current.text
    definition = current.json()["definition"]
    updated = client.patch(application, json={"definition": {
        **definition, "dependency_versions": [*definition["dependency_versions"], *(
            {"resource_id": assets[f"{kind}_id"], "version": assets[f"{kind}_version"]}
            for kind in ("skill", "profile")
        )],
    }}, headers={**headers, "If-Match": f'"{current.json()["version"]}"',
                 "Idempotency-Key": "SIMULATED-agent-v2-dependencies"})
    assert updated.status_code == 200, updated.text
    graph: dict[str, Any] = {
        "mode": "Workflow", "nodes": [
            {"id": "start", "kind": "start", "title": "核对输入", "x": 130, "y": 130},
            {"id": "planner", "kind": "agent-v2", "title": "编制核查计划", "x": 270, "y": 130,
             "configuration": {"策略": "规划与执行", "模型": state["model_id"],
                               "Skills": f"{assets['skill_id']}@{assets['skill_version']}",
                               "最大迭代": "2", "记忆": "关闭"}},
            {"id": "end", "kind": "end", "title": "交付核查结果", "x": 410, "y": 130,
             "configuration": {
                 "输出变量": "total={{start.total}},accepted={{planner.output.accepted}}",
             }},
        ], "edges": [
            {"id": "a", "source_id": "start", "target_id": "planner", "condition": "完成"},
            {"id": "b", "source_id": "planner", "target_id": "end", "condition": "完成"},
        ],
    }
    saved = client.put(application + "/workflow", json=graph, headers={
        **headers, "If-Match": f'"{updated.json()["revision"]}"',
        "Idempotency-Key": "SIMULATED-agent-v2-graph",
    })
    assert saved.status_code == 200, saved.text
    variables: dict[str, Any] = {"store_code": "SIMULATED-V2", "total": 7}
    body = {
        "application_revision": saved.json()["application_revision"], "scope": "workflow",
        "scenario": "standard", "input": variables,
        "deadline_at": (datetime.now(UTC) + timedelta(minutes=3)).isoformat(),
    }
    path = application + "/debug-runs"
    run_headers = {**headers, "Idempotency-Key": "SIMULATED-agent-v2-run"}
    debug = client.post(path, json=body, headers=run_headers, timeout=40)
    assert debug.status_code == 201, debug.text
    run = debug.json()
    assert run["execution_state"] == "Succeeded", run
    result = run["report"]["workflow"]
    assert result["output"] == {"total": 7, "accepted": True}
    output = result["steps"][1]["output"]
    assert output["skill_revisions"] == [assets["skill_revision_id"]]
    assert "SKILL.md" not in debug.text
    replay = client.post(path, json=body, headers=run_headers, timeout=40)
    assert replay.status_code == 201 and replay.json() == run, replay.text
    history = client.get(path)
    assert history.status_code == 200, history.text
    assert run in history.json()["items"]
    with engine.connect() as connection:
        calls = connection.execute(text("""
            SELECT call_id,send_state,invocation_key FROM metering.model_call
            WHERE run_id=:run ORDER BY invocation_key
        """), {"run": run["run_id"]}).all()
    assert [str(call.call_id) for call in calls] == output["call_ids"]
    assert [(call.send_state, call.invocation_key.rsplit("/", 1)[1]) for call in calls] == [
        ("Sent", "1"), ("Sent", "2"),
    ]
    graph["nodes"][1]["configuration"]["Skills"] = assets["skill_id"] + "@2"
    mismatched = client.put(application + "/workflow", json=graph, headers={
        **headers, "If-Match": f'"{saved.json()["application_revision"]}"',
        "Idempotency-Key": "SIMULATED-agent-v2-mismatch-graph",
    })
    assert mismatched.status_code == 200, mismatched.text
    denied = client.post(path, json={
        **body, "application_revision": mismatched.json()["application_revision"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-v2-mismatch-run"})
    assert denied.status_code == 422, denied.text
    assert denied.json()["code"] == "DEBUG_WORKFLOW_SKILL_VERSION_INVALID"
    restored = client.put(application + "/workflow", json={
        **original["workflow"], "mode": original["mode"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-agent-v2-next-workflow",
                "If-Match": f'"{mismatched.json()["application_revision"]}"'})
    assert restored.status_code == 200, restored.text
    return restored.json(), AgentRecoveryInput("planner", saved.json()["workflow"], variables)


def verify_terminal_agent_rounds(
    client: httpx.Client, engine: Engine, state: dict[str, str], application: str,
    original: dict[str, Any],
    seed: AgentRecoveryInput, control_headers: dict[str, str], provider_results: Path,
    *, browser: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}
    prefix = f"SIMULATED-terminal-{seed.node_id}"
    saved = client.put(application + "/workflow", json={**seed.graph, "mode": "Workflow"},
                       headers={**headers, "Idempotency-Key": f"{prefix}/graph",
                                "If-Match": f'"{original["application_revision"]}"'})
    assert saved.status_code == 200, saved.text
    path = application + "/debug-runs"
    evidence: dict[str, Any] = {}
    if browser is not None:
        configured = client.post("/__simulation/control", json={
            "operation": "set_model_provider_outcome", "provider_outcome": "ResponseLost",
            "provider_iteration": 2,
        }, headers=control_headers)
        assert configured.status_code == 200, configured.text
        previous = {item.stem for item in provider_results.glob("*.json")}
        observed = browser(saved.json()["application_revision"])
        calls = observed["call_ids"]
        assert len(calls) == 2
        assert {item.stem for item in provider_results.glob("*.json")} - previous == set(calls)
        assert all(read_private(provider_results / f"{call}.invocations") == b"1" for call in calls)
        assert read_private(provider_results / f"{calls[-1]}.queries") == b"1"
        with engine.connect() as connection:
            count = connection.scalar(text("""
                SELECT count(*) FROM metering.model_call WHERE run_id=:run
            """), {"run": observed["linked"]})
        assert count == 0
        evidence["browser"] = observed
    scenarios = [
        ("recovered_second", "ResponseLost", 2), ("unsent_second", "NotSent", 2),
    ]
    if seed.node_id == "agent":
        scenarios.extend((
            ("recovered_first", "ResponseLost", 1), ("revoked_tool", "NotSent", 2),
        ))
    for scenario, outcome, iteration in scenarios:
        config = client.post("/__simulation/control", json={
            "operation": "set_model_provider_outcome", "provider_outcome": outcome,
            "provider_iteration": iteration,
        }, headers=control_headers)
        assert config.status_code == 200, config.text
        debug = client.post(path, json={
            "application_revision": saved.json()["application_revision"], "scope": "workflow",
            "scenario": "standard",
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
            "input": seed.variables,
        }, headers={**headers, "Idempotency-Key": f"{prefix}/{scenario}/run"}, timeout=45)
        assert debug.status_code == 201, debug.text
        failed = debug.json()
        assert failed["execution_state"] == "Failed", failed
        original_id = failed["run_id"]
        original_output = failed["report"]["workflow"]["steps"][1]["output"]
        original_calls = original_output["call_ids"]
        assert len(original_calls) == iteration
        last_call = original_calls[-1]
        expected_state = "SendUnknown" if outcome == "ResponseLost" else "NotSent"
        assert original_output["send_state"] == expected_state
        original_url = f"/api/v1/runs/{original_id}"
        original_run = client.get(original_url)
        assert original_run.status_code == 200, original_run.text
        command = {
            "expected_version": original_run.json()["version"], "reason": "继续原 Agent 轮次",
        }
        continuation_headers = {**headers, "Idempotency-Key": f"{prefix}/{scenario}/link"}
        if outcome == "ResponseLost":
            blocked = client.post(f"{original_url}/continuations", json=command,
                                  headers=continuation_headers)
            assert blocked.status_code == 409, blocked.text
            assert blocked.json()["code"] == "DEBUG_CONTINUATION_RECEIPT_REQUIRED"
            receipt_path = f"{path}/{original_id}/calls/{last_call}/original-receipt"
            status = client.get(receipt_path)
            assert status.status_code == 200, status.text
            receipt = client.post(receipt_path, headers={
                **headers, "If-Match": status.headers["ETag"],
                "Idempotency-Key": f"{prefix}/{scenario}/receipt",
            })
            assert receipt.status_code == 200, receipt.text
            assert receipt.json()["call_id"] == last_call
            assert receipt.json()["actual_amount"] == "0.01000000"
            assert read_private(provider_results / f"{last_call}.queries") == b"1"
        configured = client.post("/__simulation/control", json={
            "operation": "set_model_provider_outcome", "provider_outcome": "Completed",
        }, headers=control_headers)
        assert configured.status_code == 200, configured.text
        revoked = scenario == "revoked_tool"
        if revoked:
            disabled = client.post("/__simulation/control", json={
                "operation": "revoke_action_read", "text": seed.variables["action_id"],
            }, headers=control_headers)
            assert disabled.status_code == 200, disabled.text
            select_notification_scope(client, state, headers, f"{prefix}/revoked-scope")
        before = {item.stem for item in provider_results.glob("*.json")}
        linked = client.post(f"{original_url}/continuations", json=command,
                             headers=continuation_headers, timeout=45)
        assert linked.status_code == 202, linked.text
        child = linked.json()
        assert child["resumed_from_run_id"] == original_id
        assert child["execution_state"] == ("Failed" if revoked else "Succeeded"), child
        history = client.get(path, params={"run_id": child["run_id"]})
        assert history.status_code == 200, history.text
        (completed,) = history.json()["items"]
        workflow = completed["report"]["workflow"]
        output = workflow["steps"][1]["output"]
        resumed_calls = output["call_ids"]
        inherited_calls = original_calls if outcome == "ResponseLost" else original_calls[:-1]
        assert resumed_calls[:len(inherited_calls)] == inherited_calls
        new_calls = set(resumed_calls) - set(inherited_calls)
        needs_observation = scenario == "recovered_first"
        if revoked:
            assert completed["report"]["issues"] == [
                {"path": [seed.node_id], "keyword": "agent_tool_denied"},
            ]
            assert workflow["output"] is None and workflow["steps"][-1]["state"] == "Pending"
            assert output["tools"] == [] and resumed_calls == inherited_calls
        else:
            assert workflow["output"] == {"total": seed.variables["total"], "accepted": True}
            assert len(resumed_calls) == 2
            assert len(new_calls) == 2 - len(inherited_calls)
            assert not (new_calls & set(original_calls))
            if needs_observation:
                assert original_output["tools"] == []
                assert len(output["tools"]) == 1
            else:
                assert output["tools"] == original_output["tools"]
        assert output.get("skill_revisions") == original_output.get("skill_revisions")
        assert {item.stem for item in provider_results.glob("*.json")} - before == new_calls
        for call in set(original_calls) | new_calls:
            assert read_private(provider_results / f"{call}.invocations") == b"1"
        with engine.connect() as connection:
            recorded = connection.execute(text("""
                SELECT call_id FROM metering.model_call WHERE run_id=:run
            """), {"run": child["run_id"]}).scalars()
            assert {str(call) for call in recorded} == new_calls
            observations = connection.execute(text("""
                SELECT call_id,observation_id FROM runtime.workflow_tool_observation
                WHERE run_id=:run
            """), {"run": child["run_id"]}).all()
            if needs_observation:
                (observation,) = observations
                assert str(observation.call_id) == original_calls[0]
                assert str(observation.observation_id) == output["tools"][0]["result_ref"]
            else:
                assert observations == []
        unchanged = client.get(original_url).json()
        assert unchanged["execution_state"] == "Failed"
        assert unchanged["version"] == original_run.json()["version"]
        duplicate = client.post(f"{original_url}/continuations", json=command,
                                headers=continuation_headers)
        assert duplicate.status_code == 202 and duplicate.json()["run_id"] == child["run_id"]
        evidence[scenario] = {
            "source": original_id, "linked": child["run_id"], "state": child["execution_state"],
            "source_calls": original_calls, "calls": resumed_calls,
            "tools": output["tools"], "skills": output.get("skill_revisions", []),
        }
    return evidence


def verify_interrupted_agent_rounds(
    client: httpx.Client, engine: Engine, application: str, original: dict[str, Any],
    agent: AgentRecoveryInput, planner: AgentRecoveryInput, control_headers: dict[str, str],
    provider_results: Path, halt: Callable[[], None], restart: Callable[[], None],
    state: dict[str, str], browser_check: Callable[[str, str], None] | None = None,
) -> dict[str, Any]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}
    control = "/__simulation/control"
    granted = client.post(control, json={
        "operation": "grant_action_read", "text": agent.variables["action_id"],
    }, headers=control_headers)
    assert granted.status_code == 200, granted.text
    select_notification_scope(client, state, headers, "SIMULATED-agent-recovery-scope")
    revision = original["application_revision"]
    path = application + "/debug-runs"

    for expected, seed in (
        ("BeforeSend", agent), ("Sending", agent), ("Sent", planner), ("Deadline", agent),
    ):
        key = "SIMULATED-process-agent/" + expected
        bounded = expected == "Deadline"
        before_send = expected == "BeforeSend"
        saved = client.put(application + "/workflow", json={**seed.graph, "mode": "Workflow"},
                           headers={**headers, "Idempotency-Key": key + "/graph",
                                    "If-Match": f'"{revision}"'}, timeout=30)
        assert saved.status_code == 200, saved.text
        revision = saved.json()["application_revision"]
        configured = client.post(control, json={
            "operation": "set_model_provider_outcome",
            "provider_outcome": "Completed" if before_send else "HoldResponse",
            "provider_iteration": 2,
        }, headers=control_headers)
        assert configured.status_code == 200, configured.text
        known = {record.stem for record in provider_results.glob("*.json")}
        with httpx.Client(
            base_url=client.base_url, cookies=client.cookies, trust_env=False, timeout=25,
        ) as requesting, ThreadPoolExecutor(max_workers=1) as executor:
            with engine.begin() as blocker, engine.connect() as observation_gate:
                if before_send:
                    observation_gate.exec_driver_sql(
                        "LOCK TABLE runtime.workflow_tool_observation IN SHARE MODE",
                    )
                running = executor.submit(requesting.post, path, json={
                    "application_revision": revision, "scope": "workflow", "scenario": "standard",
                    "deadline_at": (datetime.now(UTC) + timedelta(seconds=15 if bounded else 120))
                    .isoformat(), "input": seed.variables,
                }, headers={**headers, "Idempotency-Key": key})
                deadline = time.monotonic() + 13
                released = False
                second = None
                while time.monotonic() < deadline:
                    assert not running.done(), running.result().text
                    original_rounds = blocker.execute(text("""
                        SELECT r.run_id,r.deadline_at,j.job_id,j.fence,j.lease_until,
                               c.call_id,c.created_at,c.send_state,o.observation_id
                        FROM runtime.run r JOIN runtime.step s
                          USING(environment_id,organization_id,run_id)
                        JOIN runtime.job j USING(environment_id,organization_id,run_id,step_id)
                        JOIN metering.model_call c
                          USING(environment_id,organization_id,run_id,step_id)
                        LEFT JOIN runtime.workflow_tool_observation o
                          USING(environment_id,organization_id,run_id,step_id,call_id)
                        WHERE r.client_key=:key AND s.node_key=:node AND j.status='Leased'
                        ORDER BY c.invocation_key
                    """), {"key": key, "node": seed.node_id}).all()
                    if before_send and len(original_rounds) == 1:
                        (first,) = original_rounds
                        if first.send_state == "Sent" and not released:
                            blocker.exec_driver_sql("LOCK TABLE metering.model_call IN SHARE MODE")
                            observation_gate.commit()
                            released = True
                        elif first.observation_id is not None:
                            received = {record.stem for record in provider_results.glob("*.json")}
                            assert received - known == {str(first.call_id)}
                            break
                    if len(original_rounds) == 2:
                        assert not before_send
                        first, second = original_rounds
                        assert first.send_state == "Sent"
                        if (provider_results / f"{second.call_id}.json").is_file():
                            if expected == "Sent" and not released:
                                blocker.exec_driver_sql("LOCK TABLE runtime.result IN SHARE MODE")
                                released = True
                                response = client.post(control, json={
                                    "operation": "set_model_provider_outcome",
                                    "provider_outcome": "Completed",
                                }, headers=control_headers)
                                assert response.status_code == 200, response.text
                            elif second.send_state == ("Sent" if expected == "Sent" else "Sending"):
                                break
                    time.sleep(0.05)
                else:
                    pytest.fail(f"Agent 未达到第二轮的 {expected} 中断条件")
                halt()
            with pytest.raises((httpx.RemoteProtocolError, httpx.ReadError)):
                running.result(timeout=10)

        observed = second or first
        assert (first.run_id, first.job_id) == (observed.run_id, observed.job_id)
        assert observed.fence == 1
        assert (first.observation_id is not None) == (seed.node_id == "agent")
        if bounded:
            assert observed.lease_until == observed.deadline_at
        elif not before_send:
            assert observed.lease_until > observed.created_at + timedelta(seconds=30), (
                "第二轮发送前应取得有效的完整租期",
                (observed.lease_until - observed.created_at).total_seconds(),
            )
        restart()
        wait = max(0, (observed.lease_until - datetime.now(UTC)).total_seconds())
        deadline = time.monotonic() + wait + 25
        result: dict[str, Any] | None = None
        while time.monotonic() < deadline:
            history = client.get(path, timeout=20)
            assert history.status_code == 200, history.text
            items: list[dict[str, Any]] = history.json()["items"]
            result = next(item for item in items if item["run_id"] == str(observed.run_id))
            if result["execution_state"] != "Running":
                if bounded:
                    steps: list[dict[str, Any]] = result["report"]["workflow"]["steps"]
                    current = next(step for step in steps if step["node_id"] == seed.node_id)
                    current_output: dict[str, Any] | None = current.get("output")
                    if current_output is None or current_output.get("send_state") != "SendUnknown":
                        time.sleep(0.15)
                        continue
                break
            time.sleep(0.15)
        else:
            pytest.fail(f"重启后未获得 Agent 的 {expected} 终态及原调用: {result}")

        assert result is not None
        report = result["report"]["workflow"]
        node = next(step for step in report["steps"] if step["node_id"] == seed.node_id)
        if second is None:
            assert before_send and node["output"]["call_ids"][0] == str(first.call_id)
            second_id = node["output"]["call_ids"][1]
        else:
            second_id = str(second.call_id)
        call_ids = [str(first.call_id), second_id]
        if bounded:
            assert result["execution_state"] == "Expired" and node["state"] == "Expired"
            assert node["output"] == {"call_id": second_id, "send_state": "SendUnknown"}
        else:
            assert node["output"]["call_ids"] == call_ids
            if expected == "BeforeSend":
                assert result["execution_state"] == "Succeeded"
                assert report["output"] == {"total": 42, "accepted": True}
            elif expected == "Sent":
                assert result["execution_state"] == "Succeeded"
                assert report["output"] == {"total": 7, "accepted": True}
                assert node["output"]["skill_revisions"]
            else:
                assert result["execution_state"] == "Failed"
                assert node["output"]["call_id"] == call_ids[-1]
                assert node["output"]["send_state"] == "SendUnknown"
                assert node["output"]["tools"] == [{
                    "tool_id": "query_action", "result_ref": str(first.observation_id),
                }]
                assert report["steps"][-1]["state"] == "Pending"
        assert {record.stem for record in provider_results.glob("*.json")} - known == set(call_ids)
        assert all(read_private(provider_results / f"{call}.invocations") == b"1"
                   for call in call_ids)
        with engine.connect() as connection:
            attempts = connection.execute(text("""
                SELECT fence,status FROM runtime.step_attempt WHERE job_id=:job ORDER BY fence
            """), {"job": observed.job_id}).all()
            observations = connection.execute(text("""
                SELECT observation_id FROM runtime.workflow_tool_observation WHERE run_id=:run
            """), {"run": observed.run_id}).scalars().all()
        assert observations == ([first.observation_id] if seed.node_id == "agent" else [])
        assert attempts == (
            [(1, "Cancelled")] if bounded else
            [(1, "Expired"), (2, "Failed" if expected == "Sending" else "Succeeded")]
        )
        replay = client.post(f"{path}/{observed.run_id}/resume", headers=headers, timeout=20)
        assert replay.status_code == 200 and replay.json() == result, replay.text
        if bounded:
            receipt_path = f"{path}/{observed.run_id}/calls/{second_id}/original-receipt"
            original_call = client.get(receipt_path, timeout=20)
            assert original_call.status_code == 200, original_call.text
            original_usage = original_call.json()
            assert original_usage["send_state"] == "SendUnknown"
            assert original_usage["actual_amount"] is None
            assert original_usage["reservations"][0]["status"] == "Open"
            command = {**headers, "If-Match": original_call.headers["ETag"],
                       "Idempotency-Key": "SIMULATED-agent-expired-receipt"}
            response = client.post(receipt_path, headers=command, timeout=20)
            assert response.status_code == 200, response.text
            settled = response.json()
            assert settled["call_id"] == second_id and settled["send_state"] == "Sent"
            assert settled["actual_amount"] == "0.01000000"
            assert settled["reservations"][0]["status"] == "Settled"
            repeated = client.post(receipt_path, headers=command, timeout=20)
            assert repeated.status_code == 200 and repeated.json() == settled, repeated.text
            assert read_private(provider_results / f"{second_id}.queries") == b"1"
            assert read_private(provider_results / f"{second_id}.invocations") == b"1"
            latest = client.post(f"{path}/{observed.run_id}/resume", headers=headers, timeout=20)
            assert latest.status_code == 200, latest.text
            expired = latest.json()
            workflow = expired["report"]["workflow"]
            assert expired["execution_state"] == "Expired" and workflow["output"] is None
            assert workflow["steps"][-1]["state"] == "Pending"
            projected = next(step for step in workflow["steps"] if step["node_id"] == seed.node_id)
            assert projected["output"] == {"call_id": second_id, "send_state": "Sent"}
            if browser_check is not None:
                browser_check(str(observed.run_id), second_id)
                assert read_private(provider_results / f"{second_id}.queries") == b"1"

    restored = client.put(application + "/workflow", json={
        **original["workflow"], "mode": original["mode"],
    }, headers={**headers, "Idempotency-Key": "SIMULATED-process-agent/restore-graph",
                "If-Match": f'"{revision}"'}, timeout=30)
    assert restored.status_code == 200, restored.text
    return restored.json()


def verify_model_after_review(
    client: httpx.Client, engine: Engine, state: dict[str, str], application: str,
    workflow: dict[str, Any], control_headers: dict[str, str], provider_results: Path,
    *, continuation_only: bool = False,
) -> dict[str, str]:
    headers = {"Origin": control_headers["Origin"], "X-CSRF-Token": control_headers["X-CSRF-Token"]}
    with engine.connect() as connection:
        permissions = connection.execute(text("""
            SELECT has_table_privilege(
                       'senly_c03_runtime','runtime.workflow_model_identity','INSERT'),
                   has_table_privilege(
                       'senly_c03_runtime','runtime.workflow_model_identity','UPDATE'),
                   has_table_privilege(
                       'senly_fr07_gateway','runtime.workflow_model_identity','SELECT')
        """)).one()
    assert permissions == (True, False, False)
    debug_path, workflow_path = application + "/debug-runs", application + "/workflow"
    graph = workflow["workflow"]
    model = next(node for node in graph["nodes"] if node["id"] == "model")
    terminal = next(node for node in graph["nodes"] if node["id"] == "end")
    terminal["configuration"]["输出变量"] += ",decision={{confirm.decision}}"
    model["configuration"]["User"] = "{{confirm.decision}} · 门店 {{start.store_code}}"
    graph["nodes"].append({
        "id": "confirm", "kind": "human-input", "title": "确认门店调用",
        "x": 210, "y": 230, "configuration": {
            "送达方式": "Web 应用", "接收人": state["secondary_principal_id"],
            "表单": "确认门店 {{start.store_code}}", "处理动作": "批准:approve,退回:reject",
            "等待小时": "1",
        },
    })
    graph["edges"] = [
        {"id": "confirm-input", "source_id": "start", "target_id": "confirm", "condition": "完成"},
        {"id": "after-confirm", "source_id": "confirm", "target_id": "model", "condition": "完成"},
        *[edge for edge in graph["edges"] if edge["source_id"] != "start"],
    ]
    saved = client.put(workflow_path, json={**graph, "mode": "Workflow"}, headers={
        **headers, "Idempotency-Key": "SIMULATED-review-model-workflow",
        "If-Match": f'"{workflow["application_revision"]}"',
    })
    assert saved.status_code == 200, saved.text
    original = saved.json()
    pending: dict[str, dict[str, Any]] = {}
    continuation_evidence: dict[str, str] = {}
    initial_calls = {item.stem for item in provider_results.glob("*.json")}
    scenarios = ("CONTINUED",) if continuation_only else (
        "APPROVE", "REJECT", "CONTINUED", "REVOKED",
    )
    for scenario in scenarios:
        submitted = client.post(debug_path, json={
            "application_revision": original["application_revision"],
            "scope": "workflow", "scenario": "standard",
            "input": {"store_code": "SIMULATED-D03-REVIEW", "total": 42},
            "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
        }, headers={**headers, "Idempotency-Key": f"SIMULATED-review-model/{scenario}"})
        assert submitted.status_code == 201, submitted.text
        waiting = submitted.json()
        assert waiting["execution_state"] == "WaitingHuman"
        assert [step["state"] for step in waiting["report"]["workflow"]["steps"]] == [
            "Succeeded", "WaitingHuman", "Pending", "Pending",
        ]
        pending[scenario] = waiting
    assert {item.stem for item in provider_results.glob("*.json")} == initial_calls
    terminal["configuration"]["输出变量"] = "total={{start.total}}"
    latest = client.put(workflow_path, json={**graph, "mode": "Workflow"}, headers={
        **headers, "Idempotency-Key": "SIMULATED-model-revised-during-review",
        "If-Match": f'"{original["application_revision"]}"',
    })
    assert latest.status_code == 200, latest.text
    enabled = client.post("/__simulation/control", json={
        "operation": "set_model_provider_outcome", "provider_outcome": "Completed",
    }, headers=control_headers)
    assert enabled.status_code == 200, enabled.text
    for scenario, waiting in pending.items():
        decision = "REJECT" if scenario == "REJECT" else "APPROVE"
        source_id = None
        source_version = None
        original_result_ref = None
        if scenario == "CONTINUED":
            source_id = waiting["run_id"]
            run_url = f"/api/v1/runs/{source_id}"
            snapshot = client.get(run_url)
            assert snapshot.status_code == 200, snapshot.text
            cancelled = client.post(f"{run_url}/cancel", json={
                "expected_version": snapshot.json()["version"], "reason": "保留已有调试节点结果",
            }, headers={**headers, "Idempotency-Key": "SIMULATED-model-review-cancel"})
            assert cancelled.status_code == 200, cancelled.text
            terminal_run = cancelled.json()["run"]
            source_version = terminal_run["version"]
            continued = client.post(f"{run_url}/continuations", json={
                "expected_version": source_version, "reason": "继续原修订的模型步骤",
            }, headers={**headers, "Idempotency-Key": "SIMULATED-model-review-continuation"})
            assert continued.status_code == 202, continued.text
            child = continued.json()
            assert child["resumed_from_run_id"] == source_id
            assert child["execution_state"] == "WaitingHuman"
            records = client.get(debug_path, params={"run_id": child["run_id"]})
            assert records.status_code == 200, records.text
            (waiting,) = records.json()["items"]
            assert waiting["session_id"] == pending[scenario]["session_id"]
            prior = pending[scenario]["report"]["workflow"]["steps"][0]
            reused = waiting["report"]["workflow"]["steps"][0]
            assert reused["state"] == "Skipped" and reused["result_ref"] == prior["result_ref"]
            original_result_ref = reused["result_ref"]
        wait_id = next(
            step["wait_id"] for step in waiting["report"]["workflow"]["steps"]
            if step["node_id"] == "confirm"
        )
        prepared = client.post("/__simulation/control", json={
            "operation": "prepare_workflow_debug_reviewer", "text": wait_id,
        }, headers=control_headers)
        assert prepared.status_code == 200, prepared.text
        session_path = provider_results.parent / f"workflow-reviewer-{wait_id}.json"
        reviewer_cookies = json.loads(read_private(session_path))
        reviewer_headers = {
            "Origin": headers["Origin"], "X-CSRF-Token": reviewer_cookies["senly_csrf"],
            "Idempotency-Key": f"SIMULATED-post-review-model/{scenario}",
        }
        with httpx.Client(
            base_url=client.base_url, cookies=reviewer_cookies, trust_env=False,
            timeout=client.timeout,
        ) as reviewer:
            select_notification_scope(
                reviewer, state, reviewer_headers, f"reviewer-model/{scenario}",
            )
            assert reviewer.get(debug_path).status_code == 403
            denied_recovery = reviewer.post(
                f"{debug_path}/{waiting['run_id']}/resume", headers=reviewer_headers,
            )
            assert denied_recovery.status_code == 403
            inspection = reviewer.get(f"/api/v1/runs/{waiting['run_id']}/technical")
            assert inspection.status_code == 200, inspection.text
            assert "session_digest" not in inspection.text
            assert "resume" not in inspection.json()["admission"]["schema_debug"]["workflow"]
            wait_response = reviewer.get(f"/api/v1/runs/{waiting['run_id']}/waits")
            assert wait_response.status_code == 200, wait_response.text
            (wait,) = wait_response.json()["items"]
            step = reviewer.get(f"/api/v1/runs/{waiting['run_id']}/steps/{wait['step_id']}")
            assert step.status_code == 200, step.text
            step_admission = step.json()["checkpoint"]["admission"]
            assert "resume" not in step_admission["schema_debug"]["workflow"]
            body: dict[str, Any] = {
                "decision": {"kind": decision}, "parameter_hash": wait["parameter_hash"],
                "expected_version": wait["version"], "evidence_refs": [],
            }
            path = f"/api/v1/waits/{wait_id}/decisions"
            denied = client.post(path, json=body, headers={**headers, "Idempotency-Key": "denied"})
            assert denied.status_code == 403
            if scenario == "REVOKED":
                revoked = client.post("/__simulation/control", json={
                    "operation": "revoke_model_read", "text": state["model_id"],
                }, headers=control_headers)
                assert revoked.status_code == 200, revoked.text
                select_notification_scope(client, state, headers, "SIMULATED-origin-after-revoked")
                blocked = reviewer.post(path, json=body, headers=reviewer_headers)
                assert blocked.status_code == 403, blocked.text
                unchanged = reviewer.get(f"/api/v1/runs/{waiting['run_id']}/waits")
                assert unchanged.status_code == 200, unchanged.text
                assert unchanged.json()["items"] == [wait]
                continue
            decided = reviewer.post(path, json=body, headers=reviewer_headers, timeout=40.0)
            assert decided.status_code == 201, decided.text
            replay = reviewer.post(path, json=body, headers=reviewer_headers)
            assert replay.status_code == 201 and replay.json() == decided.json()
        lookup = client.get(debug_path, params={"run_id": waiting["run_id"]}, timeout=20)
        assert lookup.status_code == 200, lookup.text
        (current,) = lookup.json()["items"]
        results = current["report"]["workflow"]
        assert results["revision_ref"] == original["workflow_revision_ref"]
        if decision == "REJECT":
            assert current["execution_state"] == "Rejected" and results["output"] is None
            continue
        assert current["execution_state"] == "Succeeded"
        assert results["output"] == {"total": 42, "accepted": True, "decision": "APPROVE"}
        reviewed_step = next(step for step in results["steps"] if step["node_id"] == "confirm")
        assert reviewed_step["decision_ref"] == decided.json()["decision_id"]
        model_step = next(step for step in results["steps"] if step["node_id"] == "model")
        call_id = model_step["output"]["call_id"]
        with engine.connect() as connection:
            attributed = connection.execute(text("""
                SELECT c.executor_id,a.attribution FROM metering.model_call c
                JOIN metering.run_account a USING(environment_id,organization_id,run_id)
                WHERE c.call_id=:call AND c.run_id=:run
            """), {"call": call_id, "run": current["run_id"]}).one()
        assert str(attributed.executor_id) == state["principal_id"]
        assert attributed.attribution["initiator_id"] == state["principal_id"]
        if source_id is not None:
            assert source_version is not None and original_result_ref is not None
            with engine.connect() as connection:
                original_calls = connection.scalar(text(
                    "SELECT count(*) FROM metering.model_call WHERE run_id=:run"
                ), {"run": source_id})
            assert original_calls == 0
            assert read_private(provider_results / f"{call_id}.invocations") == b"1"
            source = client.get(f"/api/v1/runs/{source_id}").json()
            assert source["version"] == source_version
            assert source["execution_state"] == "Cancelled"
            continuation_evidence = {
                "original_run_id": source_id, "linked_run_id": current["run_id"],
                "new_call_id": call_id, "original_result_ref": original_result_ref,
            }
    expected_calls = 1 if continuation_only else 2
    new_calls = {item.stem for item in provider_results.glob("*.json")} - initial_calls
    assert len(new_calls) == expected_calls
    assert continuation_evidence
    return continuation_evidence


@pytest.mark.integration
@pytest.mark.parametrize(
    ("provider_outcome", "expected_result", "expected_run", "expected_send", "expected_amount"),
    [
        ("Completed", "Passed", "Succeeded", "Sent", "0.01000000"),
        ("NotSent", "Failed", "Failed", "NotSent", "0.00000000"),
        ("UsageUnknown", "Unknown", "Failed", "Sent", None),
        ("ResponseLost", "Unknown", "Failed", "SendUnknown", None),
        ("CancelBeforeSend", "NOT_RUN", "Cancelled", "NotSent", None),
        ("HoldResponse", "Unknown", "Cancelled", "Sent", "0.01000000"),
        ("CrashAfterSend", "Unknown", "Failed", "SendUnknown", None),
    ],
    ids=[
        "completed", "not-sent", "usage-unknown", "response-lost",
        "cancelled-before-send", "cancelled-after-send",
        "crash-after-send",
    ],
)
def test_published_model_verification_reaches_original_run_and_provider(
    tmp_path: Path, provider_outcome: str, expected_result: str, expected_run: str,
    expected_send: str, expected_amount: str | None,
) -> None:
    exercise_published_model_verification(
        tmp_path, provider_outcome, expected_result, expected_run, expected_send, expected_amount,
    )


@pytest.mark.integration
def test_terminal_debug_models_continue_using_original_receipts(tmp_path: Path) -> None:
    exercise_published_model_verification(
        tmp_path, "Completed", "Passed", "Succeeded", "Sent", "0.01000000",
        continuation_only=True,
    )


@pytest.mark.integration
def test_workflow_model_recovers_original_run_after_process_exit(tmp_path: Path) -> None:
    exercise_published_model_verification(
        tmp_path, "Completed", "Passed", "Succeeded", "Sent", "0.01000000",
        recovery_only=True,
    )


@pytest.mark.integration
@pytest.mark.parametrize("node_id", ("agent", "planner"))
def test_terminal_debug_agent_continues_using_original_rounds(tmp_path: Path, node_id: str) -> None:
    exercise_published_model_verification(
        tmp_path, "Completed", "Passed", "Succeeded", "Sent", "0.01000000",
        continuation_only=True, terminal_agent=node_id,
    )


def exercise_published_model_verification(
    tmp_path: Path, provider_outcome: str, expected_result: str, expected_run: str,
    expected_send: str, expected_amount: str | None, *, continuation_only: bool = False,
    terminal_agent: str | None = None, recovery_only: bool = False,
) -> None:
    root = Path(__file__).resolve().parents[2]
    environment = dict(os.environ)
    focused = continuation_only or recovery_only

    def record(name: str, command: tuple[str, ...]) -> RecordedCommand:
        return record_command(root, tmp_path, name, command, environment)

    database = ManagedPostgres(root, tmp_path, uuid4(), record)
    try:
        database.start()
        admin = database.url(database.admin)
        environment["SENLY_DATABASE_URL"] = admin.render_as_string(hide_password=False)
        environment["SENLY_TEST_DATABASE_URL"] = environment["SENLY_DATABASE_URL"]
        environment["SENLY_IDENTITY_DATABASE_URL"] = database.url(
            "senly_c08_identity"
        ).render_as_string(hide_password=False)
        require_success(record("migrate", (sys.executable, "-m", "alembic", "upgrade", "head")))
        engine = create_engine(admin, hide_parameters=True)
        try:
            create_runtime_roles(engine, database.database_name)
            with socket.socket() as reservation:
                reservation.bind(("127.0.0.1", 0))
                port = reservation.getsockname()[1]
            origin = "https://localhost:15178"
            output = tmp_path / "simulation"
            provider_results = output / "private/provider-results"
            command = (
                sys.executable, "-m", "deploy.simulation", "--mode", "SIMULATED",
                "--port", str(port), "--web-origin", origin, "--output", str(output),
                "--model-verification",
            )
            with (tmp_path / "service.log").open("w") as log, subprocess.Popen(
                command, cwd=root, env=environment, stdout=log, stderr=subprocess.STDOUT,
            ) as process:
                try:
                    wait_for_service(process, port, 300 if focused else 180)
                    state = json.loads((output / "joint-state.json").read_bytes())
                    browser = json.loads(read_private(output / "private/browser-session.json"))
                    cookies = {item["name"]: item["value"] for item in browser["cookies"]}
                    with httpx.Client(
                        base_url=f"http://127.0.0.1:{port}", cookies=cookies, trust_env=False,
                        timeout=30.0 if focused else 5.0,
                    ) as client:
                        csrf_headers = {"Origin": origin, "X-CSRF-Token": cookies["senly_csrf"]}
                        select_notification_scope(
                            client, state, csrf_headers, "SIMULATED-M03-scope",
                        )
                        control_headers = {
                            **csrf_headers, "X-Simulation-Control": browser["control_secret"],
                        }
                        if provider_outcome == "CancelBeforeSend":
                            configured = client.post(
                                "/__simulation/control",
                                json={"operation": "pause_model_verification"},
                                headers=control_headers,
                            )
                            assert configured.status_code == 200
                        elif provider_outcome != "Completed":
                            simulated = (
                                "HoldResponse" if provider_outcome == "CrashAfterSend"
                                else provider_outcome
                            )
                            configured = client.post(
                                "/__simulation/control",
                                json={"operation": "set_model_provider_outcome",
                                      "provider_outcome": simulated},
                                headers=control_headers,
                            )
                            assert configured.status_code == 200
                        model_path = f"/api/v1/models/{state['model_id']}"
                        listed = client.get(
                            "/api/v1/asset-revisions",
                            params={"kind": "MODEL_VERIFICATION_PROFILE", "status": "Published"},
                        )
                        assert listed.status_code == 200
                        published = listed.json()["items"]
                        assert len(published) == 1, "M03 需要可读取的已发布验证配置"
                        profile_id = published[0]["asset_revision_id"]
                        content = client.get(f"/api/v1/asset-revisions/{profile_id}/content")
                        assert content.status_code == 200
                        profile = content.json()["content"]["content"]
                        model = client.get(model_path).json()
                        assert (profile["model_id"], profile["model_revision"]) == (
                            state["model_id"], model["revision"],
                        )
                        body = {
                            "revision": model["revision"], "profile_ref": profile_id,
                            "input_ref": profile["input_ref"], "scope_ref": profile["scope_ref"],
                            "budget_scope_id": profile["budget_scope_id"],
                        }
                        headers = {
                            **csrf_headers,
                            "Idempotency-Key": "SIMULATED-M03-provider-verification",
                            "If-Match": f'"{model["version"]}"',
                        }
                        started = client.post(model_path + "/verify", json=body, headers=headers)
                        assert started.status_code == 202, started.text
                        verification_id = started.json()["verification_ref"]
                        assert started.json()["verification_state"] == "Pending"
                        repeated = client.post(model_path + "/verify", json=body, headers=headers)
                        assert repeated.status_code == 202, repeated.text
                        held_call: str | None = None
                        if provider_outcome in {"HoldResponse", "CrashAfterSend"}:
                            deadline = time.monotonic() + 10
                            while time.monotonic() < deadline:
                                received = list(provider_results.glob("*.json"))
                                if received:
                                    break
                                time.sleep(0.05)
                            else:
                                raise TimeoutError("供应方未登记原调用")
                            (original_call,) = received
                            held_call = original_call.stem
                            call_path = f"/api/v1/usage/calls/{held_call}"
                            sending = client.get(call_path)
                            assert sending.status_code == 200, sending.text
                            assert sending.json()["send_state"] == "Sending"
                        if provider_outcome == "CrashAfterSend":
                            process.kill()
                            process.wait(timeout=30)
                            process = subprocess.Popen(
                                (*command, "--resume"), cwd=root, env=environment,
                                stdout=log, stderr=subprocess.STDOUT,
                            )
                            wait_for_service(process, port, 60)
                        if provider_outcome in {"CancelBeforeSend", "HoldResponse"}:
                            pending = client.get(model_path + "/verifications").json()[0]
                            run_path = f"/api/v1/runs/{pending['run_id']}"
                            run = client.get(run_path)
                            assert run.status_code == 200, run.text
                            cancel_headers = {
                                **csrf_headers, "Idempotency-Key": "SIMULATED-M03-cancel",
                            }
                            cancel_body = {
                                "expected_version": run.json()["version"],
                                "reason": "取消尚未发送的验证任务",
                            }
                            cancelled = client.post(
                                run_path + "/cancel", headers=cancel_headers, json=cancel_body,
                            )
                            assert cancelled.status_code == 200, cancelled.text
                            assert cancelled.json()["run"]["execution_state"] == expected_run
                            same_cancel = client.post(
                                run_path + "/cancel", headers=cancel_headers, json=cancel_body,
                            )
                            assert same_cancel.status_code == 200
                            assert not same_cancel.json()["changed"]
                            if provider_outcome == "HoldResponse":
                                released = client.post(
                                    "/__simulation/control",
                                    json={"operation": "set_model_provider_outcome",
                                          "provider_outcome": "Completed"},
                                    headers=control_headers,
                                )
                                assert released.status_code == 200
                        wait_seconds = 55 if provider_outcome == "CrashAfterSend" else 20
                        deadline = time.monotonic() + wait_seconds
                        while time.monotonic() < deadline:
                            assert process.poll() is None, "验证 Worker 退出，见 service.log"
                            history = client.get(model_path + "/verifications")
                            assert history.status_code == 200, history.text
                            records = history.json()
                            assert len(records) == 1
                            result = records[0]
                            if result["status"] != "Pending":
                                break
                            time.sleep(0.25)
                        else:
                            raise TimeoutError("原验证步骤未取得供应方回执")
                        assert result["verification_id"] == verification_id
                        assert result["status"] == expected_result, result
                        if provider_outcome == "CancelBeforeSend":
                            assert result["call_ids"] == []
                            assert result["result_ref"] is None
                            assert result["error"]["code"] == "MODEL_VERIFICATION_CANCELLED"
                            assert all(item["status"] == "NOT_RUN" for item in result["checks"])
                            assert client.get(model_path).json()["verification_state"] == "NOT_RUN"
                            assert not list(provider_results.glob("*.json"))
                            return
                        if provider_outcome == "HoldResponse":
                            assert held_call is not None
                            assert result["call_ids"] == [held_call]
                            assert result["error"]["code"] == "MODEL_VERIFICATION_CANCELLED"
                            assert result["result_ref"] is None
                            receipt = client.get(f"/api/v1/usage/calls/{held_call}")
                            assert receipt.status_code == 200, receipt.text
                            assert receipt.json()["send_state"] == expected_send
                            assert receipt.json()["actual_amount"] == expected_amount
                            assert receipt.json()["reservations"][0]["status"] == "Settled"
                            run = client.get(f"/api/v1/runs/{result['run_id']}")
                            assert run.json()["execution_state"] == expected_run
                            return
                        (call_id,) = result["call_ids"]
                        check_statuses = {
                            item["check_id"]: item["status"] for item in result["checks"]
                        }
                        identity_status = (
                            "Unknown" if provider_outcome == "CrashAfterSend" else "Passed"
                        )
                        assert check_statuses["identity"] == identity_status
                        assert check_statuses["capability"] == identity_status
                        unknown_send = provider_outcome in {"ResponseLost", "CrashAfterSend"}
                        outcome_endpoints = {
                            "NotSent": "Failed", "ResponseLost": "Unknown",
                            "CrashAfterSend": "Unknown",
                        }
                        assert check_statuses["endpoint"] == outcome_endpoints.get(
                            provider_outcome, "Passed",
                        )
                        assert check_statuses["usage"] == (
                            "Unknown" if provider_outcome == "UsageUnknown" or unknown_send
                            else "Passed"
                        )
                        run_path = f"/api/v1/runs/{result['run_id']}"
                        run = client.get(run_path)
                        assert run.status_code == 200, run.text
                        assert run.json()["execution_state"] == expected_run
                        original_result = client.get(f"/api/v1/results/{result['result_ref']}")
                        assert original_result.status_code == 200, original_result.text
                        assert original_result.json()["content"] == result
                        call_path = f"/api/v1/usage/calls/{call_id}"
                        usage = client.get(call_path)
                        assert usage.status_code == 200, usage.text
                        receipt = usage.json()
                        assert (receipt["call_id"], receipt["run_id"]) == (
                            call_id, result["run_id"],
                        )
                        assert receipt["configuration"]["model_revision"] == body["revision"]
                        assert receipt["configuration"]["pricing_version"] == (
                            profile["pricing"]["pricing_version"]
                        )
                        assert (
                            receipt["attribution"]["initiator_employee_id"] == state["principal_id"]
                        )
                        assert receipt["actual_amount"] == expected_amount
                        assert receipt["send_state"] == expected_send
                        if provider_outcome == "Completed":
                            assert result["error"] is None
                            current = client.get(model_path).json()
                            enabled = client.post(model_path + "/enable", json={
                                "revision": current["revision"],
                                "verification_ref": verification_id,
                                "scope_ref": profile["scope_ref"],
                                "policy_ref": profile["configuration"]["data_policy_ref"],
                                "reason": "SIMULATED启用已验证的模型修订",
                            }, headers={
                                **csrf_headers, "If-Match": f'"{current["version"]}"',
                                "Idempotency-Key": "SIMULATED-debug-model-enable",
                            })
                            assert enabled.status_code == 200, enabled.text
                            preparation_timeout = 120.0 if focused else 45.0
                            prepared = client.post("/__simulation/control", json={
                                "operation": "prepare_project_model_debug",
                                "text": profile["budget_scope_id"],
                            }, headers=control_headers, timeout=preparation_timeout)
                            assert prepared.status_code == 200, prepared.text
                            project = prepared.json()
                            select_notification_scope(
                                client, state, csrf_headers, "SIMULATED-model-debug-scope",
                            )
                            application = f"/api/v1/applications/{project['application_id']}"
                            workflow = client.put(application + "/workflow", json={
                                "mode": "Workflow",
                                "nodes": [
                                    {"id": "start", "kind": "start", "title": "门店输入",
                                     "x": 130, "y": 130},
                                    {"id": "model", "kind": "llm", "title": "整理门店信息",
                                     "x": 270, "y": 130, "configuration": {
                                         "System": "校验门店资料",
                                         "User": "门店 {{start.store_code}}",
                                         "温度": "0.25", "输出格式": "JSON Schema",
                                         "结构": json.dumps({
                                             "type": "object", "required": ["accepted"],
                                             "properties": {"accepted": {"type": "boolean"}},
                                         }),
                                     }},
                                    {"id": "end", "kind": "end", "title": "交付原回执",
                                     "x": 410, "y": 130, "configuration": {
                                         "输出变量": (
                                             "total={{start.total}},accepted={{model.output.accepted}}"
                                         ),
                                     }},
                                ],
                                "edges": [
                                    {"id": "a", "source_id": "start", "target_id": "model",
                                     "condition": "完成"},
                                    {"id": "b", "source_id": "model", "target_id": "end",
                                     "condition": "完成"},
                                ],
                            }, headers={
                                **csrf_headers, "Idempotency-Key": "SIMULATED-model-debug-graph",
                                "If-Match": f'"{project["application_revision"]}"',
                            })
                            assert workflow.status_code == 200, workflow.text
                            if terminal_agent is not None:
                                if terminal_agent == "agent":
                                    saved, seed = verify_workflow_agent(
                                        client, engine, state, application, workflow.json(),
                                        control_headers, provider_results,
                                    )
                                    granted = client.post("/__simulation/control", json={
                                        "operation": "grant_action_read",
                                        "text": seed.variables["action_id"],
                                    }, headers=control_headers)
                                    assert granted.status_code == 200, granted.text
                                    select_notification_scope(
                                        client, state, csrf_headers, "SIMULATED-terminal-tool",
                                    )
                                else:
                                    saved, seed = verify_workflow_agent_v2(
                                        client, engine, state, application, workflow.json(),
                                        profile["budget_scope_id"], control_headers,
                                    )
                                def check_continuation_browser(revision: str) -> dict[str, Any]:
                                    node = next(item for item in seed.graph["nodes"]
                                                if item["id"] == seed.node_id)
                                    proof = tmp_path / "terminal-agent-browser.json"
                                    browser_env = {
                                        **environment,
                                        "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                        "SENLY_C05_WEB_BUILD": environment.get(
                                            "SENLY_C05_WEB_BUILD", str(root / "apps/web/dist/app"),
                                        ),
                                        "SENLY_AGENT_CONTINUATION": json.dumps({
                                            "project": project["project_id"],
                                            "application": project["application_id"],
                                            "revision": revision,
                                            "node": {"id": node["id"], "title": node["title"]},
                                            "variables": seed.variables, "evidence": str(proof),
                                        }),
                                    }
                                    require_success(record_command(
                                        root, tmp_path, "continuation-browser", (
                                            "node", "--test",
                                            "tests/web/project-debug-agent-continuation.check.mjs",
                                        ), browser_env,
                                    ))
                                    return json.loads(read_private(proof))

                                rounds = verify_terminal_agent_rounds(
                                    client, engine, state, application, saved, seed,
                                    control_headers, provider_results,
                                    browser=(check_continuation_browser if environment.get(
                                        "SENLY_AGENT_CONTINUATION_BROWSER",
                                    ) else None),
                                )
                                write_private(tmp_path / "terminal-agent-rounds.json",
                                              json.dumps(rounds).encode())
                                return
                            debug_request = {
                                "application_revision": workflow.json()["application_revision"],
                                "input": {"store_code": "SIMULATED-D03", "total": 42},
                                "scope": "workflow", "scenario": "standard",
                                "deadline_at": (
                                    datetime.now(UTC) + timedelta(minutes=2)
                                ).isoformat(),
                            }
                            debug_headers = {
                                **csrf_headers, "Idempotency-Key": "SIMULATED-model-debug-run",
                            }
                            debug_path = application + "/debug-runs"

                            def halt_workflow_process() -> None:
                                process.kill()
                                process.wait(timeout=30)

                            def restart_workflow_process() -> None:
                                nonlocal process
                                process = subprocess.Popen(
                                    (*command, "--resume"), cwd=root, env=environment,
                                    stdout=log, stderr=subprocess.STDOUT,
                                )
                                wait_for_service(process, port, 120)

                            if recovery_only:
                                recovery = verify_interrupted_workflow_model(
                                    client, engine, debug_path, debug_request, control_headers,
                                    provider_results, halt_workflow_process,
                                    restart_workflow_process, state, csrf_headers,
                                )
                                write_private(tmp_path / "workflow-model-recovery.json",
                                              json.dumps(recovery).encode())
                                return
                            configured = client.post("/__simulation/control", json={
                                "operation": "set_model_provider_outcome",
                                "provider_outcome": (
                                    "Completed" if continuation_only else "HoldResponse"
                                ),
                            }, headers=control_headers)
                            assert configured.status_code == 200, configured.text
                            if continuation_only:
                                debug = client.post(
                                    debug_path, json=debug_request, headers=debug_headers,
                                )
                            else:
                                with httpx.Client(
                                    base_url=client.base_url, cookies=cookies,
                                    trust_env=False, timeout=15.0,
                                ) as requesting, ThreadPoolExecutor(max_workers=1) as executor:
                                    running = executor.submit(
                                        requesting.post, debug_path,
                                        json=debug_request, headers=debug_headers,
                                    )
                                    deadline = time.monotonic() + 10
                                    while time.monotonic() < deadline:
                                        if len(list(provider_results.glob("*.json"))) == 2:
                                            break
                                        assert not running.done(), running.result().text
                                        time.sleep(0.05)
                                    else:
                                        raise TimeoutError("工作流模型请求未到达供应方")
                                    pending_history = client.get(debug_path)
                                    assert pending_history.status_code == 200, pending_history.text
                                    (pending_debug,) = pending_history.json()["items"]
                                    assert pending_debug["execution_state"] == "Running"
                                    live_resume = client.post(
                                        f"{debug_path}/{pending_debug['run_id']}/resume",
                                        headers=csrf_headers,
                                    )
                                    assert live_resume.status_code == 200, live_resume.text
                                    assert live_resume.json() == pending_debug
                                    duplicate = client.post(
                                        debug_path, json=debug_request, headers=debug_headers,
                                    )
                                    assert duplicate.status_code == 201, duplicate.text
                                    assert duplicate.json() == pending_debug
                                    released = client.post("/__simulation/control", json={
                                        "operation": "set_model_provider_outcome",
                                        "provider_outcome": "Completed",
                                    }, headers=control_headers)
                                    assert released.status_code == 200, released.text
                                    debug = running.result(timeout=10)
                            assert debug.status_code == 201, debug.text
                            original = debug.json()
                            assert original["execution_state"] == "Succeeded", original
                            debug_result = original["report"]["workflow"]
                            assert debug_result["output"] == {"total": 42, "accepted": True}
                            node = next(
                                step for step in debug_result["steps"] if step["node_id"] == "model"
                            )
                            model_call = node["output"]["call_id"]
                            assert node["state"] == "Succeeded"
                            assert client.get(debug_path).json()["items"] == [original]
                            repeated = client.post(
                                debug_path, json=debug_request, headers=debug_headers,
                            )
                            assert repeated.status_code == 201 and repeated.json() == original
                            assert {path.stem for path in provider_results.glob("*.json")} == {
                                call_id, model_call,
                            }
                            assert node["input"] == {"start.store_code": "SIMULATED-D03"}
                            assert node["output"]["output"]["mode"] == "SIMULATED"
                            configured = client.post("/__simulation/control", json={
                                "operation": "set_model_provider_outcome",
                                "provider_outcome": "ResponseLost",
                            }, headers=control_headers)
                            assert configured.status_code == 200, configured.text
                            unknown_headers = {
                                **debug_headers, "Idempotency-Key": "SIMULATED-model-debug-unknown",
                            }
                            failed = client.post(
                                debug_path, json=debug_request, headers=unknown_headers,
                            )
                            assert failed.status_code == 201, failed.text
                            unknown = failed.json()
                            assert unknown["execution_state"] == "Failed"
                            assert unknown["report"]["issues"] == [
                                {"path": ["model"], "keyword": "model_send_unknown"},
                            ]
                            assert [
                                step["state"] for step in unknown["report"]["workflow"]["steps"]
                            ] == ["Succeeded", "Failed", "Pending"]
                            replay_unknown = client.post(
                                debug_path, json=debug_request, headers=unknown_headers,
                            )
                            assert replay_unknown.status_code == 201
                            assert replay_unknown.json() == unknown
                            sent = {path.stem for path in provider_results.glob("*.json")}
                            (unknown_call,) = sent - {call_id, model_call}
                            assert unknown["report"]["workflow"]["steps"][1]["output"] == {
                                "call_id": unknown_call, "send_state": "SendUnknown",
                            }
                            with engine.connect() as connection:
                                accounting = connection.execute(text("""
                                    SELECT send_state,run_id FROM metering.model_call
                                    WHERE call_id=:call_id
                                """), {"call_id": unknown_call}).one()
                            assert (accounting.send_state, str(accounting.run_id)) == (
                                "SendUnknown", unknown["run_id"],
                            )
                            failed_run_url = f"/api/v1/runs/{unknown['run_id']}"
                            latest_failed = client.get(failed_run_url)
                            assert latest_failed.status_code == 200, latest_failed.text
                            continued_url = failed_run_url + "/continuations"
                            continuation_headers = {
                                **csrf_headers, "Idempotency-Key": "SIMULATED-D03-continuation",
                            }
                            continuation_body = {
                                "expected_version": latest_failed.json()["version"],
                                "reason": "取得原调用回执后完成剩余步骤",
                            }
                            unresolved = client.post(
                                continued_url, json=continuation_body, headers=continuation_headers,
                            )
                            assert unresolved.status_code == 409, unresolved.text
                            assert unresolved.json()["code"] == (
                                "DEBUG_CONTINUATION_RECEIPT_REQUIRED"
                            )
                            recovery = (
                                f"{debug_path}/{unknown['run_id']}/calls/"
                                f"{unknown_call}/original-receipt"
                            )
                            original_call = client.get(recovery, headers=csrf_headers)
                            assert original_call.status_code == 200, original_call.text
                            before = original_call.json()
                            assert before["send_state"] == "SendUnknown"
                            assert before["actual_amount"] is None
                            assert before["reservations"][0]["status"] == "Open"
                            lookup_headers = {
                                **csrf_headers,
                                "Idempotency-Key": "SIMULATED-D03-original-receipt",
                                "If-Match": f'"{before["version"]}"',
                            }
                            wrong_run = recovery.replace(unknown["run_id"], original["run_id"])
                            assert client.post(wrong_run, headers=lookup_headers).status_code == 404
                            looked_up = client.post(recovery, headers=lookup_headers)
                            assert looked_up.status_code == 200, looked_up.text
                            workflow_receipt = looked_up.json()
                            assert (workflow_receipt["call_id"], workflow_receipt["run_id"]) == (
                                unknown_call, unknown["run_id"],
                            )
                            assert workflow_receipt["send_state"] == "Sent"
                            assert workflow_receipt["actual_amount"] == "0.01000000"
                            assert workflow_receipt["reservations"][0]["status"] == "Settled"
                            replay_receipt = client.post(recovery, headers=lookup_headers)
                            assert replay_receipt.status_code == 200
                            assert replay_receipt.json() == workflow_receipt
                            stale = client.post(recovery, headers={
                                **lookup_headers, "Idempotency-Key": "SIMULATED-D03-stale-receipt",
                            })
                            assert stale.status_code == 409
                            assert read_private(
                                provider_results / f"{unknown_call}.queries"
                            ) == b"1"
                            assert read_private(
                                provider_results / f"{unknown_call}.invocations"
                            ) == b"1"
                            assert unknown in client.get(debug_path).json()["items"]
                            reported = client.get(failed_run_url)
                            assert reported.status_code == 200, reported.text
                            original_terminal = reported.json()
                            continuation_body["expected_version"] = original_terminal["version"]
                            linked = client.post(
                                continued_url, json=continuation_body, headers=continuation_headers,
                            )
                            assert linked.status_code == 202, linked.text
                            continuation = linked.json()
                            assert continuation["resumed_from_run_id"] == unknown["run_id"]
                            assert continuation["execution_state"] == "Succeeded"
                            readback = client.get(
                                debug_path, params={"run_id": continuation["run_id"]},
                            )
                            assert readback.status_code == 200, readback.text
                            (completed_debug,) = readback.json()["items"]
                            completed_workflow = completed_debug["report"]["workflow"]
                            assert completed_workflow["output"] == (
                                original["report"]["workflow"]["output"]
                            )
                            reused_call = completed_workflow["steps"][1]["output"]["call_id"]
                            assert reused_call == unknown_call
                            assert {path.stem for path in provider_results.glob("*.json")} == sent
                            assert read_private(
                                provider_results / f"{unknown_call}.invocations",
                            ) == b"1"
                            assert read_private(
                                provider_results / f"{unknown_call}.queries",
                            ) == b"1"
                            with engine.connect() as connection:
                                child_calls = connection.scalar(text(
                                    "SELECT count(*) FROM metering.model_call WHERE run_id=:run"
                                ), {"run": continuation["run_id"]})
                            assert child_calls == 0
                            original_usage = client.get(recovery, headers=csrf_headers).json()
                            assert original_usage["actual_amount"] == "0.01000000"
                            assert original_usage["run_id"] == unknown["run_id"]
                            unchanged = client.get(failed_run_url).json()
                            assert unchanged["version"] == original_terminal["version"]
                            assert unchanged["execution_state"] == "Failed"
                            if continuation_only:
                                first_send = verify_model_after_review(
                                    client, engine, state, application, workflow.json(),
                                    control_headers, provider_results, continuation_only=True,
                                )
                                write_private(tmp_path / "terminal-model-continuations.json",
                                              json.dumps({
                                    "first_send": first_send,
                                    "reconciled": {
                                        "original_run_id": unknown["run_id"],
                                        "linked_run_id": continuation["run_id"],
                                        "call_id": unknown_call,
                                        "actual_amount": original_usage["actual_amount"],
                                        "provider_invocations": 1, "provider_queries": 1,
                                    },
                                }).encode())
                                return

                            def check_agent_browser(action_id: str) -> None:
                                browser_environment = {
                                    **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                    "SENLY_D03_AGENT_SCOPE": json.dumps({
                                        "project_id": project["project_id"],
                                        "application_id": project["application_id"],
                                        "action_id": action_id,
                                    }),
                                }
                                require_success(record_command(
                                    root, tmp_path, "agent-browser", (
                                        "node", "--test", "tests/web/project-debug-agent.check.mjs",
                                    ), browser_environment,
                                ))

                            def check_structured_browser(aggregation: bool = False) -> None:
                                browser_environment = {
                                    **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                    "SENLY_D03_STRUCTURED_SCOPE": json.dumps({
                                        "project_id": project["project_id"],
                                        "application_id": project["application_id"],
                                        "aggregation": aggregation,
                                    }),
                                }
                                check_id = (
                                    "aggregation-browser" if aggregation
                                    else "structured-model-browser"
                                )
                                require_success(record_command(
                                    root, tmp_path, check_id, (
                                        "node", "--test",
                                        "tests/web/project-debug-structured.check.mjs",
                                    ), browser_environment,
                                ))

                            def check_variables_browser() -> None:
                                browser_environment = {
                                    **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                    "SENLY_F09_SCOPE": json.dumps({
                                        "project_id": project["project_id"],
                                        "application_id": project["application_id"],
                                    }),
                                }
                                require_success(record_command(
                                    root, tmp_path, "f09-browser", (
                                        "node", "--test",
                                        "tests/web/project-workflow-variables.check.mjs",
                                    ), browser_environment,
                                ))

                            def check_session_browser() -> None:
                                browser_environment = {
                                    **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                    "SENLY_D03_SESSION_SCOPE": json.dumps({
                                        "project_id": project["project_id"],
                                        "application_id": project["application_id"],
                                    }),
                                }
                                require_success(record_command(
                                    root, tmp_path, "session-browser", (
                                        "node", "--test",
                                        "tests/web/project-workflow-session.check.mjs",
                                    ), browser_environment,
                                ))

                            latest_workflow = verify_workflow_variables(
                                client, application, workflow.json(), csrf_headers,
                                state["principal_id"], state["organization_id"],
                                check_variables_browser
                                if environment.get("SENLY_F09_BROWSER") == "1" else None,
                            )
                            latest_workflow = verify_workflow_session_assignments(
                                client, engine, state, application, latest_workflow, csrf_headers,
                                control_headers, provider_results.parent, check_session_browser
                                if environment.get("SENLY_D03_SESSION_BROWSER") == "1" else None,
                            )
                            latest_workflow = verify_workflow_aggregation(
                                client, application, latest_workflow, csrf_headers,
                                (lambda: check_structured_browser(aggregation=True))
                                if environment.get("SENLY_D03_AGGREGATION_BROWSER") == "1"
                                else None,
                            )
                            latest_workflow = verify_structured_model_nodes(
                                client, engine, application, latest_workflow, control_headers,
                                check_structured_browser
                                if environment.get("SENLY_D03_STRUCTURED_BROWSER") == "1" else None,
                            )
                            latest_workflow, agent_recovery = verify_workflow_agent(
                                client, engine, state, application, latest_workflow,
                                control_headers, provider_results,
                                check_agent_browser if environment.get("SENLY_D03_AGENT_BROWSER")
                                == "1" else None,
                            )
                            latest_workflow, planner_recovery = verify_workflow_agent_v2(
                                client, engine, state, application, latest_workflow,
                                profile["budget_scope_id"], control_headers,
                            )
                            debug_request["application_revision"] = latest_workflow[
                                "application_revision"
                            ]

                            if environment.get("SENLY_D03_RECEIPT_BROWSER") == "1":
                                configured = client.post("/__simulation/control", json={
                                    "operation": "set_model_provider_outcome",
                                    "provider_outcome": "ResponseLost",
                                }, headers=control_headers)
                                assert configured.status_code == 200, configured.text
                                browser_run = client.post(debug_path, json=debug_request, headers={
                                    **csrf_headers,
                                    "Idempotency-Key": "SIMULATED-D03-browser-receipt",
                                })
                                assert browser_run.status_code == 201, browser_run.text
                                pending = browser_run.json()
                                assert pending["execution_state"] == "Failed"
                                browser_call = pending["report"]["workflow"]["steps"][1]["output"][
                                    "call_id"
                                ]
                                browser_environment = {
                                    **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                    "SENLY_D03_RECEIPT_SCOPE": json.dumps({
                                        "project_id": project["project_id"],
                                        "application_id": project["application_id"],
                                        "run_id": pending["run_id"], "call_id": browser_call,
                                    }),
                                }
                                require_success(record_command(
                                    root, tmp_path, "browser", (
                                        "node", "--test",
                                        "tests/web/project-debug-receipt.check.mjs",
                                    ), browser_environment,
                                ))
                                assert read_private(
                                    provider_results / f"{browser_call}.queries"
                                ) == b"1"

                            def check_expired_browser(run_id: str, call_id: str) -> None:
                                browser_environment = {
                                    **environment, "SENLY_C05_SIMULATION_OUTPUT": str(output),
                                    "SENLY_D03_RECEIPT_SCOPE": json.dumps({
                                        "project_id": project["project_id"],
                                        "application_id": project["application_id"],
                                        "run_id": run_id, "call_id": call_id,
                                        "settled_expiry": True,
                                    }),
                                }
                                require_success(record_command(
                                    root, tmp_path, "expired-receipt-browser", (
                                        "node", "--test",
                                        "tests/web/project-debug-receipt.check.mjs",
                                    ), browser_environment,
                                ))

                            latest_workflow = verify_interrupted_agent_rounds(
                                client, engine, application, latest_workflow,
                                agent_recovery, planner_recovery, control_headers, provider_results,
                                halt_workflow_process, restart_workflow_process, state,
                                check_expired_browser if environment.get(
                                    "SENLY_D03_EXPIRED_RECEIPT_BROWSER",
                                ) == "1" else None,
                            )
                            debug_request["application_revision"] = latest_workflow[
                                "application_revision"
                            ]
                            verify_interrupted_workflow_model(
                                client, engine, debug_path, debug_request, control_headers,
                                provider_results, halt_workflow_process, restart_workflow_process,
                                state, csrf_headers,
                            )
                            verify_model_after_review(
                                client, engine, state, application, latest_workflow,
                                control_headers, provider_results,
                            )
                        else:
                            assert result["error"]["related_refs"] == [call_id]
                            assert result["error"]["retryable"] is False
                        reservation_statuses = {
                            "Completed": "Settled", "NotSent": "Released",
                            "UsageUnknown": "Open", "ResponseLost": "Open",
                            "CrashAfterSend": "Open",
                        }
                        reservations = [item["status"] for item in receipt["reservations"]]
                        assert reservations == [reservation_statuses[provider_outcome]]
                        if provider_outcome == "NotSent" or unknown_send:
                            assert receipt["native_usage"] == []
                            if provider_outcome == "CrashAfterSend":
                                assert call_id == held_call
                                assert len(list(provider_results.glob("*.json"))) == 1
                        else:
                            assert receipt["native_usage"][0]["source_field"] == "request_count"
                            assert receipt["native_usage"][0]["quantity"] == (
                                "1" if provider_outcome == "Completed" else None
                            )
                        with engine.connect() as connection:
                            rows = connection.execute(
                                text(
                                    "SELECT c.call_id,c.send_state,c.step_id,c.executor_id,"
                                    "a.attribution FROM metering.model_call c "
                                    "JOIN metering.run_account a "
                                    "USING(environment_id,organization_id,run_id) "
                                    "WHERE environment_id=:environment AND organization_id="
                                    ":organization AND run_id=:run"
                                ),
                                {
                                    "environment": state["environment_id"],
                                    "organization": state["organization_id"],
                                    "run": result["run_id"],
                                },
                            ).all()
                            assert [(str(row.call_id), row.send_state) for row in rows] == [
                                (call_id, expected_send)
                            ]
                            assert rows[0].attribution["initiator_id"] == state["principal_id"]
                            assert str(rows[0].executor_id) != state["principal_id"]
                        assert client.get(f"/api/v1/usage/calls/{uuid4()}").status_code == 403
                        with httpx.Client(base_url=client.base_url, trust_env=False) as anonymous:
                            assert anonymous.get(call_path).status_code == 401
                        if provider_outcome == "ResponseLost":
                            original_path = call_path + "/original-receipt"
                            lookup_headers = {
                                **csrf_headers,
                                "Idempotency-Key": "SIMULATED-M03-original-receipt",
                                "If-Match": f'"{receipt["version"]}"',
                            }
                            assert client.post(
                                original_path,
                                headers={
                                    **lookup_headers,
                                    "If-Match": '"999999"',
                                    "Idempotency-Key": "SIMULATED-M03-stale-original",
                                },
                            ).status_code == 409
                            reconciled = client.post(original_path, headers=lookup_headers)
                            assert reconciled.status_code == 200, reconciled.text
                            settled = reconciled.json()
                            assert reconciled.headers["etag"] == f'"{settled["version"]}"'
                            assert settled["call_id"] == call_id
                            assert settled["run_id"] == result["run_id"]
                            assert settled["send_state"] == "Sent"
                            assert settled["usage_state"] == "Known"
                            assert settled["actual_amount"] == "0.01000000"
                            assert settled["reservations"][0]["status"] == "Settled"
                            assert client.get(call_path).json() == settled
                            assert client.get(run_path).json()["execution_state"] == expected_run
                            rerun = client.post(original_path, headers=lookup_headers)
                            assert rerun.status_code == 200 and rerun.json() == settled
                            assert client.post(
                                original_path, headers={**lookup_headers, "If-Match": '"999999"'},
                            ).status_code == 409
                            assert client.get(model_path + "/verifications").json() == [result]
                            assert len(list(provider_results.glob("*.json"))) == 1
                        switched = client.post(
                            "/__simulation/control", json={"operation": "switch_secondary"},
                            headers=control_headers,
                        )
                        assert switched.status_code == 200
                        secondary = json.loads(
                            read_private(output / "private/browser-session.json")
                        )
                        secondary_cookies = {
                            item["name"]: item["value"] for item in secondary["cookies"]
                        }
                        client.cookies.update(secondary_cookies)
                        secondary_headers = {
                            "Origin": origin, "X-CSRF-Token": secondary_cookies["senly_csrf"],
                        }
                        select_notification_scope(
                            client, state, secondary_headers, "SIMULATED-U04-secondary-scope",
                        )
                        assert client.get(call_path).status_code == 403
                        if provider_outcome == "ResponseLost":
                            assert client.post(
                                call_path + "/original-receipt",
                                headers={
                                    **secondary_headers,
                                    "Idempotency-Key": "SIMULATED-M03-secondary-original",
                                    "If-Match": f'"{receipt["version"]}"',
                                },
                            ).status_code == 403
                            assert read_private(provider_results / f"{call_id}.queries") == b"1"
                finally:
                    if process.poll() is None:
                        process.terminate()
                    process.wait(timeout=30)
        finally:
            engine.dispose()
    finally:
        database.stop()
