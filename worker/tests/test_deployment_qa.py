import json

import pytest
from workflo_schema.contracts.canonical import sha256_digest
from workflo_worker_host.deployment_qa import engine_image_identity, image_config_digest


@pytest.mark.parametrize("engine_id", ["sha256:" + "1" * 64, "sha256:" + "2" * 64])
def test_classic_and_containerd_engine_ids_preserve_exact_manifest(engine_id):
    manifest, config = "sha256:" + "1" * 64, "sha256:" + "2" * 64
    image = "docker.io/nginxinc/nginx-unprivileged@" + manifest
    inspected = {"Id": engine_id, "RepoDigests": [image.removeprefix("docker.io/")]}
    assert engine_image_identity(inspected, image, manifest, config) == engine_id
    for changed in (
        {"Id": "sha256:" + "f" * 64, "RepoDigests": inspected["RepoDigests"]},
        {"Id": engine_id, "RepoDigests": ["evil.test/nginxinc/nginx-unprivileged@" + manifest]},
        {"Id": engine_id, "RepoDigests": ["nginxinc/nginx-unprivileged@sha256:" + "e" * 64]},
    ):
        with pytest.raises(ValueError):
            engine_image_identity(changed, image, manifest, config)


def test_manifest_bytes_identify_the_tested_config():
    config_digest = "sha256:" + "1" * 64
    raw = json.dumps({
        "schemaVersion": 2, "mediaType": "application/vnd.oci.image.manifest.v1+json",
        "config": {"digest": config_digest}, "layers": [],
    }).encode()
    assert image_config_digest(raw + b"\n", sha256_digest(raw)) == config_digest
    with pytest.raises(ValueError, match="differs"):
        image_config_digest(raw, "sha256:" + "f" * 64)


def test_platform_index_is_not_an_exact_tested_manifest():
    raw = b'{"schemaVersion":2,"mediaType":"application/vnd.oci.image.index.v1+json","manifests":[]}'
    with pytest.raises(ValueError, match="single-platform"):
        image_config_digest(raw, sha256_digest(raw))
