from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from senly.metering.budget import BudgetBalance, BudgetExceeded


def test_existing_confirmed_and_open_reservations_prevent_excess_consumption() -> None:
    budget = BudgetBalance(
        scope_id=uuid4(),
        currency="CNY",
        limit_amount=Decimal("10.00000001"),
        confirmed_amount=Decimal("4"),
        reserved_amount=Decimal("5"),
    )
    assert budget.available_amount == Decimal("1.00000001")
    assert budget.reserve(Decimal("1.00000001")) == Decimal("6.00000001")
    with pytest.raises(BudgetExceeded):
        budget.reserve(Decimal("1.00000002"))


def test_actual_over_budget_charge_blocks_all_new_reservations() -> None:
    budget = BudgetBalance(
        scope_id=uuid4(),
        currency="CNY",
        limit_amount=Decimal("10"),
        confirmed_amount=Decimal("12"),
        reserved_amount=Decimal("0"),
    )
    assert budget.confirmed_amount == Decimal("12")
    with pytest.raises(BudgetExceeded):
        budget.reserve(Decimal("0"))


@pytest.mark.parametrize("amount", ["-1", "NaN", "Infinity", "0.000000001"])
def test_invalid_reservation_amount_is_rejected(amount: str) -> None:
    budget = BudgetBalance(
        scope_id=uuid4(),
        currency="CNY",
        limit_amount=Decimal("10"),
        confirmed_amount=Decimal("0"),
        reserved_amount=Decimal("0"),
    )
    with pytest.raises(ValidationError):
        budget.reserve(Decimal(amount))
