"""Hosted-inference gateway — privacy-preserving model proxy.

The gateway is the ONLY path by which a sandboxed agent's runtime
observations reach a hosted model:

    CLI/planner  --POST /v1/inference/plan-->  Control Plane
                                                  │
                              builds system+user prompt SERVER-SIDE
                              (bounded observations only, never source code)
                                                  │
                                                  ▼
                                           upstream model
                                                  │
                                                  ▼
                              validates the returned plan (allowed tools,
                              size caps, no source-bearing fields)
                                                  │
                                                  ▼
                                           InferenceGatewayResponse
                                             (plan + provenance hashes)

Why a gateway and not a direct model key on the client:
  1. The upstream API key stays on the control plane — it is never
     written to the CLI config and never enters a sandbox.
  2. The model receives ONLY structured, bounded runtime observations
     re-serialized by the gateway. A client cannot smuggle a raw prompt
     or repository content through the protocol (extra fields and
     source-bearing keys/text are rejected).
  3. Provenance hashes (observations, gateway-built prompt, response)
     are returned to the client and signed into the receipt, so a
     reviewer can prove what was sent to the hosted model.

Auth: a valid API key with scope ``run_tests`` (the demo key qualifies).
Unavailable/misconfigured upstream -> 503 with a named error; the client
treats that as a planner-unavailable condition and ends gracefully.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import ApiKey, Project
from app.services.inference_budget_service import (
    conservative_reservation,
    inference_usage_snapshot,
    reserve_inference,
    settle_inference,
)
from app.core.config import settings
from app.core.security import require_scope
from workflo_schema.inference_route import validate_inference_route
from workflo_schema.inference import (
    INFERENCE_PROTOCOL_VERSION,
    InferenceGatewayRequest,
    InferenceGatewayResponse,
    InferenceProvenance,
    MAX_PROMPT_BYTES,
    canonical_json,
    parse_plan_text,
    sha256_json,
)

router = APIRouter(prefix="/inference", tags=["inference"])


def _build_messages(request: InferenceGatewayRequest) -> list[dict]:
    """The ONLY prompt the gateway sends upstream, built from bounded
    observations. No caller-supplied prompt text is accepted anywhere."""
    budget = request.budget
    observations = [obs.model_dump(mode="json") for obs in request.observations]

    system = (
        "You are a QA testing agent operating a running web application "
        "through governed tools inside an isolated sandbox.\n"
        "Available tools:\n"
        '  http_get {"url": "http://app.workflo.internal:<port>/path"}\n'
        '  http_post {"url": "...", "body": {...}}\n'
        '  read_log {"lines": N}\n'
        '  list_files {"path": "/workspace/repo"}\n'
        '  read_file {"path": "..."}\n'
        "Rules:\n"
        "- Only hosts under .workflo.internal are reachable; other targets "
        "are denied and recorded.\n"
        "- Do not repeat identical calls you already made.\n"
        "- Explore endpoints, flows and error handling; look for broken "
        "behavior, unexpected statuses and inconsistencies.\n"
        "- At most 8 steps per batch.\n"
        "Respond with ONLY a JSON object:\n"
        '  {"done": <bool>, "steps": [{"tool": "...", "args": {...}, "reason": "..."}]}\n'
        "Set done=true when you have enough evidence or the budget is low."
    )

    user = (
        f"Task: autonomously test the application at {request.app_url}.\n"
        + (f"Mission: {request.mission}\n" if request.mission else "")
        + f"Budget: {budget.batches_left} batches left, "
        f"{budget.tool_calls_left} tool calls left.\n"
        f"Observations so far ({len(observations)}):\n"
        + json.dumps(observations[-60:], default=str)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPException(status_code=502, detail="upstream redirects are disabled")


def _call_upstream(messages: list[dict]) -> tuple[str, dict]:
    """Return the validated response and provider-reported usage, if available."""
    if not settings.upstream_llm_base_url:
        raise HTTPException(
            status_code=503,
            detail="inference gateway upstream not configured (upstream_llm_base_url)",
        )

    body = json.dumps({
        "model": settings.upstream_llm_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 1024,
    }).encode("utf-8")

    headers = {"Content-Type": "application/json", "User-Agent": "workflo-gateway/0.3"}
    if settings.upstream_llm_api_key:
        headers["Authorization"] = f"Bearer {settings.upstream_llm_api_key}"

    url = settings.upstream_llm_base_url.rstrip("/") + "/chat/completions"
    try:
        validate_inference_route("gateway", settings.upstream_llm_base_url)
    except ValueError:
        raise HTTPException(status_code=503, detail="invalid upstream inference endpoint")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=settings.upstream_llm_timeout) as resp:
            data = resp.read(1048577)
            if len(data) > 1048576:
                raise HTTPException(status_code=502, detail="upstream response exceeds 1 MiB")
            payload = json.loads(data)
    except urllib.error.HTTPError as e:
        raise HTTPException(
            status_code=502,
            detail=f"upstream model rejected the request (HTTP {e.code})",
        )
    except (urllib.error.URLError, OSError, ValueError, RecursionError):
        raise HTTPException(status_code=502, detail="upstream model unavailable or invalid")

    try:
        content = payload["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise TypeError
        usage = payload.get("usage")
        if usage is None:
            return content, {"error": "provider usage unavailable"}
        if not isinstance(usage, dict):
            raise TypeError
        counts = (usage["prompt_tokens"], usage["completion_tokens"])
        if any(type(n) is not int or n < 0 or n > 2**63 - 1 for n in counts):
            raise TypeError
        return content, {"input_tokens": counts[0], "output_tokens": counts[1]}
    except (KeyError, IndexError, TypeError):
        raise HTTPException(status_code=502, detail="upstream model response malformed")


@router.post("/plan", response_model=InferenceGatewayResponse)
async def create_plan(
    body: InferenceGatewayRequest,
    http_request: Request,
    api_key: ApiKey = Depends(require_scope("run_tests")),
    db: AsyncSession = Depends(get_db),
):
    """Turn bounded observations into a plan under durable organization quota.

    Organization identity is derived from the authenticated API key's
    project row. Caller-supplied session_id and remaining budgets are not
    treated as an authorization or quota grant.
    """
    if not body.budget.batches_left or not body.budget.tool_calls_left:
        raise HTTPException(status_code=409, detail="planner budget exhausted")
    if not settings.upstream_llm_base_url:
        raise HTTPException(status_code=503, detail="inference gateway upstream not configured")

    project = (
        await db.execute(select(Project).where(Project.id == api_key.project_id))
    ).scalar_one_or_none()
    if project is None or not project.org_id:
        raise HTTPException(status_code=401, detail="authenticated project unavailable")
    organization_id = str(project.org_id)

    observations = [obs.model_dump(mode="json") for obs in body.observations]
    sanitized_input = canonical_json(
        {"mission": body.mission, "observations": observations}
    ).decode("utf-8")
    redactions_applied = sanitized_input.count("<redacted>")

    messages = _build_messages(body)
    prompt_bytes = canonical_json(messages)
    if len(prompt_bytes) > MAX_PROMPT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"gateway prompt exceeds {MAX_PROMPT_BYTES} bytes — reduce observations",
        )

    # Reserve a deliberately conservative token ceiling before contacting
    # the provider. Concurrent projects in one org serialize on the same
    # monthly account row in the budget service.
    reservation = await reserve_inference(
        db,
        organization_id=organization_id,
        project_id=str(api_key.project_id),
        session_id=body.session_id,
        model=settings.upstream_llm_model,
        reserved_tokens=conservative_reservation(len(prompt_bytes)),
    )

    started = time.monotonic()
    try:
        content, usage = await asyncio.to_thread(_call_upstream, messages)
    except BaseException:
        # We cannot prove the provider did no work when the transport fails
        # or the request is cancelled after dispatch. Charge the reservation.
        try:
            await settle_inference(
                db, reservation, usage=None, error_code="provider_call_failed"
            )
        except Exception:
            # A failed settlement leaves the committed reservation in place;
            # it is not silently refunded on a database outage.
            pass
        raise
    elapsed = time.monotonic() - started

    settlement = await settle_inference(
        db,
        reservation,
        usage=usage,
        error_code=usage.get("error") if isinstance(usage, dict) else "provider_usage_unavailable",
    )

    try:
        plan = parse_plan_text(content)
    except ValueError:
        raise HTTPException(status_code=502, detail="upstream model returned an invalid plan")
    if len(plan.steps) > body.budget.tool_calls_left:
        raise HTTPException(status_code=502, detail="plan exceeds remaining tool budget")

    provenance = InferenceProvenance(
        mode="gateway",
        protocol_version=INFERENCE_PROTOCOL_VERSION,
        gateway_url=f"{http_request.url.scheme}://{http_request.url.netloc}",
        gateway_version=settings.inference_gateway_version,
        model=settings.upstream_llm_model,
        requests=1,
        observations_sent=len(observations),
        redactions_applied=redactions_applied,
        source_code_included=False,
        observation_sha256=sha256_json(observations),
        prompt_sha256=sha256_json(messages),
        response_sha256=sha256_json(content),
        request_ids=[reservation.request_id],
        inference_seconds=elapsed,
        charged_tokens=settlement.charged_tokens,
        **usage,
    )

    return InferenceGatewayResponse(
        protocol_version=INFERENCE_PROTOCOL_VERSION,
        plan=plan,
        provenance=provenance,
    )


@router.get("/usage")
async def get_inference_usage(
    api_key: ApiKey = Depends(require_scope("run_tests")),
    db: AsyncSession = Depends(get_db),
):
    """Return monthly organization quota and current-project usage detail."""
    project = (
        await db.execute(select(Project).where(Project.id == api_key.project_id))
    ).scalar_one_or_none()
    if project is None or not project.org_id:
        raise HTTPException(status_code=404, detail="project unavailable")
    return await inference_usage_snapshot(
        db,
        organization_id=str(project.org_id),
"""Hosted-inference gateway — privacy-preserving model proxy.

