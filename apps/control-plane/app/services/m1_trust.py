"""Operator-controlled strict admission policy and GitHub commit verification."""

import asyncio
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import re
from typing import Annotated

import httpx
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import Field, field_validator, model_validator
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import utc_now
from app.db.models import M1DispatchIntent, M1RunnerLease, M1RunnerPresence
from app.services.m1_admission import (
    AdmissionModel, AdmissionRejected, Digest, Identifier, ProfileRef, ResourceLimits,
    RunAdmissionRequest, StrictApproval, require_store, unavailable,
)
from workflo_schema.contracts import ExecutionPolicyBundleV1
from workflo_schema.contracts.canonical import digest_of


RUNNER_FRESHNESS_SECONDS = 60
REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}")
COMMIT = re.compile(r"[0-9a-f]{40}")


def hash_bytes(value: bytes) -> str:
    return "sha256:" + sha256(value).hexdigest()


class ProjectApproval(AdmissionModel):
    repositories: Annotated[tuple[str, ...], Field(min_length=1)]
    profile: ProfileRef
    policy_bundle: ExecutionPolicyBundleV1
    image_digest: Digest
    max_pending_runs: Annotated[int, Field(ge=1, le=1000)] = 16

    @field_validator("repositories")
    @classmethod
    def repositories_are_exact_names(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        if any(not REPOSITORY.fullmatch(value) or value.split("/")[1] in {".", ".."} for value in values):
            raise ValueError("repositories must be exact GitHub owner/repository names")
        return values


class RunnerRegistration(AdmissionModel):
    project_id: Identifier
    pool_id: Identifier | None = None
    public_key_hex: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    image_digest: Digest
    capacity: ResourceLimits
    verified_until: datetime

    @field_validator("verified_until")
    @classmethod
    def require_offset(cls, value: datetime) -> datetime:
        if value.utcoffset() is None:
            raise ValueError("verified_until must have a UTC offset")
        return value

    @property
    def key_digest(self) -> str:
        return hash_bytes(bytes.fromhex(self.public_key_hex))

    def approved(self, project: ProjectApproval, now: datetime) -> bool:
        return self.image_digest == project.image_digest and self.verified_until > now.replace(tzinfo=timezone.utc)

    def fits(self, resources: dict) -> bool:
        return all(resources[field] <= value for field, value in self.capacity.model_dump().items())


class TrustConfig(AdmissionModel):
    projects: dict[Identifier, ProjectApproval]
    runners: dict[Identifier, RunnerRegistration]

    @model_validator(mode="after")
    def registry_is_bound(self):
        keys = set()
        for runner in self.runners.values():
            if runner.project_id not in self.projects or runner.public_key_hex in keys:
                raise ValueError("runner registration must reference a project and a unique key")
            keys.add(runner.public_key_hex)
        return self


class GitHubCommitVerifier:
    def __init__(self, token: str = "", *, transport: httpx.AsyncBaseTransport | None = None):
        self._token = token
        self._transport = transport

    async def verify(self, repository: str, commit: str) -> None:
        if not REPOSITORY.fullmatch(repository) or not COMMIT.fullmatch(commit):
            raise AdmissionRejected(400, "INVALID_REQUEST", "Invalid GitHub repository or commit.")
        headers = {"Accept": "application/vnd.github.sha", "User-Agent": "Workflo-M1",
                   "X-GitHub-Api-Version": "2026-03-10"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        try:
            async with asyncio.timeout(6):
                async with httpx.AsyncClient(
                    base_url="https://api.github.com", headers=headers, follow_redirects=False,
                    trust_env=False, timeout=4, transport=self._transport,
                ) as client:
                    async with client.stream("GET", f"/repos/{repository}/commits/{commit}") as response:
                        if response.status_code in {404, 422}:
                            raise AdmissionRejected(403, "REPOSITORY_ACCESS_DENIED", "GitHub could not verify the repository revision.")
                        if response.status_code != 200:
                            raise unavailable()
                        result = bytearray()
                        async for chunk in response.aiter_bytes(chunk_size=64):
                            result.extend(chunk)
                            if len(result) > 64:
                                raise unavailable()
                        if result.strip() != commit.encode("ascii"):
                            raise AdmissionRejected(403, "REPOSITORY_ACCESS_DENIED", "GitHub returned a different revision.")
        except (httpx.HTTPError, TimeoutError):
            raise unavailable() from None


class M1Trust:
    def __init__(self, config_path: str, signing_key_path: str, github: GitHubCommitVerifier):
        self._config_path = Path(config_path)
        self._key_path = Path(signing_key_path)
        self._github = github

    def load(self) -> tuple[TrustConfig, Ed25519PrivateKey]:
        try:
            with self._config_path.open("rb") as stream:
                config = stream.read(1024 * 1024 + 1)
            with self._key_path.open("rb") as stream:
                key_data = stream.read(16 * 1024 + 1)
            if len(config) > 1024 * 1024 or len(key_data) > 16 * 1024:
                raise unavailable()
            registry = TrustConfig.model_validate_json(config)
            key = serialization.load_pem_private_key(key_data, password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise unavailable()
            return registry, key
        except (OSError, TypeError, ValueError, UnsupportedAlgorithm):
            raise unavailable() from None

    async def approve(self, db: AsyncSession, request: RunAdmissionRequest, *, actor_id: str) -> StrictApproval:
        await require_store(db, runner_claims=True)
        config, _ = self.load()
        project = config.projects.get(request.project_id)
        if project is None:
            raise unavailable()
        if request.source.repository not in project.repositories:
            raise AdmissionRejected(403, "REPOSITORY_ACCESS_DENIED", "Repository is not approved for this project.")
        if request.profile != project.profile:
            raise AdmissionRejected(422, "PROFILE_NOT_APPROVED", "The profile is not approved for this project.")
        if request.policy.id != project.policy_bundle.bundle_id or request.policy.digest != project.policy_bundle.digest():
            raise AdmissionRejected(422, "POLICY_REJECTED", "The policy is not approved for this project.")
        await self._github.verify(request.source.repository, request.source.commit)
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:binding, 0))"), {
            "binding": digest_of(["m1-admission-quota", request.project_id]),
        })
        pending = await db.scalar(select(func.count()).select_from(M1DispatchIntent).where(
            M1DispatchIntent.project_id == request.project_id,
        ))
        if pending >= project.max_pending_runs:
            raise AdmissionRejected(429, "QUOTA_EXCEEDED", "The project's strict run quota is exhausted.")
        now = utc_now()
        resources = request.resources.model_dump()
        for runner_id, runner in sorted(config.runners.items()):
            selector = request.runner_selector
            if (runner.project_id != request.project_id or not runner.approved(project, now) or not runner.fits(resources)
                or (selector.runner_id is not None and selector.runner_id != runner_id)
                or (selector.pool_id is not None and selector.pool_id != runner.pool_id)):
                continue
            presence = await db.scalar(select(M1RunnerPresence).where(
                M1RunnerPresence.project_id == request.project_id, M1RunnerPresence.runner_id == runner_id,
                M1RunnerPresence.key_digest == runner.key_digest,
                M1RunnerPresence.seen_at > now - timedelta(seconds=RUNNER_FRESHNESS_SECONDS),
            ).with_for_update())
            if presence is None:
                continue
            # An expired lease represents uncertain cleanup. Never route further work there.
            stalled = await db.scalar(select(M1RunnerLease.attempt_id).where(
                M1RunnerLease.project_id == request.project_id, M1RunnerLease.runner_id == runner_id,
                M1RunnerLease.expires_at <= now,
            ).limit(1))
            if stalled is not None:
                continue
            if not request.queue_if_busy and await db.scalar(select(M1DispatchIntent.attempt_id).where(
                M1DispatchIntent.project_id == request.project_id, M1DispatchIntent.runner_id == runner_id,
            ).limit(1)) is not None:
                continue
            return StrictApproval(
                project_id=request.project_id, repository=request.source.repository, commit=request.source.commit,
                profile=project.profile, policy_bundle=project.policy_bundle, image_digest=project.image_digest,
                runner_id=runner_id, pool_id=runner.pool_id,
                valid_until=min(runner.verified_until, (presence.seen_at + timedelta(seconds=RUNNER_FRESHNESS_SECONDS)).replace(tzinfo=timezone.utc)),
            )
        raise AdmissionRejected(422, "RUNNER_INELIGIBLE", "No approved runner is currently available.")
