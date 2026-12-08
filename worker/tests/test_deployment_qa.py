import json

import pytest
from workflo_schema.contracts.canonical import sha256_digest
from workflo_worker_host.deployment_qa import image_config_digest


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
