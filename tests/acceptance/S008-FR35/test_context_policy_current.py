from typing import Any

from sqlalchemy import text


def test_saved_policy_becomes_current_in_same_scope(context: Any) -> None:
    response = context.client.post(
        "/api/v1/context/data-processing-policy",
        json={
            "processing_region": "SIMULATED区域",
            "provider": "SIMULATED提供方",
            "task_retention": "90天",
            "audit_retention": "365天",
            "personal_memory": "不保存",
            "export_permission": "授权人员",
            "effective_version": "SIMULATED-current-policy-1",
            "frozen_retention": "按政策保留",
            "export_record": "记录授权",
            "region_policy_version": "SIMULATED-region-1",
        },
        headers=context.headers({"context.policy.write"}, key="SIMULATED-current-policy-1"),
    )
    assert response.status_code == 200, response.text
    with context.engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        )
        row = connection.execute(
            text(
                "SELECT policy_id,version FROM context.data_processing_policy_current "
                "WHERE environment_id=:environment AND organization_id=:organization"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        ).one()
    assert str(row.policy_id) == response.json()["policy_id"]
    assert str(row.version) == response.json()["version"]
