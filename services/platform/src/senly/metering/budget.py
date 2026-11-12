from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, validate_call

type Amount = Annotated[Decimal, Field(ge=0, max_digits=24, decimal_places=8, allow_inf_nan=False)]


class BudgetExceeded(Exception):
    pass


class BudgetBalance(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    scope_id: UUID
    currency: Annotated[str, Field(pattern="^[A-Z]{3}$")]
    limit_amount: Amount
    confirmed_amount: Amount
    reserved_amount: Amount

    @property
    def available_amount(self) -> Decimal:
        return self.limit_amount - self.confirmed_amount - self.reserved_amount

    @validate_call
    def reserve(self, amount: Amount) -> Decimal:
        if amount > self.available_amount:
            raise BudgetExceeded("当前批准额度不足以承担新增预占")
        return self.reserved_amount + amount