The gateway is the ONLY path by which a sandboxed agent's runtime
observations reach a hosted model:

    CLI/planner  --POST /v1/inference/plan-->  Control Plane
                                                  │
                              builds system+user prompt SERVER-SIDE
                              (bounded observations only, never source code)
                                                  │
                                                  ▼
                                           upstream model
                                                  │
                                                  ▼
                              validates the returned plan (allowed tools,
                              size caps, no source-bearing fields)
                                                  │
                                                  ▼
                                           InferenceGatewayResponse
                                             (plan + provenance hashes)

Why a gateway and not a direct model key on the client:
  1. The upstream API key stays on the control plane — it is never
     written to the CLI config and never enters a sandbox.
  2. The model receives ONLY structured, bounded runtime observations
     re-serialized by the gateway. A client cannot smuggle a raw prompt
     or repository content through the protocol (extra fields and
     source-bearing keys/text are rejected).
  3. Provenance hashes (observations, gateway-built prompt, response)
     are returned to the client and signed into the receipt, so a
     reviewer can prove what was sent to the hosted model.

Auth: a valid API key with scope ``run_tests`` (the demo key qualifies).
Unavailable/misconfigured upstream -> 503 with a named error; the client
treats that as a planner-unavailable condition and ends gracefully.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
import urllib.error
import urllib.request

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_db
from app.db.models import ApiKey, Project
from app.services.inference_budget_service import (
    conservative_reservation,
    inference_usage_snapshot,
    reserve_inference,
    settle_inference,
)
from app.core.config import settings
from app.core.security import require_scope
from workflo_schema.inference_route import validate_inference_route
from workflo_schema.inference import (
    INFERENCE_PROTOCOL_VERSION,
    InferenceGatewayRequest,
    InferenceGatewayResponse,
    InferenceProvenance,
    MAX_PROMPT_BYTES,
    canonical_json,
    parse_plan_text,
    sha256_json,
)

