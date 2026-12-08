import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

ROOT = "/api/v1/ontology"


def definition(ontology, *, unit="盒", primary=True):
    return {
        "environment_id": str(ontology.environment_id),
        "organization_id": str(ontology.organization_id),
        "object_type_id": str(uuid4()), "code": "StockBatch", "name": "库存批次",
        "mode": "StrongTyped", "revision": "v1", "version": "1", "status": "Draft",
        "implements_interfaces": [],
        "properties": [
            {"field_name": "batch_id", "data_type": "uuid", "unit": "-",
             "is_primary_key": primary, "is_temporal": False, "sensitivity_level": "PUBLIC",
             "source_column": "wms.batch_id"},
            {"field_name": "available_qty", "data_type": "decimal", "unit": unit,
             "is_primary_key": False, "is_temporal": False, "sensitivity_level": "ORG_SCOPED",
             "source_column": "wms.available_qty"},
        ],
    }


@pytest.mark.parametrize("unit,primary", [("-", True), ("盒", False)])
def test_bdd_fr41_a_rejects_invalid_publication(ontology, unit, primary):
    body = definition(ontology, unit=unit, primary=primary)
    created = ontology.client.post(f"{ROOT}/types", json=body)
    assert created.status_code == 201, created.text
    published = ontology.client.post(
        f"{ROOT}/types/{body['object_type_id']}/publish", headers={"If-Match": '"1"'},
    )
    assert published.status_code == 422, published.text
    assert ontology.client.get(f"{ROOT}/types/{body['object_type_id']}").json()["status"] == "Draft"


def test_bdd_fr41_a_pack_validates_mapping_and_has_seven_types(ontology):
    pack = ontology.client.get(f"{ROOT}/packs/starter")
    assert pack.status_code == 200, pack.text
    assert len(pack.json()["object_types"]) == 7
    result = ontology.client.post(f"{ROOT}/packs/import", json={
        "pack": pack.json(), "source_mapping": {},
    })
    assert result.status_code == 422, result.text
    assert result.json()["code"] == "SOURCE_MAPPING_MISSING"
    assert ontology.client.get(f"{ROOT}/types").json() == []


def test_e7_rejects_modified_ontology_pack_digest(ontology):
    source = seed_registered_source(ontology)
    pack = ontology.client.get(f"{ROOT}/packs/starter").json()
    pack["object_types"][0]["name"] = "库存批次 V2"
    response = ontology.client.post(f"{ROOT}/packs/import", json={
        "pack": pack, "source_mapping": {"inventory": str(source)},
    })
    assert response.status_code == 422
    assert response.json()["code"] == "ONTOLOGY_PACK_DIGEST_INVALID"
    assert ontology.client.get(f"{ROOT}/types").json() == []


def seed_registered_source(ontology):
    source = uuid4()
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    with admin.begin() as connection:
        connection.execute(text("""
            INSERT INTO data.source_connection (
                environment_id, organization_id, source_id, resource_id, name, kind,
                system, owner_name, scope, frequency, watermark_field, key_fields, license,
                api_id, credential_ref, schema_version, status, validation_state,
                created_at, updated_at
            ) VALUES (:environment, :organization, :code, :source, 'SIMULATED Inventory',
                'DATABASE_API', 'WMS', 'SIMULATED', 'inventory', 'event', 'version', '["id"]',
                'SIMULATED', 'SIMULATED-WMS', 'SIMULATED-source', 'v1', 'NORMAL', 'PASSED',
                now(), now())
        """), {"environment": str(ontology.environment_id),
                "organization": str(ontology.organization_id),
                "source": source, "code": str(source)})
    admin.dispose()
    return source


def test_bdd_fr41_a_import_activates_binds_and_reuses_pack(ontology):
    source = seed_registered_source(ontology)
    pack = ontology.client.get(f"{ROOT}/packs/starter").json()
    rejected = ontology.client.post(f"{ROOT}/packs/import", json={
        "pack": pack, "source_mapping": {"inventory": str(uuid4())},
    })
    assert rejected.status_code == 422
    body = {"pack": pack, "source_mapping": {"inventory": str(source)}}
    imported = ontology.client.post(f"{ROOT}/packs/import", json=body)
    assert imported.status_code == 201, imported.text
    assert ontology.client.post(f"{ROOT}/packs/import", json=body).json() == imported.json()
    objects = ontology.client.get(f"{ROOT}/types").json()
    assert len(objects) == 7 and all(item["status"] == "Published" for item in objects)
    assert all(item["environment_id"] == str(ontology.environment_id) for item in objects)
    assert len(ontology.client.get(f"{ROOT}/links").json()) == 6
    assert len(ontology.client.get(f"{ROOT}/interfaces").json()) == 1
    assert len(ontology.client.get(f"{ROOT}/action-types").json()) == 1
    exported = ontology.client.post(f"{ROOT}/packs/export").json()
    assert exported["contains_credentials"] is False
    assert str(source) not in str(exported)


