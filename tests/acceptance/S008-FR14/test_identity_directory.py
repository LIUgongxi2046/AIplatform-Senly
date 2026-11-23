from uuid import uuid4

from tests.security.test_request_identity import IdentityEnvironment


def test_fr14_stable_principal_lookup_keeps_environment_and_current_identity(
    environment: IdentityEnvironment,
) -> None:
    original = environment.identity
    current = environment.store.read_principal(
        original.environment_id, original.principal.principal_id
    )
    assert current is not None
    assert current.model_dump() == original.model_dump()
    assert environment.store.read_principal(uuid4(), original.principal.principal_id) is None
    assert environment.store.read_principal(original.environment_id, uuid4()) is None
    current.principal.display_name = "SIMULATED本次读取内容"
    reread = environment.store.read_principal(
        original.environment_id, original.principal.principal_id
    )
    assert reread is not None
    assert reread.principal.display_name == original.principal.display_name
