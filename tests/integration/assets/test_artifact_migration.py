import hashlib
import os
from typing import Any
from uuid import uuid4

import pytest
import rfc8785
from pydantic import JsonValue
from senly.contracts.asset_models import ArtifactDefinition
from sqlalchemy import bindparam, create_engine, inspect, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import DBAPIError


def test_artifact_versions_preserve_original_run_object_and_cp05_revision_scope() -> None:
    engine = create_engine(os.environ["SENLY_ASSET_ADMIN_URL"], hide_parameters=True)
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT to_regclass('assets.artifact_version')")) is not None
        inspector = inspect(connection)
        columns = {column["name"] for column in inspector.get_columns("artifact_version", "assets")}
        assert {
            "environment_id",
            "organization_id",
            "artifact_id",
            "artifact_version",
            "asset_revision_id",
            "object_ref",
            "checksum",
            "source_run_id",
            "template_ref",
            "source_refs",
            "retention_policy_id",
            "license_ref",
            "purpose",
        } <= columns
        foreign_keys = inspector.get_foreign_keys("artifact_version", "assets")
        associations = {
            (key["referred_schema"], key["referred_table"], tuple(key["constrained_columns"]))
            for key in foreign_keys
        }
        assert (
            "assets",
            "revision",
            ("environment_id", "organization_id", "asset_revision_id"),
        ) in associations
        assert (
            "runtime",
            "run",
            ("environment_id", "organization_id", "source_run_id"),
        ) in associations
        assert (
            "content",
            "object_content",
            ("environment_id", "organization_id", "object_ref", "checksum"),
        ) in associations
        assert connection.execute(
            text(
                "SELECT relrowsecurity,relforcerowsecurity FROM pg_class "
                "WHERE oid='assets.artifact_version'::regclass"
            )
        ).one() == (True, True)
    engine.dispose()


def _ensure_completed_simulated_upload(engine: Any) -> Any:
    query = text(
        "SELECT u.environment_id,u.organization_id,u.principal_id,o.object_id,"
        "o.media_type,o.checksum,s.run_id,d.license_ref,"
        "d.retention_policy_id,u.purpose "
        "FROM content.upload_session u JOIN knowledge.document_version d "
        "ON d.environment_id=u.environment_id AND d.organization_id=u.organization_id "
        "AND d.doc_id=u.document_id AND d.doc_version=u.document_version "
        "JOIN content.object_content o ON o.environment_id=d.environment_id "
        "AND o.organization_id=d.organization_id AND o.object_id=d.original_object_ref "
        "JOIN runtime.job j ON j.environment_id=u.environment_id "
        "AND j.organization_id=u.organization_id AND j.job_id=u.job_id "
        "JOIN runtime.step s ON s.environment_id=j.environment_id "
        "AND s.organization_id=j.organization_id AND s.step_id=j.step_id "
        "WHERE u.status='Completed' AND u.purpose='SIMULATED-FR31' LIMIT 1"
    )
    with engine.connect() as connection:
        existing = connection.execute(query).mappings().one_or_none()
    if existing is not None:
        return existing
    env_id, org_id, principal_id = uuid4(), uuid4(), uuid4()
    run_id, step_id, job_id = uuid4(), uuid4(), uuid4()
    policy_id, source_id, license_ref, retention_id = uuid4(), uuid4(), uuid4(), uuid4()
    object_id, doc_id, upload_id = uuid4(), uuid4(), uuid4()
    checksum = hashlib.sha256(b"SIMULATED-FR31-artifact-migration-source").hexdigest()
    req_hash = hashlib.sha256(b"SIMULATED-FR31-run").hexdigest()
    object_key = f"simulated/fr31/{object_id}/source.md"
    upload_key = f"quarantine/fr31/{upload_id}/source.md"
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(env_id), "organization": str(org_id)},
        )
        connection.execute(
            text(
                "INSERT INTO runtime.run(environment_id,organization_id,run_id,"
                "initiator_id,executor_id,application_id,manifest_id,client_key,"
                "request_hash,status,version,deadline_at,finished_at) VALUES "
                "(:env,:org,:run,:principal,:principal,:app,:manifest,:client_key,"
                ":req_hash,'Succeeded',1,now()+interval '1 hour',now())"
            ),
            {
                "env": env_id, "org": org_id, "run": run_id, "principal": principal_id,
                "app": uuid4(), "manifest": uuid4(), "client_key": f"SIMULATED-FR31-{run_id}",
                "req_hash": req_hash,
            },
        )
        connection.execute(
            text(
                "INSERT INTO runtime.step(environment_id,organization_id,run_id,step_id,"
                "node_key,activation_no,status,version) VALUES "
                "(:env,:org,:run,:step,'parse',0,'Succeeded',1)"
            ),
            {"env": env_id, "org": org_id, "run": run_id, "step": step_id},
        )
        connection.execute(
            text(
                "INSERT INTO runtime.job(job_id,environment_id,organization_id,run_id,step_id,"
                "queue,available_at,fence,status) VALUES "
                "(:job,:env,:org,:run,:step,'parse',now(),0,'Completed')"
            ),
            {"job": job_id, "env": env_id, "org": org_id, "run": run_id, "step": step_id},
        )
        connection.execute(
            text(
                "INSERT INTO content.source_policy(environment_id,organization_id,policy_id,"
                "version,source_id,source_version,license_ref,retention_policy_id,acl_version,"
                "purpose,allowed_media_types,max_bytes,max_pages,valid_from,valid_until) VALUES "
                "(:env,:org,:policy,1,:source,'1',:license,:retention,1,'SIMULATED-FR31',"
                "'[\"text/markdown\"]'::jsonb,1048576,10,now()-interval '1 minute',"
                "now()+interval '1 day')"
            ),
            {
                "env": env_id, "org": org_id, "policy": policy_id, "source": source_id,
                "license": license_ref, "retention": retention_id,
            },
        )
        connection.execute(
            text(
                "INSERT INTO content.object_content(environment_id,organization_id,object_id,"
                "object_key,media_type,size_bytes,checksum,created_at) VALUES "
                "(:env,:org,:obj,:obj_key,'text/markdown',64,:checksum,now())"
            ),
            {"env": env_id, "org": org_id, "obj": object_id, "obj_key": object_key, "checksum": checksum},
        )
        connection.execute(
            text(
                "INSERT INTO knowledge.document_version(environment_id,organization_id,doc_id,"
                "doc_version,source_id,source_version,original_object_ref,checksum,license_ref,"
                "retention_policy_id,acl_version,status) VALUES "
                "(:env,:org,:doc,1,:source,'1',:obj,:checksum,:license,:retention,1,'Published')"
            ),
            {
                "env": env_id, "org": org_id, "doc": doc_id, "source": source_id,
                "obj": object_id, "checksum": checksum, "license": license_ref, "retention": retention_id,
            },
        )
        connection.execute(
            text(
                "INSERT INTO content.upload_session(environment_id,organization_id,upload_id,"
                "principal_id,purpose,policy_id,policy_version,name,media_type,size_bytes,"
                "checksum,object_key,created_at,expires_at,status,document_id,document_version,job_id) "
                "VALUES (:env,:org,:upload,:principal,'SIMULATED-FR31',:policy,1,'SIMULATED.md',"
                "'text/markdown',64,:checksum,:upload_key,now(),now()+interval '1 hour',"
                "'Completed',:doc,1,:job)"
            ),
            {
                "env": env_id, "org": org_id, "upload": upload_id, "principal": principal_id,
                "policy": policy_id, "checksum": checksum, "upload_key": upload_key,
                "doc": doc_id, "job": job_id,
            },
        )
    with engine.connect() as connection:
        return connection.execute(query).mappings().one()


