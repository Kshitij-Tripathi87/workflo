"""Durable organization-wide monthly inference reservations and usage ledger.

The provider is contacted only after a reservation is committed. Reservations
are serialized on one organization/month account row, so concurrent projects
in the same organization cannot independently consume the same remaining
budget. A provider call with missing usage is charged its full reservation.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.services.inference_cost import charge_money, reserve_money
from app.db.database import set_inference_org_context, set_tenant_context
from app.db.models import InferenceBudgetAccount, InferenceUsageEvent


MAX_PROVIDER_OUTPUT_TOKENS = 1024


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _period(now: datetime | None = None) -> str:
    value = now or _now()
    return value.strftime("%Y-%m")


def conservative_reservation(prompt_bytes: int) -> int:
    """Reserve at most one token per prompt byte plus the provider output cap.

    UTF-8 byte length is intentionally used instead of an optimistic tokenizer
    ratio. Actual provider usage is settled after the request completes.
    """
    if isinstance(prompt_bytes, bool) or not isinstance(prompt_bytes, int) or prompt_bytes < 0:
        raise ValueError("prompt_bytes must be a non-negative integer")
    return prompt_bytes + MAX_PROVIDER_OUTPUT_TOKENS


@dataclass(frozen=True)
class InferenceReservation:
    request_id: str
    account_id: str
    organization_id: str
    project_id: str
    period_key: str
    reserved_tokens: int


@dataclass(frozen=True)
class InferenceSettlement:
    charged_tokens: int
    input_tokens: int | None
    output_tokens: int | None
    status: str
    request_id: str


async def _insert_account_if_missing(
    db: AsyncSession,
    *,
    organization_id: str,
    period_key: str,
    token_limit: int,
    request_limit: int,
) -> None:
    values = {
        "id": str(uuid.uuid4()),
        "org_id": organization_id,
        "period_key": period_key,
        "token_limit": token_limit,
        "request_limit": request_limit,
        "tokens_used": 0,
        "tokens_reserved": 0,
        "requests_used": 0,
        "created_at": _now(),
        "updated_at": _now(),
    }
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        statement = pg_insert(InferenceBudgetAccount).values(**values).on_conflict_do_nothing(
            index_elements=["org_id", "period_key"]
        )
    elif dialect == "sqlite":
        statement = sqlite_insert(InferenceBudgetAccount).values(**values).on_conflict_do_nothing(
            index_elements=["org_id", "period_key"]
        )
    else:
        raise HTTPException(503, detail="durable inference budgets require PostgreSQL or SQLite")
    await db.execute(statement)


async def reconcile_stale(db: AsyncSession, organization_id: str, project_id: str) -> int:
    """Charge abandoned reservations in the caller's transaction, never refund.

    Lock events before accounts (same order as settlement). Limit work per
    request, including prior months, and leave live settlements alone.
    """
    now = _now()
    cutoff = now - timedelta(seconds=max(3600, 4 * settings.upstream_llm_timeout))
    events = (await db.scalars(
        select(InferenceUsageEvent).where(
            InferenceUsageEvent.org_id == organization_id,
            InferenceUsageEvent.project_id == project_id,
            InferenceUsageEvent.status == "reserved",
            InferenceUsageEvent.created_at < cutoff,
        ).order_by(InferenceUsageEvent.period_key, InferenceUsageEvent.id)
        .limit(64).with_for_update(skip_locked=True)
        .execution_options(populate_existing=True)
    )).all()
    for event in events:
        account = (await db.scalars(
            select(InferenceBudgetAccount).where(
                InferenceBudgetAccount.id == event.account_id,
                InferenceBudgetAccount.org_id == organization_id,
                InferenceBudgetAccount.period_key == event.period_key,
            ).with_for_update()
        )).one()
        if account.tokens_reserved < event.reserved_tokens:
            raise RuntimeError("inconsistent inference reservation balance")
        account.tokens_reserved -= event.reserved_tokens
        account.tokens_used += event.reserved_tokens
        account.updated_at = now
        event.status = "estimated"
        charge_money(account, event)
        event.error_code = "reservation_expired"
        event.charged_tokens = event.reserved_tokens
        event.settled_at = now
    await db.flush()
    return len(events)


async def reserve_inference(
    db: AsyncSession,
    *,
    organization_id: str,
    project_id: str,
    session_id: str,
    model: str,
    reserved_tokens: int,
) -> InferenceReservation:
    """Atomically reserve one provider request and its conservative token cap.

    Organization identity must already have been derived from the authenticated
    project's database row. The client cannot choose this identity.
    """
    if not organization_id or not project_id:
        raise ValueError("authenticated organization and project are required")
    if isinstance(reserved_tokens, bool) or not isinstance(reserved_tokens, int) or reserved_tokens <= 0:
        raise ValueError("reserved_tokens must be a positive integer")
    if not session_id or len(session_id) > 128:
        raise ValueError("session_id must be between 1 and 128 characters")
    if not model or len(model) > 128:
        raise ValueError("model must be between 1 and 128 characters")

    await set_inference_org_context(db, organization_id)
    await set_tenant_context(db, project_id)
    recovered = await reconcile_stale(db, organization_id, project_id)
    period_key = _period()
    token_limit = max(0, int(settings.inference_monthly_token_limit))
    request_limit = max(0, int(settings.inference_monthly_request_limit))
    await _insert_account_if_missing(
        db,
        organization_id=organization_id,
        period_key=period_key,
        token_limit=token_limit,
        request_limit=request_limit,
    )
    account = (
        await db.execute(
            select(InferenceBudgetAccount)
            .where(
                InferenceBudgetAccount.org_id == organization_id,
                InferenceBudgetAccount.period_key == period_key,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
    ).scalar_one()

    # An operator may lower a monthly limit immediately. A mid-period increase
    # applies only to future usage when the database account is created again;
    # an existing account therefore takes the lower of stored/current limits.
    account.token_limit = min(account.token_limit, token_limit)
    account.request_limit = min(account.request_limit, request_limit)
    if account.tokens_used + account.tokens_reserved + reserved_tokens > account.token_limit:
        if recovered:
            await db.commit()
        else:
            await db.rollback()
        raise HTTPException(
            status_code=429,
            detail={"code": "INFERENCE_TOKEN_BUDGET_EXHAUSTED", "period": period_key},
        )
    if account.requests_used >= account.request_limit:
        if recovered:
            await db.commit()
        else:
            await db.rollback()
        raise HTTPException(
            status_code=429,
            detail={"code": "INFERENCE_REQUEST_BUDGET_EXHAUSTED", "period": period_key},
        )

    try:
        pricing, funds = reserve_money(account, model, reserved_tokens)
    except HTTPException:
        if recovered:
            await db.commit()
        else:
            await db.rollback()
        raise
    request_id = str(uuid.uuid4())
    event = InferenceUsageEvent(
        id=str(uuid.uuid4()),
        request_id=request_id,
        account_id=account.id,
        org_id=organization_id,
        project_id=project_id,
        period_key=period_key,
        pricing=pricing,
        reserved_nusd=funds,
        session_id=session_id,
        model=model,
        reserved_tokens=reserved_tokens,
        charged_tokens=0,
        input_tokens=None,
        output_tokens=None,
        status="reserved",
        created_at=_now(),
    )
    account.tokens_reserved += reserved_tokens
    account.requests_used += 1
    account.updated_at = _now()
    db.add(event)
    await db.commit()
    return InferenceReservation(
        request_id=request_id,
        account_id=account.id,
        organization_id=organization_id,
        project_id=project_id,
        period_key=period_key,
        reserved_tokens=reserved_tokens,
    )


async def settle_inference(
    db: AsyncSession,
    reservation: InferenceReservation,
    *,
    usage: dict | None,
    error_code: str | None = None,
) -> InferenceSettlement:
    """Settle a reservation exactly once.

    Valid provider usage is charged exactly. Missing or malformed usage keeps
    the full conservative reservation charged. Provider failures without usage
    are conservatively charged too: a network failure does not prove that the
    provider did not process or bill the request.
    """
    await set_inference_org_context(db, reservation.organization_id)
    await set_tenant_context(db, reservation.project_id)
    event = (
        await db.execute(
            select(InferenceUsageEvent)
            .where(
                InferenceUsageEvent.request_id == reservation.request_id,
                InferenceUsageEvent.org_id == reservation.organization_id,
                InferenceUsageEvent.project_id == reservation.project_id,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if event is None:
        raise RuntimeError("inference reservation not found in authenticated scope")
    if event.status != "reserved":
        return InferenceSettlement(
            charged_tokens=event.charged_tokens,
            input_tokens=event.input_tokens,
            output_tokens=event.output_tokens,
            status=event.status,
            request_id=event.request_id,
        )

    account = (
        await db.execute(
            select(InferenceBudgetAccount)
            .where(
                InferenceBudgetAccount.id == event.account_id,
                InferenceBudgetAccount.org_id == reservation.organization_id,
            )
            .execution_options(populate_existing=True)
            .with_for_update()
        )
    ).scalar_one()

    known_usage = (
        isinstance(usage, dict)
        and type(usage.get("input_tokens")) is int
        and type(usage.get("output_tokens")) is int
        and usage["input_tokens"] >= 0
        and usage["output_tokens"] >= 0
    )
    if known_usage:
        input_tokens = usage["input_tokens"]
        output_tokens = usage["output_tokens"]
        charged = input_tokens + output_tokens
        status = "settled"
    else:
        input_tokens = None
        output_tokens = None
        charged = event.reserved_tokens
        status = "estimated"
        error_code = error_code or "provider_usage_unavailable"

    if account.tokens_reserved < event.reserved_tokens:
        raise RuntimeError("inconsistent inference reservation balance")
    account.tokens_reserved -= event.reserved_tokens
    account.tokens_used += charged
    account.updated_at = _now()
    event.charged_tokens = charged
    event.input_tokens = input_tokens
    event.output_tokens = output_tokens
    event.status = status
    charge_money(account, event)
    event.error_code = (error_code or "")[:64] or None
    event.settled_at = _now()
    await db.commit()

    return InferenceSettlement(
        charged_tokens=charged,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        status=status,
        request_id=event.request_id,
    )


async def inference_usage_snapshot(
    db: AsyncSession,
    *,
    organization_id: str,
    project_id: str,
) -> dict:
    """Return shared organization quota totals plus only this project's events."""
    await set_inference_org_context(db, organization_id)
    await set_tenant_context(db, project_id)
    period_key = _period()
    account = (
        await db.execute(
            select(InferenceBudgetAccount).where(
                InferenceBudgetAccount.org_id == organization_id,
                InferenceBudgetAccount.period_key == period_key,
            )
        )
    ).scalar_one_or_none()

    from sqlalchemy import func

    rows = (
        await db.execute(
            select(
                InferenceUsageEvent.status,
                func.count(InferenceUsageEvent.id),
                func.coalesce(func.sum(InferenceUsageEvent.charged_tokens), 0),
                func.sum(InferenceUsageEvent.charged_nusd),
            )
            .where(
                InferenceUsageEvent.org_id == organization_id,
                InferenceUsageEvent.project_id == project_id,
                InferenceUsageEvent.period_key == period_key,
            )
            .group_by(InferenceUsageEvent.status)
        )
    ).all()

    token_limit = account.token_limit if account else max(0, int(settings.inference_monthly_token_limit))
    request_limit = account.request_limit if account else max(0, int(settings.inference_monthly_request_limit))
    tokens_used = account.tokens_used if account else 0
    tokens_reserved = account.tokens_reserved if account else 0
    requests_used = account.requests_used if account else 0
    limit = account.limit_nusd if account else settings.inference_monthly_limit_nusd
    if limit is not None and settings.inference_monthly_limit_nusd is not None:
        limit = min(limit, settings.inference_monthly_limit_nusd)
    return {
        "cost": {
            "unit": "nanoUSD",
            "limit": limit,
            "reserved": (account.reserved_nusd if account else 0) if limit is not None else None,
            "charged": (account.charged_nusd if account else 0) if limit is not None else None,
        },
        "period": period_key,
        "scope": "organization",
        "token_limit": token_limit,
        "tokens_used": tokens_used,
        "tokens_reserved": tokens_reserved,
        "tokens_remaining": max(0, token_limit - tokens_used - tokens_reserved),
        "request_limit": request_limit,
        "requests_used": requests_used,
        "requests_remaining": max(0, request_limit - requests_used),
        "project_events": [
            {"status": status, "requests": count, "charged_tokens": int(charged),
             **({"charged_nusd": int(cost)} if cost is not None else {})}
            for status, count, charged, cost in rows
        ],
    }