def test_bdd_fr41_b_projection_filters_values_and_denies_cross_store_path(ontology):
    source = seed_registered_source(ontology)
    pack = ontology.client.get(f"{ROOT}/packs/starter").json()
    imported = ontology.client.post(f"{ROOT}/packs/import", json={
        "pack": pack, "source_mapping": {"inventory": str(source)},
    })
    assert imported.status_code == 201, imported.text
    types = {entry["code"]: entry["object_type_id"]
             for entry in ontology.client.get(f"{ROOT}/types").json()}
    links = {entry["code"]: entry["link_type_id"]
             for entry in ontology.client.get(f"{ROOT}/links").json()}
    batch, store, other_store = (uuid4() for _ in range(3))
    observed_at = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    for key, type_code, scope, fields in (
        (store, "Store", None, {"store_id": str(store)}),
        (batch, "StockBatch", str(other_store), {"batch_id": str(batch), "unit_cost": "31.40"}),
    ):
        result = ontology.client.put(f"{ROOT}/sources/{source}/objects/{key}", json={
            "object_type_id": types[type_code], "source_version": "1", "store_scope_id": scope,
            "legal_scope_id": None, "properties": fields, "valid_from": observed_at,
        })
        assert result.status_code == 204, result.text
    linked = ontology.client.post(f"{ROOT}/sources/{source}/links", json={
        "source_object_id": str(store), "source_version": "1", "target_object_id": str(batch),
        "target_version": "1", "link_type_id": links["StoreStockBatch"],
    })
    assert linked.status_code == 204, linked.text
    query = {"object_type_ref": "StockBatch", "property_fields": ["batch_id", "unit_cost"],
             "filters": {}, "as_of": None}
    projection = ontology.client.post(f"{ROOT}/graph/query", json=query)
    assert projection.status_code == 200, projection.text
    assert projection.json()["records"] == []
    assert projection.json()["redacted_fields"] == ["unit_cost"]
    denied = ontology.client.post(f"{ROOT}/graph/traverse", json={
        "start_object_id": str(store), "start_version": "1", "link_type_refs": ["StoreStockBatch"],
        "max_depth": 4,
    })
    assert denied.status_code == 403 and denied.json()["code"] == "ONTOLOGY_SCOPE_DENIED"
    admin = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    with admin.begin() as connection:
        from tests.acceptance.group9_support import DEVELOPER

        connection.execute(text("""
            INSERT INTO identity.principal (environment_id, principal_id, issuer, subject, kind,
                display_name, status, enabled, authentication_version, tokens_valid_after,
                allowed_client_ids, policy_version, delegations)
            VALUES (:environment, :principal, 'urn:senly:simulated', :subject, 'EMPLOYEE',
                'SIMULATED Store Reader', 'Active', true, 1, now(), ARRAY['simulated-web'], 1, '[]')
        """), {
            "environment": ontology.environment_id, "principal": DEVELOPER,
            "subject": str(DEVELOPER),
        })
        connection.execute(text("""
            INSERT INTO identity.resource_grant(
                environment_id, grant_id, principal_id, organization_id,
                resource_id, approval_ref, action, purpose, valid_from, valid_until)
            SELECT :environment, :grant, :principal, :organization, :resource, :approval,
                'ontology.store.read', 'SIMULATED-FR41',
                now() - interval '1 second', now() + interval '1 hour'
        """), {"environment": ontology.environment_id, "grant": uuid4(), "principal": DEVELOPER,
                "organization": ontology.organization_id,
                "resource": other_store, "approval": uuid4()})
    admin.dispose()
    projected = ontology.client.post(f"{ROOT}/graph/query", json=query)
    assert projected.status_code == 200, projected.text
    assert projected.json()["records"] == [
        {"object_id": str(batch), "source_version": "1", "properties": {"batch_id": str(batch)}},
    ]
    assert projection.json()["redacted_fields"] == ["unit_cost"]
    query["filters"]["unit_cost"] = "31.40"
    assert ontology.client.post(f"{ROOT}/graph/query", json=query).status_code == 403


