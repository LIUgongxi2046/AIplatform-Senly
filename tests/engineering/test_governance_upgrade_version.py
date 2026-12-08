import pytest
from senly.contracts.versions import quoted_version, require_version, require_version_match
from senly.identity.errors import IdentityFailure


def test_governance_upgrade_uses_quoted_positive_versions() -> None:
    assert require_version(quoted_version(12)) == "12"
    for header in ('12', '"0"', '"01"', 'W/"12"', '*', '"12"\n', '"12", "13"'):
        with pytest.raises(IdentityFailure) as failure:
            require_version(header)
        assert failure.value.status_code == 422


def test_governance_upgrade_requires_a_current_version() -> None:
    with pytest.raises(IdentityFailure) as missing:
        require_version()
    assert missing.value.status_code == 428
    with pytest.raises(IdentityFailure) as stale:
        require_version_match("11", 12)
    assert stale.value.status_code == 409
    assert stale.value.code == "VERSION_CONFLICT"
    require_version_match("12", 12)
