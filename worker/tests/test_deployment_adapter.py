import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import certifi
import httpx
import pytest
from workflo_schema.contracts.assurance import DeploymentTarget
from workflo_worker_host.deployment_adapter import (
    ACTION_ANNOTATION,
    ExecutionCapability,
    KubernetesDeployment,
    TargetMismatch,
)

TARGET = DeploymentTarget(cluster="demo", namespace="demo", deployment="demo", container="app", uid="demo-uid")
IMAGE = "registry.test/demo@sha256:" + "a" * 64


def document(action=None, *, uid=TARGET.uid, ready=True):
    return {
        "kind": "Deployment",
        "metadata": {"uid": uid, "namespace": "demo", "name": "demo", "resourceVersion": "7", "generation": 3,
                     "annotations": {ACTION_ANNOTATION: action} if action else {}},
        "spec": {"replicas": 1, "template": {"spec": {"containers": [{"name": "app", "image": IMAGE}]}}},
        "status": {"replicas": 1, "updatedReplicas": 1, "readyReplicas": 1, "availableReplicas": 1,
                   "observedGeneration": 3 if ready else 2, "conditions": [{"type": "Available", "status": "True"}]},
    }


def make_adapter(handler, tmp_path, *, read_only=False):
    import json

    token = tmp_path / "token"
    token.write_text("test-token")
    (tmp_path / "ca.pem").write_bytes(Path(certifi.where()).read_bytes())
    adapter = KubernetesDeployment(endpoint="https://kube.test", project_id="project", target=TARGET,
                                   token_path=token, ca_path=tmp_path / "ca.pem",
                                   read_only=read_only)

    async def run(operation):
        await adapter.client.aclose()
        async with httpx.AsyncClient(base_url="https://kube.test", transport=httpx.MockTransport(handle)) as client:
            adapter.client = client
            return await operation(adapter)

    def handle(request):
        assert request.url.path == "/apis/apps/v1/namespaces/demo/deployments/demo"
        assert request.headers["Authorization"] == "Bearer test-token"
        return handler(request.method, json.loads(request.content) if request.content else None)

    return lambda operation: asyncio.run(run(operation)), handle


def test_pinned_patch_and_read_only_recovery(tmp_path):
    methods = []
    state = document()

    def handler(method, patch):
        nonlocal state
        methods.append(method)
        if method == "PATCH":
            assert [op["path"] for op in patch] == [
                "/metadata/uid", "/metadata/resourceVersion", "/spec/template/spec/containers/0/name",
                "/spec/template/spec/containers/0/image", "/metadata/annotations/workflo.dev~1deployment-action",
            ]
            assert patch[1]["value"] == "7"
            assert patch[3]["value"] == IMAGE
            state = document("act_test")
        return httpx.Response(200, json=state)

    run, _ = make_adapter(handler, tmp_path)
    expires = datetime.now(UTC) + timedelta(seconds=60)
    initial = ExecutionCapability("act_test", "project", TARGET, IMAGE, expires, False)
    recovered = ExecutionCapability("act_test", "project", TARGET, IMAGE, expires, True)
    unknown = ExecutionCapability("act_other", "project", TARGET, IMAGE, expires, True)
    assert run(lambda adapter: adapter.apply(initial)).status == "applied"
    assert run(lambda adapter: adapter.apply(recovered)).status == "recovered"
    assert run(lambda adapter: adapter.apply(unknown)).status == "unknown"
    assert methods == ["GET", "PATCH", "GET", "GET"]


def test_observer_needs_current_generation_and_correct_uid(tmp_path):
    state = document("act_test", ready=False)

    def handler(method, _patch):
        assert method == "GET"
        return httpx.Response(200, json=state)

    run, _ = make_adapter(handler, tmp_path, read_only=True)
    assert run(lambda adapter: adapter.observe()) == ("act_test", "7", IMAGE, False)
    state = document("act_test", uid="recreated")
    with pytest.raises(TargetMismatch):
        run(lambda adapter: adapter.observe())
