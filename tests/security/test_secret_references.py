from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import SecretStr
from senly.identity.secrets import SecretAccessError, SecretVersion, SimulatedSecretProvider


@pytest.fixture
def secret_version() -> SecretVersion:
    now = datetime.now(UTC)
    return SecretVersion(
        credential_ref=uuid4(),
        version_id=uuid4(),
        environment_id=uuid4(),
        consumer_ids=frozenset({uuid4()}),
        purpose="oidc.client_authentication",
        valid_from=now - timedelta(minutes=1),
        valid_until=now + timedelta(hours=1),
        revoked_at=None,
        value=SecretStr(str(uuid4())),
    )


def test_ac_c04_secret_reference_resolves_current_version(secret_version: SecretVersion) -> None:
    provider = SimulatedSecretProvider(next(iter(secret_version.consumer_ids)), (secret_version,))
    resolved = provider.resolve(
        secret_version.credential_ref, secret_version.environment_id, secret_version.purpose
    )
    assert resolved.credential_ref == secret_version.credential_ref
    assert resolved.version_id == secret_version.version_id
    assert resolved.value == secret_version.value
    assert secret_version.value.get_secret_value() not in resolved.model_dump_json()
    assert secret_version.value.get_secret_value() not in repr(resolved)


@pytest.mark.parametrize("failure", ["consumer", "environment", "purpose", "expired", "revoked"])
def test_ac_c04_secret_scope_denial(secret_version: SecretVersion, failure: str) -> None:
    consumer_id = next(iter(secret_version.consumer_ids))
    environment_id = secret_version.environment_id
    purpose = secret_version.purpose
    if failure == "consumer":
        consumer_id = uuid4()
    elif failure == "environment":
        environment_id = uuid4()
    elif failure == "purpose":
        purpose = "unapproved-purpose"
    elif failure == "expired":
        secret_version = secret_version.model_copy(
            update={"valid_until": datetime.now(UTC) - timedelta(seconds=1)}
        )
    else:
        secret_version = secret_version.model_copy(update={"revoked_at": datetime.now(UTC)})
    provider = SimulatedSecretProvider(consumer_id, (secret_version,))
    with pytest.raises(SecretAccessError):
        provider.resolve(secret_version.credential_ref, environment_id, purpose)


def test_ac_c04_secret_rotation_uses_new_version_and_rejects_old_expected_version(
    secret_version: SecretVersion,
) -> None:
    provider = SimulatedSecretProvider(next(iter(secret_version.consumer_ids)), (secret_version,))
    replacement = secret_version.model_copy(
        update={"version_id": uuid4(), "value": SecretStr(str(uuid4()))}
    )
    provider.rotate(secret_version.version_id, replacement)
    resolved = provider.resolve(
        secret_version.credential_ref, secret_version.environment_id, secret_version.purpose
    )
    assert resolved.version_id == replacement.version_id
    assert resolved.value == replacement.value
    with pytest.raises(ValueError, match="版本"):
        provider.rotate(secret_version.version_id, replacement)
