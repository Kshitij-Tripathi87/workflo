#!/bin/sh
set -eu
root=/var/lib/workflo-m1-rehearsal
out=/mnt/c/Users/21330/OneDrive/Documents/Workflo/org-workflo/docs/deployment-assurance/evidence/customer-sandbox
mkdir -p "$out"
for name in before.json observed.json admitted.json run-summary.json contract.json intent.json public-enrollments.json; do
  if test -f "$root/enterprise-evidence/$name"; then cp "$root/enterprise-evidence/$name" "$out/$name"; fi
done
for name in signer-profile.json challenge.json policy-checks.json; do
  cp "$root/customer-signer/evidence/$name" "$out/$name"
done
docker exec workflo-m1-local-control-plane kubectl --kubeconfig=/etc/kubernetes/admin.conf -n workflo-m1-demo get deployment workflo-m1-target -o json > "$out/after.json"
docker stop --timeout 20 workflo-m1-local-control-plane workflo-customer-vault workflo-enterprise-postgres
docker inspect workflo-m1-local-control-plane workflo-customer-vault workflo-enterprise-postgres --format '{{.Name}} {{.State.Status}}'
pgrep -u m1-control,m1-worker,m1-observer,m1-qa -a || true