def test_artifact_metadata_matches_current_uploaded_object_and_cp05_kind() -> None:
    engine = create_engine(os.environ["SENLY_ASSET_ADMIN_URL"], hide_parameters=True)
    source = _ensure_completed_simulated_upload(engine)
    for kind, matching_asset, accepted in (
        ("SKILL", True, False),
        ("ARTIFACT", False, False),
        ("ARTIFACT", True, True),
    ):
        artifact_id, content_id, revision_id = uuid4(), uuid4(), uuid4()
        definition: dict[str, JsonValue] = {
            "artifact_id": str(artifact_id),
            "artifact_version": "1",
            "object_ref": str(source["object_id"]),
            "source_run_id": str(source["run_id"]),
            "template_ref": None,
            "source_refs": [],
            "source_bindings": [],
            "purpose": source["purpose"],
            "retention_policy_id": str(source["retention_policy_id"]),
            "license_ref": str(source["license_ref"]),
            "media_type": source["media_type"],
            "checksum": source["checksum"],
        }
        ArtifactDefinition.model_validate(definition)
        values: dict[str, Any] = {
            **source,
            "artifact_id": artifact_id,
            "revision_asset_id": artifact_id if matching_asset else uuid4(),
            "content_id": content_id,
            "revision_id": revision_id,
            "kind": kind,
            "definition": definition,
            "digest": hashlib.sha256(rfc8785.dumps(definition)).hexdigest(),
        }
        with engine.begin() as connection:
            connection.execute(
                text(
                    "SELECT set_config('senly.environment_id',:environment,true),"
                    "set_config('senly.organization_id',:organization,true)"
                ),
                {
                    "environment": str(source["environment_id"]),
                    "organization": str(source["organization_id"]),
                },
            )
            connection.execute(
                text(
                    "INSERT INTO assets.content VALUES "
                    "(:environment_id,:organization_id,:content_id,"
                    ":kind,'1.0.0','urn:senly:lld:assets:1.0.0#/$defs/ArtifactDefinition',"
                    ":definition,:digest,now(),:principal_id)"
                ).bindparams(bindparam("definition", type_=JSONB)),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO assets.revision(environment_id,organization_id,asset_revision_id,"
                    "asset_id,revision,kind,schema_version,content_ref,checksum,status,review_state,"
                    "version,created_at,created_by,updated_at) "
                    "VALUES (:environment_id,:organization_id,"
                    ":revision_id,:revision_asset_id,1,:kind,'1.0.0',:content_id,:digest,'Draft','Draft',"
                    "1,now(),:principal_id,now())"
                ),
                values,
            )
            insert = text(
                "INSERT INTO assets.artifact_version VALUES (:environment_id,:organization_id,"
                ":artifact_id,1,:revision_id,:object_id,:checksum,:media_type,:run_id,NULL,"
                "'[]'::jsonb,:purpose,:retention_policy_id,:license_ref,:principal_id,now(),"
                ":principal_id)"
            )
            if not accepted:
                with pytest.raises(DBAPIError), connection.begin_nested():
                    connection.execute(insert, values)
            else:
                connection.execute(insert, values)
                with pytest.raises(DBAPIError), connection.begin_nested():
                    connection.execute(
                        text(
                            "UPDATE assets.artifact_version SET purpose='SIMULATED-change' "
                            "WHERE artifact_id=:artifact_id"
                        ),
                        values,
                    )
                assert (
                    connection.scalar(
                        text(
                            "SELECT checksum FROM assets.artifact_version "
                            "WHERE artifact_id=:artifact_id"
                        ),
                        values,
                    )
                    == source["checksum"]
                )
    engine.dispose()
