import { execFileSync } from 'node:child_process';
import { writeFileSync } from 'node:fs';
const repo='Kshitij-Tripathi87/workflo';
const runs=[];
for(const id of ['48229476708','48229477100']) {
  const info=JSON.parse(execFileSync('gh',['run','view',id,'--repo',repo,'--json','headSha,conclusion,url,name'],{encoding:'utf8'}));
  const log=execFileSync('gh',['run','view',id,'--repo',repo,'--log'],{encoding:'utf8',maxBuffer:8*1024*1024});
  const lines=log.split('\n').filter(line=>/\b\d+ passed(?:,| in)|test_concurrent_admission_replay_and_project_isolation.*PASSED|test_worker_bundle_and_independent_receipt_publication.*PASSED|test_real_postgres_forced_rls_and_api_key_auth.*PASSED|ok: 34 schemas/i.test(line));
  runs.push({...info,selected_log_lines:lines});
}
writeFileSync('docs/deployment-assurance/evidence/customer-repair905/hosted-ci.json',JSON.stringify({
  rehearsed_commit:'905b9b4a208ba747fbdab4560ef9f5f832ace8c1',
  ci_commit:'ae739536bf6a39cfac16971ffe65ce1b88ba6720',
  distinction:'CI ran on descendant ae73953; the application source matches rehearsed 905b9b4. Subsequent commits contain qualification tooling and evidence.',runs},null,2));
console.log(JSON.stringify(runs,null,2));
