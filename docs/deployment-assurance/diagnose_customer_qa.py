from pathlib import Path

from workflo_worker_host.deployment_qa import run_suite

image_digest = "sha256:209331cfcaec00da781f5b8a38e0d1c0abd00cb2b51e6ad385a30abbbdb04e15"
report = run_suite(
    "docker.io/nginxinc/nginx-unprivileged@" + image_digest, image_digest,
    Path("/srv/workflo-m1-sandbox/demo-nginx-qa"),
    "sha256:0a0e7c17139d95b64ed603e5aa5ffb4e6f93909a28c305c36dc8e546b59c9088",
)
print(report.decode())
