#!/bin/sh
set -eu
image='docker.io/nginxinc/nginx-unprivileged@sha256:209331cfcaec00da781f5b8a38e0d1c0abd00cb2b51e6ad385a30abbbdb04e15'
cid=$(docker create --network none --cap-drop ALL --security-opt no-new-privileges --memory 512m --cpus 1 --pids-limit 128 --read-only --tmpfs /tmp:rw,nosuid,nodev,size=64m --log-driver none "$image")
trap 'docker rm -f "$cid" >/dev/null' EXIT
docker start "$cid" >/dev/null
sleep 2
/var/lib/workflo-m1-rehearsal/demo-nginx-qa "$cid" > /var/lib/workflo-m1-rehearsal/demo-qa-report.json
cat /var/lib/workflo-m1-rehearsal/demo-qa-report.json
sha256sum /var/lib/workflo-m1-rehearsal/demo-qa-report.json
