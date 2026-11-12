from decimal import Decimal
from uuid import uuid4

import pytest
from senly.metering.models import NativeMeasurement, PriceDefinition, PriceRate


def measurement(
    field: str,
    quantity: str | None,
    *,
    included_in: str | None = None,
    state: str = "Known",
) -> NativeMeasurement:
    role = "INDEPENDENT"
    if state == "NotApplicable":
        role = "NOT_APPLICABLE"
    elif included_in is not None:
        role = "SUBSET"
    return NativeMeasurement.model_validate(
        {
            "source_field": field,
            "native_unit": "token",
            "quantity": quantity,
            "included_in": [included_in] if included_in is not None else [],
            "state": state,
            "category": "OTHER",
            "accounting_role": role,
            "evidence_ref": "SIMULATED-native-usage",
            "reason": "SIMULATED原服务字段依据" if state != "Known" else None,
        }
    )


def price(*fields: str) -> PriceDefinition:
    return PriceDefinition(
        pricing_version=uuid4(),
        currency="CNY",
        source_ref=uuid4(),
        source_version="SIMULATED-price-1",
        usage_mapping_ref=uuid4(),
        rates=tuple(
            PriceRate(
                source_field=field,
                native_unit="token",
                unit_amount=Decimal("1"),
                unit_quantity=Decimal("1000000"),
            )
            for field in fields
        ),
        rounding="ROUND_HALF_EVEN",
    )


def test_included_cache_and_reasoning_categories_do_not_duplicate_charges() -> None:
    native = (
        measurement("input_tokens", "1000", included_in="total_tokens"),
        measurement("output_tokens", "100", included_in="total_tokens"),
        measurement("total_tokens", "1100"),
        measurement("cache_read_tokens", "400", included_in="input_tokens"),
        measurement("reasoning_tokens", "60", included_in="output_tokens"),
    )
    assert price("input_tokens", "output_tokens").amount(native) == Decimal("0.00110000")
    with pytest.raises(ValueError, match="同时收费"):
        price("input_tokens", "cache_read_tokens").amount(native)
    with pytest.raises(ValueError, match="同时收费"):
        price("total_tokens", "reasoning_tokens").amount(native)


def test_unknown_required_usage_keeps_cost_unknown() -> None:
    native = (
        measurement("input_tokens", None, state="Unknown"),
        measurement("output_tokens", "2"),
        measurement("cache_read_tokens", None, state="NotApplicable"),
    )
    assert price("input_tokens", "output_tokens").amount(native) is None
    assert native[2].quantity is None
    assert native[2].state.value == "NotApplicable"


def test_native_currency_precision_uses_the_approved_rounding_rule() -> None:
    tariff = price("input_tokens")
    usage = (measurement("input_tokens", "0.005"),)
    assert tariff.amount(usage) == Decimal("0.00000000")
    rounded = tariff.model_copy(update={"rounding": "ROUND_CEILING"})
    assert rounded.amount(usage) == Decimal("0.00000001")


def test_native_usage_rejects_undefined_or_cyclic_containment() -> None:
    with pytest.raises(ValueError, match="未知合计"):
        price("input_tokens").amount((measurement("input_tokens", "1", included_in="absent"),))
    with pytest.raises(ValueError):
        price("input_tokens").amount(
            (
                measurement("input_tokens", "1", included_in="output_tokens"),
                measurement("output_tokens", "1", included_in="input_tokens"),
            )
        )