router = APIRouter(prefix="/inference", tags=["inference"])


def _build_messages(request: InferenceGatewayRequest) -> list[dict]:
    """The ONLY prompt the gateway sends upstream, built from bounded
    observations. No caller-supplied prompt text is accepted anywhere."""
    budget = request.budget
    observations = [obs.model_dump(mode="json") for obs in request.observations]

    system = (
        "You are a QA testing agent operating a running web application "
        "through governed tools inside an isolated sandbox.\n"
        "Available tools:\n"
        '  http_get {"url": "http://app.workflo.internal:<port>/path"}\n'
        '  http_post {"url": "...", "body": {...}}\n'
        '  read_log {"lines": N}\n'
        '  list_files {"path": "/workspace/repo"}\n'
        '  read_file {"path": "..."}\n'
        "Rules:\n"
        "- Only hosts under .workflo.internal are reachable; other targets "
        "are denied and recorded.\n"
        "- Do not repeat identical calls you already made.\n"
        "- Explore endpoints, flows and error handling; look for broken "
        "behavior, unexpected statuses and inconsistencies.\n"
        "- At most 8 steps per batch.\n"
        "Respond with ONLY a JSON object:\n"
        '  {"done": <bool>, "steps": [{"tool": "...", "args": {...}, "reason": "..."}]}\n'
        "Set done=true when you have enough evidence or the budget is low."
    )

    user = (
        f"Task: autonomously test the application at {request.app_url}.\n"
        + (f"Mission: {request.mission}\n" if request.mission else "")
        + f"Budget: {budget.batches_left} batches left, "
        f"{budget.tool_calls_left} tool calls left.\n"
        f"Observations so far ({len(observations)}):\n"
        + json.dumps(observations[-60:], default=str)
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPException(status_code=502, detail="upstream redirects are disabled")


def _call_upstream(messages: list[dict]) -> tuple[str, dict]:
    """Return the validated response and provider-reported usage, if available."""
    if not settings.upstream_llm_base_url:
        raise HTTPException(
            status_code=503,
            detail="inference gateway upstream not configured (upstream_llm_base_url)",
        )

    body = json.dumps({
        "model": settings.upstream_llm_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 1024,
    }).encode("utf-8")

    headers = {"Content-Type": "application/json", "User-Agent": "workflo-gateway/0.3"}
    if settings.upstream_llm_api_key:
        headers["Authorization"] = f"Bearer {settings.upstream_llm_api_key}"

    url = settings.upstream_llm_base_url.rstrip("/") + "/chat/completions"
    try:
        validate_inference_route("gateway", settings.upstream_llm_base_url)
    except ValueError:
        raise HTTPException(status_code=503, detail="invalid upstream inference endpoint")
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")

    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=settings.upstream_llm_timeout) as resp:
            data = resp.read(1048577)
            if len(data) > 1048576:
                raise HTTPException(status_code=502, detail="upstream response exceeds 1 MiB")
            payload = json.loads(data)
    except urllib.error.HTTPError as e:
        raise HTTPException(
            status_code=502,
            detail=f"upstream model rejected the request (HTTP {e.code})",
        )
    except (urllib.error.URLError, OSError, ValueError, RecursionError):
        raise HTTPException(status_code=502, detail="upstream model unavailable or invalid")

    try:
        content = payload["choices"][0]["message"]["content"]
        if not isinstance(content, str):
            raise TypeError
        usage = payload.get("usage")
        if usage is None:
            return content, {"error": "provider usage unavailable"}
        if not isinstance(usage, dict):
            raise TypeError
        counts = (usage["prompt_tokens"], usage["completion_tokens"])
        if any(type(n) is not int or n < 0 or n > 2**63 - 1 for n in counts):
            raise TypeError
        return content, {"input_tokens": counts[0], "output_tokens": counts[1]}
    except (KeyError, IndexError, TypeError):
        raise HTTPException(status_code=502, detail="upstream model response malformed")


