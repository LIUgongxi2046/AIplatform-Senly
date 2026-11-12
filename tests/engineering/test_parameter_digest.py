import hashlib

import pytest
import rfc8785
from pydantic import JsonValue
from senly.contracts.signing import parameter_digest


def test_parameter_digest_matches_rfc8785_number_serialization() -> None:
    parameters: dict[str, JsonValue] = {"numbers": [333333333.33333329, 1e30, 4.50, 2e-3, 1e-27]}
    expected = b'{"numbers":[333333333.3333333,1e+30,4.5,0.002,1e-27]}'
    assert parameter_digest(parameters) == hashlib.sha256(expected).hexdigest()
    assert parameter_digest({"value": 1}) == parameter_digest({"value": 1.0})
    assert parameter_digest({"value": 0}) == parameter_digest({"value": -0.0})


def test_parameter_digest_matches_rfc8785_unicode_property_order() -> None:
    parameters: dict[str, JsonValue] = {
        "\ufb33": "last",
        "\U0001f600": "first",
        "\u20ac": "before",
    }
    expected = '{"€":"before","😀":"first","דּ":"last"}'.encode()
    assert parameter_digest(parameters) == hashlib.sha256(expected).hexdigest()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), 2**53, "\ud800"])
def test_parameter_digest_rejects_unrepresentable_values(value: float | int | str) -> None:
    with pytest.raises(rfc8785.CanonicalizationError):
        parameter_digest({"value": value})
