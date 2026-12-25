"""Integer USD billionths. Price snapshots are immutable for each reservation."""

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.config import settings
from app.core.startup_guards import is_production


class Price(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    provider: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    revision: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    model: str = Field(min_length=1, max_length=128)
    input_nusd: int = Field(ge=0, le=10**9)
    output_nusd: int = Field(ge=0, le=10**9)


def reserve_money(account, model, tokens):
    raw = settings.inference_price
    limit = settings.inference_monthly_limit_nusd
    if (
        not raw
        and limit is None
        and not is_production(settings)
        and account.limit_nusd is None
    ):
        return None, None
    try:
        price = Price.model_validate(raw)
    except ValidationError:
        raise HTTPException(503, "INFERENCE_PRICE_UNAVAILABLE") from None
    if price.model != model or limit is None or not 0 <= limit <= 2**53 - 1:
        raise HTTPException(503, "INFERENCE_PRICE_UNAVAILABLE")
    if account.limit_nusd is None and account.requests_used:
        # Never silently assign zero cost to historical unpriced calls.
        raise HTTPException(503, "UNPRICED_BUDGET_HISTORY")
    ceiling = (
        min(account.limit_nusd, limit) if account.limit_nusd is not None else limit
    )
    amount = tokens * max(price.input_nusd, price.output_nusd)
    if account.charged_nusd + account.reserved_nusd + amount > ceiling:
        raise HTTPException(429, "INFERENCE_COST_BUDGET_EXHAUSTED")
    account.limit_nusd = ceiling
    account.reserved_nusd += amount
    return price.model_dump(), amount


def charge_money(account, event):
    if event.reserved_nusd is None:
        return
    price = Price.model_validate(event.pricing)
    amount = event.reserved_nusd
    if event.status == "settled":
        amount = (
            event.input_tokens * price.input_nusd
            + event.output_tokens * price.output_nusd
        )
    if (
        account.reserved_nusd < event.reserved_nusd
        or account.charged_nusd + amount >= 2**63
    ):
        raise RuntimeError("invalid inference funds balance")
    # Record actual overages. Future reservations fail closed.
    account.reserved_nusd -= event.reserved_nusd
    account.charged_nusd += amount
    event.charged_nusd = amount
