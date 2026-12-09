import { readFileSync, writeFileSync } from 'node:fs';
const findings=JSON.parse(readFileSync('../.cache-m1/m1-live-rehearsal/repair905-gitleaks-final.json','utf8'));
const reviewed=findings.map(f=>{
  if(f.RuleID!=='generic-api-key') throw new Error('Unexpected scanner rule requires review');
  let reason;
  if(f.Match.startsWith('idempotency_key')) reason='Public signed-request replay identifier; no credential authority.';
  else if(f.Match.startsWith('key_fingerprint')) reason='SHA-256 fingerprint of the public Ed25519 key.';
  else if(f.File.endsWith('SHA256SUMS.json') && /^(api-final-(action|receipt)|secret-scan-review)\.json/.test(f.Match)) reason='SHA-256 digest of a public evidence file.';
  else throw new Error('Unexpected finding requires individual review: '+f.File+':'+f.StartLine);
  return {rule:f.RuleID,file:f.File,line:f.StartLine,disposition:'FALSE_POSITIVE',reason};
});
writeFileSync('docs/deployment-assurance/evidence/customer-repair905/secret-scan-review.json',JSON.stringify({
  scanner:'gitleaks 8.28.0; redacted dir scan',exit_code:1,finding_count:reviewed.length,
  actual_credential_value_scan:'Passed before WSL export, including bearer, Vault root/unseal/runtime token, database password and KEK; no private PEM material exported.',
  findings:reviewed},null,2));
console.log('Reviewed',reviewed.length,'non-secret scanner matches; no suppression rule installed.');
