// Real API and database integration: no intercepted or fabricated responses.
import { execFileSync, spawnSync, spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import { writeFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';
const require = createRequire(import.meta.url);
const { chromium } = require(path.resolve('../.cache-m1/qualification-browser/node_modules/playwright-core'));
const session = JSON.parse(execFileSync('wsl', ['-d','Ubuntu','-u','root','--','cat',
  '/var/lib/workflo-m1-rehearsal/repair905-private/m1-control/session.json'], {encoding:'utf8'}));
const out = path.resolve('docs/deployment-assurance/evidence/customer-repair905');
mkdirSync(out, {recursive:true});
const cwd = path.resolve('apps/dashboard');
const next = path.join(cwd, 'node_modules/next/dist/bin/next');
const env = {...process.env, NEXT_PUBLIC_API_URL:session.api, NEXT_TELEMETRY_DISABLED:'1'};
const build = spawnSync(process.execPath, [next,'build'], {cwd,env,encoding:'utf8',timeout:180000});
writeFileSync(path.join(out,'dashboard-build.txt'), build.stdout+build.stderr);
if(build.status !== 0) throw new Error('Production build failed');
console.log('Production dashboard build passed.');
const server=spawn(process.execPath,[next,'start','--hostname','127.0.0.1','--port','3000'],{cwd,env,stdio:'ignore'});
let browser;
try {
  for(let i=0;i<60;i++) {
    try { if((await fetch('http://127.0.0.1:3000/assurance')).ok) break; } catch {}
    await new Promise(r=>setTimeout(r,1000));
  }
  browser=await chromium.launch({channel:'msedge',headless:true});
  const context=await browser.newContext({ignoreHTTPSErrors:true});
  const page=await context.newPage();
  const responses=[];
  page.on('response',r=>{if(r.url().startsWith(session.api+'/v2/assurance/')) responses.push({url:r.url(),status:r.status()});});
  await page.goto('http://127.0.0.1:3000/assurance');
  await page.getByLabel('Action ID',{exact:true}).fill(session.action_id);
  await page.getByLabel('Workflo access token',{exact:true}).fill(session.headers.Authorization.slice(7));
  const load=async()=>{await page.getByRole('button',{name:'Load or refresh action'}).click(); await page.getByRole('button',{name:'Load or refresh action'}).waitFor();};
  await load();
  await page.getByText('Verified by Workflo',{exact:true}).waitFor({timeout:20000});
  const text=await page.locator('main').innerText();
  for(const expected of ['consistent','verified','Ready',session.action_id]) if(!text.includes(expected)) throw new Error('Missing live field '+expected);
  await page.getByLabel('Workflo access token',{exact:true}).fill('');
  await page.screenshot({path:path.join(out,'dashboard-live.png'),fullPage:true});
  writeFileSync(path.join(out,'dashboard-live.txt'),await page.locator('main').innerText());
  const receipt='/var/lib/workflo-m1-rehearsal/repair905-private/m1-control/published/'+session.action_id+'.json';
  const move=(restore)=>execFileSync('wsl',['-d','Ubuntu','-u','root','--','python3','-c',
    'from pathlib import Path; import sys; p=Path(sys.argv[1]); q=p.with_suffix(".withheld"); (q if sys.argv[2]=="restore" else p).rename(p if sys.argv[2]=="restore" else q)',receipt,restore?'restore':'withhold']);
  move(false);
  try {
    await page.getByLabel('Workflo access token',{exact:true}).fill(session.headers.Authorization.slice(7));
    await load();
    await page.getByText('Unavailable to this session',{exact:true}).waitFor();
    const outage=await page.locator('main').innerText();
    if(!outage.includes('consistent')) throw new Error('Receipt outage erased reconciliation');
    await page.getByLabel('Workflo access token',{exact:true}).fill('');
    writeFileSync(path.join(out,'dashboard-receipt-outage.txt'),await page.locator('main').innerText());
    await page.screenshot({path:path.join(out,'dashboard-receipt-outage.png'),fullPage:true});
  } finally {move(true);}
  writeFileSync(path.join(out,'dashboard-results.json'),JSON.stringify({action_id:session.action_id,
    intercepted:false,production_build:true,live_receipt:'verified',receipt_outage_retains_decision:true,
    tls:'local rehearsal CA; browser ignores certificate errors',responses},null,2));
  console.log('Live persisted dashboard and receipt-outage checks passed.');
} finally {if(browser) await browser.close();server.kill();}