def test_e7_stale_draft_edit_is_refused(ontology):
    body = definition(ontology)
    assert ontology.client.post(f"{ROOT}/types", json=body).status_code == 201
    path = f"{ROOT}/types/{body['object_type_id']}"
    updated = ontology.client.patch(
        path, json={**body, "name": "库存批次修订"}, headers={"If-Match": '"1"'},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version"] == "2"
    stale = ontology.client.patch(path, json=body, headers={"If-Match": '"1"'})
    assert stale.status_code == 409, stale.text
    assert ontology.client.get(path).json() == updated.json()


def test_bdd_fr41_b_role_simulation_projects_and_denies_links(ontology):
    body = definition(ontology)
    for field in ("product_code", "expires_on", "unit_cost"):
        body["properties"].append({
            "field_name": field, "data_type": "decimal" if field == "unit_cost" else "string",
            "unit": "CNY/盒" if field == "unit_cost" else "-", "is_primary_key": False,
            "is_temporal": False,
            "sensitivity_level": "CONFIDENTIAL" if field == "unit_cost" else "PUBLIC",
            "source_column": f"wms.{field}",
        })
    assert ontology.client.post(f"{ROOT}/types", json=body).status_code == 201
    for scope, target, policy, roles in (
        ("PROPERTY", "StockBatch.available_qty", "REDACT_FIELD", ["SOUTH_SUPPLY", "EAST_MANAGER"]),
        ("PROPERTY", "StockBatch.unit_cost", "REDACT_FIELD", ["SOUTH_SUPPLY"]),
        ("LINK", "StockBatch", "DENY_403_TRUNCATE", ["SOUTH_SUPPLY"]),
    ):
        response = ontology.client.post(f"{ROOT}/markings", json={
            "marking_id": str(uuid4()), "environment_id": str(ontology.environment_id),
            "organization_id": str(ontology.organization_id), "target_scope": scope,
            "target_ref": target, "allowed_roles": roles,
            "deny_policy": policy, "version": "1",
        })
        assert response.status_code == 201, response.text
    for persona, expected in (("SOUTH_SUPPLY", 5), ("EAST_MANAGER", 4), ("CLERK", 3)):
        response = ontology.client.post(f"{ROOT}/markings/simulate", json={
            "persona_code": persona, "object_type_id": body["object_type_id"],
        })
        assert response.status_code == 200, response.text
        assert response.json()["cross_link_allowed"] == (expected == 5)
        assert len(response.json()["visible_fields"]) == expected
    assert len(ontology.client.get(f"{ROOT}/markings").json()) == 3


def edge(ontology, upstream_kind, upstream_id, downstream_kind, downstream_id):
    return {
        "edge_id": str(uuid4()), "environment_id": str(ontology.environment_id),
        "organization_id": str(ontology.organization_id), "upstream_kind": upstream_kind,
        "upstream_id": upstream_id, "upstream_revision": "v1", "downstream_kind": downstream_kind,
        "downstream_id": downstream_id, "downstream_revision": "v1", "revalidation_state": "VALID",
    }


def test_bdd_fr41_c_transitive_lineage_and_cycle(ontology):
    source, product, model, plugin, app = map(str, (uuid4() for _ in range(5)))
    for row in (
        edge(ontology, "SOURCE", source, "PRODUCT", product),
        edge(ontology, "PRODUCT", product, "ONTOLOGY", model),
        edge(ontology, "ONTOLOGY", model, "PLUGIN", plugin),
        edge(ontology, "PLUGIN", plugin, "APPLICATION", app),
    ):
        created = ontology.client.post(f"{ROOT}/lineage", json=row)
        assert created.status_code == 201, created.text
    cycle = ontology.client.post(f"{ROOT}/lineage", json=edge(
        ontology, "PLUGIN", plugin, "PRODUCT", product,
    ))
    assert cycle.status_code == 409, cycle.text
    affected = ontology.client.post(f"{ROOT}/lineage/impact", json={
        "kind": "PRODUCT", "resource_id": product, "revision": "v2",
    })
    assert affected.status_code == 200, affected.text
    assert {item["downstream_id"] for item in affected.json()} == {model, plugin, app}
    walk = ontology.client.get(f"{ROOT}/lineage", params={"kind": "SOURCE", "resource_id": source})
    assert {item["downstream_id"]: item["revalidation_state"] for item in walk.json()} == {
        product: "VALID", model: "REVALIDATION_REQUIRED", plugin: "REVALIDATION_REQUIRED",
        app: "REVALIDATION_REQUIRED",
    }


def test_bdd_fr41_c_object_publication_marks_all_consumers(ontology):
    prior = definition(ontology)
    assert ontology.client.post(f"{ROOT}/types", json=prior).status_code == 201
    original_id = prior["object_type_id"]
    published = ontology.client.post(
        f"{ROOT}/types/{original_id}/publish", headers={"If-Match": '"1"'},
    )
    assert published.status_code == 200
    plugin, app_one, app_two = (str(uuid4()) for _ in range(3))
    for relation in (
        edge(ontology, "ONTOLOGY", original_id, "PLUGIN", plugin),
        edge(ontology, "PLUGIN", plugin, "APPLICATION", app_one),
        edge(ontology, "PLUGIN", plugin, "APPLICATION", app_two),
    ):
        assert ontology.client.post(f"{ROOT}/lineage", json=relation).status_code == 201
    newer = prior | {
        "object_type_id": str(uuid4()), "revision": "v2", "properties": prior["properties"][:1],
    }
    assert ontology.client.post(f"{ROOT}/types", json=newer).status_code == 201
    after = ontology.client.post(
        f"{ROOT}/types/{newer['object_type_id']}/publish", headers={"If-Match": '"1"'},
    )
    assert after.status_code == 200, after.text
    edges = ontology.client.get(f"{ROOT}/lineage").json()
    assert {item["downstream_id"] for item in edges
            if item["revalidation_state"] == "REVALIDATION_REQUIRED"} == {
        plugin, app_one, app_two,
    }
