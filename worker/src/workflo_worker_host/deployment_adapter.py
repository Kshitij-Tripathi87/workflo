"""Restricted Kubernetes image mutation and independent deployment observation."""
import ssl
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
from workflo_schema.contracts.assurance import DeploymentTarget

ACTION_ANNOTATION = "workflo.dev/deployment-action"

class TargetMismatch(ValueError):
    pass

@dataclass(frozen=True)
class ExecutionCapability:
    action_id: str
    project_id: str
    target: DeploymentTarget
    image: str
    expires_at: datetime
    inspect_only: bool

@dataclass(frozen=True)
class DeploymentEffect:
    status: Literal["applied", "recovered", "unknown"]
    resource_version: str | None

class KubernetesDeployment:
    def __init__(self, *, endpoint: str, project_id: str, target: DeploymentTarget, token_path: Path,
                 ca_path: Path, read_only: bool):
        url = urlsplit(endpoint)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path not in {"", "/"} or url.query or url.fragment):
            raise ValueError("expected a dedicated HTTPS Kubernetes API origin")
        self.project_id = project_id
        self.target = target
        self.read_only = read_only
        self.token_path = token_path
        self.client = httpx.AsyncClient(base_url=endpoint, verify=ssl.create_default_context(
            cafile=str(ca_path)), timeout=8, follow_redirects=False, trust_env=False)
        self.path = f"/apis/apps/v1/namespaces/{target.namespace}/deployments/{target.deployment}"

    async def close(self):
        await self.client.aclose()

    async def request(self, method, **kwargs):
        token = self.token_path.read_text(encoding="utf-8").strip()
        headers = {"Authorization": f"Bearer {token}"}
        if method == "PATCH":
            if self.read_only:
                raise TargetMismatch("observer cannot mutate target")
            headers["Content-Type"] = "application/json-patch+json"
        response = await self.client.request(method, self.path, headers=headers, **kwargs)
        response.raise_for_status()
        return response.json()

    def inspect(self, deployment):
        metadata = deployment["metadata"]
        if (metadata.get("uid") != self.target.uid or metadata.get("name") != self.target.deployment
                or metadata.get("namespace") != self.target.namespace or deployment.get("kind") != "Deployment"):
            raise TargetMismatch("deployment identity does not match the pinned target")
        containers = deployment["spec"]["template"]["spec"]["containers"]
        matches = [(index, container) for index, container in enumerate(containers)
                   if container["name"] == self.target.container]
        if len(matches) != 1:
            raise TargetMismatch("pinned container is unavailable")
        return metadata, *matches[0]

    async def apply(self, capability: ExecutionCapability) -> DeploymentEffect:
        if (self.read_only or capability.project_id != self.project_id or capability.target != self.target
                or datetime.now(UTC) >= capability.expires_at):
            raise TargetMismatch("deployment capability is outside the adapter scope")
        current = await self.request("GET")
        metadata, index, container = self.inspect(current)
        annotations = metadata.get("annotations") or {}
        version = metadata["resourceVersion"]
        if annotations.get(ACTION_ANNOTATION) == capability.action_id:
            if container["image"] == capability.image:
                return DeploymentEffect("recovered", version)
            return DeploymentEffect("unknown", version)
        if capability.inspect_only or datetime.now(UTC) >= capability.expires_at:
            return DeploymentEffect("unknown", version)

        prefix = f"/spec/template/spec/containers/{index}"
        marker = "/metadata/annotations/workflo.dev~1deployment-action"
        patch = [
            {"op": "test", "path": "/metadata/uid", "value": self.target.uid},
            {"op": "test", "path": "/metadata/resourceVersion", "value": version},
            {"op": "test", "path": f"{prefix}/name", "value": self.target.container},
            {"op": "replace", "path": f"{prefix}/image", "value": capability.image},
        ]
        if metadata.get("annotations") is None:
            patch.append({"op": "add", "path": "/metadata/annotations", "value": {}})
        patch.append({"op": "add", "path": marker, "value": capability.action_id})
        result = await self.request("PATCH", json=patch)
        metadata, _, container = self.inspect(result)
        if (metadata.get("annotations", {}).get(ACTION_ANNOTATION) != capability.action_id
                or container["image"] != capability.image):
            return DeploymentEffect("unknown", metadata["resourceVersion"])
        return DeploymentEffect("applied", metadata["resourceVersion"])

    async def observe(self):
        if not self.read_only:
            raise TargetMismatch("independent observer requires read-only configuration")
        deployment = await self.request("GET")
        metadata, _, container = self.inspect(deployment)
        action_id = (metadata.get("annotations") or {}).get(ACTION_ANNOTATION)
        spec, status = deployment["spec"], deployment.get("status", {})
        replicas = spec.get("replicas", 1)
        ready = (
            replicas > 0 and status.get("observedGeneration") == metadata["generation"]
            and all(status.get(name, 0) == replicas for name in
                    ("replicas", "updatedReplicas", "readyReplicas", "availableReplicas"))
            and any(c.get("type") == "Available" and c.get("status") == "True"
                    for c in status.get("conditions", []))
        )
        return action_id, metadata["resourceVersion"], container["image"], ready
