#!/bin/sh
set -eu
base=/srv/workflo-m1-sandbox
repo=/mnt/c/Users/21330/OneDrive/Documents/Workflo/org-workflo/docs/deployment-assurance
install -d -m 755 /usr/local/libexec "$base/qa-bin"
install -m 700 "$repo/customer_qa_broker.py" /usr/local/libexec/workflo-m1-qa-broker
printf '%s\n' 'm1-qa ALL=(root) NOPASSWD: /usr/local/libexec/workflo-m1-qa-broker' > /etc/sudoers.d/workflo-m1-qa
chmod 440 /etc/sudoers.d/workflo-m1-qa
visudo -cf /etc/sudoers.d/workflo-m1-qa
printf '%s\n' '#!/bin/sh' 'exec /usr/bin/sudo -n /usr/local/libexec/workflo-m1-qa-broker "$@"' > "$base/qa-bin/docker"
chmod 755 "$base/qa-bin/docker"
install -m 555 "$repo/demo_nginx_qa.py" "$base/demo-nginx-qa"
project=$(python3 -c 'import json; print(json.load(open("/var/lib/workflo-m1-rehearsal/enterprise-evidence/intent.json"))["project_id"])')
action=$(python3 -c 'import json; print(json.load(open("/var/lib/workflo-m1-rehearsal/enterprise-evidence/admitted.json"))["action_id"])')
endpoint=$(python3 -c 'import json; print(json.load(open("/var/lib/workflo-m1-rehearsal/enterprise-private/m1-control/session.json"))["api"])')
runuser -u m1-qa -- env PATH="$base/qa-bin:/usr/bin:/bin" "$base/venv/bin/python" -m workflo_worker_host.deployment_qa \
 --contract /var/lib/workflo-m1-rehearsal/enterprise-private/m1-qa/contract.json \
 --intent /var/lib/workflo-m1-rehearsal/enterprise-private/m1-qa/intent.json \
 --action-id "$action" --suite "$base/demo-nginx-qa" \
 --key /var/lib/workflo-m1-rehearsal/enterprise-private/m1-qa/qa_producer.pem --key-version 1 \
 --report /var/lib/workflo-m1-rehearsal/enterprise-private/m1-qa/report.json \
 --packet /var/lib/workflo-m1-rehearsal/enterprise-private/m1-qa/packet.json --control-plane "$endpoint"