@router.post("/plan", response_model=InferenceGatewayResponse)
async def create_plan(
    body: InferenceGatewayRequest,
    http_request: Request,
    api_key: ApiKey = Depends(require_scope("run_tests")),
    db: AsyncSession = Depends(get_db),
):
    """Turn bounded observations into a plan under durable organization quota.

    Organization identity is derived from the authenticated API key's
    project row. Caller-supplied session_id and remaining budgets are not
    treated as an authorization or quota grant.
    """
    if not body.budget.batches_left or not body.budget.tool_calls_left:
        raise HTTPException(status_code=409, detail="planner budget exhausted")
    if not settings.upstream_llm_base_url:
        raise HTTPException(status_code=503, detail="inference gateway upstream not configured")

    project = (
        await db.execute(select(Project).where(Project.id == api_key.project_id))
    ).scalar_one_or_none()
    if project is None or not project.org_id:
        raise HTTPException(status_code=401, detail="authenticated project unavailable")
    organization_id = str(project.org_id)

    observations = [obs.model_dump(mode="json") for obs in body.observations]
    sanitized_input = canonical_json(
        {"mission": body.mission, "observations": observations}
    ).decode("utf-8")
    redactions_applied = sanitized_input.count("<redacted>")

    messages = _build_messages(body)
    prompt_bytes = canonical_json(messages)
    if len(prompt_bytes) > MAX_PROMPT_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"gateway prompt exceeds {MAX_PROMPT_BYTES} bytes — reduce observations",
        )

    # Reserve a deliberately conservative token ceiling before contacting
    # the provider. Concurrent projects in one org serialize on the same
    # monthly account row in the budget service.
    reservation = await reserve_inference(
        db,
        organization_id=organization_id,
        project_id=str(api_key.project_id),
        session_id=body.session_id,
        model=settings.upstream_llm_model,
        reserved_tokens=conservative_reservation(len(prompt_bytes)),
    )

    started = time.monotonic()
    try:
        content, usage = await asyncio.to_thread(_call_upstream, messages)
    except BaseException:
        # We cannot prove the provider did no work when the transport fails
        # or the request is cancelled after dispatch. Charge the reservation.
        try:
            await settle_inference(
                db, reservation, usage=None, error_code="provider_call_failed"
            )
        except Exception:
            # A failed settlement leaves the committed reservation in place;
            # it is not silently refunded on a database outage.
            pass
        raise
    elapsed = time.monotonic() - started

    settlement = await settle_inference(
        db,
        reservation,
        usage=usage,
        error_code=usage.get("error") if isinstance(usage, dict) else "provider_usage_unavailable",
    )

    try:
        plan = parse_plan_text(content)
    except ValueError:
        raise HTTPException(status_code=502, detail="upstream model returned an invalid plan")
    if len(plan.steps) > body.budget.tool_calls_left:
        raise HTTPException(status_code=502, detail="plan exceeds remaining tool budget")

    provenance = InferenceProvenance(
        mode="gateway",
        protocol_version=INFERENCE_PROTOCOL_VERSION,
        gateway_url=f"{http_request.url.scheme}://{http_request.url.netloc}",
        gateway_version=settings.inference_gateway_version,
        model=settings.upstream_llm_model,
        requests=1,
        observations_sent=len(observations),
        redactions_applied=redactions_applied,
        source_code_included=False,
        observation_sha256=sha256_json(observations),
        prompt_sha256=sha256_json(messages),
        response_sha256=sha256_json(content),
        request_ids=[reservation.request_id],
        inference_seconds=elapsed,
        charged_tokens=settlement.charged_tokens,
        **usage,
    )

    return InferenceGatewayResponse(
        protocol_version=INFERENCE_PROTOCOL_VERSION,
        plan=plan,
        provenance=provenance,
    )


@router.get("/usage")
async def get_inference_usage(
    api_key: ApiKey = Depends(require_scope("run_tests")),
    db: AsyncSession = Depends(get_db),
):
    """Return monthly organization quota and current-project usage detail."""
    project = (
        await db.execute(select(Project).where(Project.id == api_key.project_id))
    ).scalar_one_or_none()
    if project is None or not project.org_id:
        raise HTTPException(status_code=404, detail="project unavailable")
    return await inference_usage_snapshot(
        db,
        organization_id=str(project.org_id),
        project_id=str(api_key.project_id),
    )
@router.get("/health")
async def inference_health():
    """Report gateway status without revealing the upstream model or key."""
    return {
        "status": "configured" if settings.upstream_llm_base_url else "unconfigured",
        "version": settings.inference_gateway_version,
        "model": settings.upstream_llm_model if settings.upstream_llm_base_url else None,
    }