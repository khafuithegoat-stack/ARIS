// Opens a page in a throwaway headless Chrome or Edge, runs the given steps, and reports what really happened.
// Usage: node page.js job.json     (called by ARIS's test_page tool; needs Node 22+, no packages)
const fs = require('fs'), os = require('os'), path = require('path'), {spawn} = require('child_process');
const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')), sleep = ms => new Promise(r => setTimeout(r, ms));
const HELP = `window.$t={q:s=>{const e=document.querySelector(s);if(!e)throw Error('nothing on the page matches '+s);return e},wait:ms=>new Promise(r=>setTimeout(r,ms)),
click:async s=>{$t.q(s).click();await $t.wait(150)},text:s=>$t.q(s).innerText,count:s=>document.querySelectorAll(s).length,
fill:async(s,v)=>{const e=$t.q(s);e.focus();const p=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value');p&&p.set?p.set.call(e,v):e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));await $t.wait(30)}};`;
const LAYOUT = `(()=>{const out=[],W=innerWidth;for(const e of document.body.querySelectorAll('*')){const r=e.getBoundingClientRect(),c=getComputedStyle(e);
if(!r.width||!r.height||c.visibility=='hidden'||c.position=='fixed'&&c.pointerEvents=='none'||e.tagName=='CANVAS')continue;let s=e.parentElement,ok=false;
while(s&&s!==document.body){if(/auto|scroll/.test(getComputedStyle(s).overflowX)&&s.scrollWidth>s.clientWidth+2&&s.getBoundingClientRect().right<=W+2&&getComputedStyle(s).overflowX=='scroll'){ok=true;break}s=s.parentElement}if(ok)continue;
const n=e.tagName.toLowerCase()+(e.id?'#'+e.id:e.className&&e.className.split?'.'+e.className.trim().split(/\\s+/)[0]:'');
const box=e.parentElement.getBoundingClientRect();
if(r.right>W+2||r.left<-2)out.push(n+' runs off the screen');else if(/^(INPUT|SELECT|TEXTAREA)$/.test(e.tagName)&&!/checkbox|radio|color|range/.test(e.type)&&r.width<60)out.push(n+' is squashed to '+Math.round(r.width)+'px');
else if(r.right>box.right+8&&c.position=='static')out.push(n+' spills out of its box')}return [...new Set(out)].slice(0,8)})()`;
const SIDEWAYS = `(()=>{const W=innerWidth,d=document.documentElement,b=document.body,over=Math.max(d.scrollWidth,/hidden|clip/.test(getComputedStyle(b).overflowX)?0:b.scrollWidth)-W;if(over<3||/hidden|clip/.test(getComputedStyle(d).overflowX))return '';
let w=null,m=0;for(const e of b.querySelectorAll('*')){const r=e.getBoundingClientRect();if(r.right>m&&r.width){m=r.right;w=e}}return 'it slides sideways by '+over+' px'+(w?', because of <'+w.tagName.toLowerCase()+(w.className&&w.className.split?' class="'+w.className+'"':'')+'>':'')})()`;
// Things that make a page hard to use on a phone. Reported, not failed: a judge has to decide.
const DETAIL = `(()=>{const out=[],vis=e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return r.width>0&&r.height>0&&c.visibility!='hidden'&&+c.opacity>.05},nm=e=>(e.innerText||e.value||e.getAttribute('aria-label')||e.title||e.id||e.tagName).trim().replace(/\\s+/g,' ').slice(0,24)||e.tagName;
const some=(t,l)=>{if(l.length)out.push(t+': '+[...new Set(l)].slice(0,5).join(', ')+(l.length>5?' and '+(l.length-5)+' more':''))};
if(!document.querySelector('meta[name=viewport]'))out.push('no viewport tag, so a phone shows it tiny');if(!document.documentElement.lang)out.push('no language set');
const rgb=s=>{const m=(s.match(/[\\d.]+/g)||[]).map(Number);return m.length>3?m:[...m,1]},lum=c=>{const f=c.slice(0,3).map(v=>(v/=255)<=.03928?v/12.92:((v+.055)/1.055)**2.4);return .2126*f[0]+.7152*f[1]+.0722*f[2]};
const small=[],faint=[];for(const e of document.body.querySelectorAll('*')){if(!vis(e)||![...e.childNodes].some(n=>n.nodeType==3&&n.data.trim()))continue;const c=getComputedStyle(e);if(parseFloat(c.fontSize)<12)small.push('"'+nm(e)+'" '+parseFloat(c.fontSize)+'px');
let x=e,bg=null;while(x){const k=getComputedStyle(x);if(k.backgroundImage!='none'||k.backdropFilter&&k.backdropFilter!='none'||k.position=='fixed'||k.position=='absolute')break;const q=rgb(k.backgroundColor);if(q[3]>=.99){bg=q;break}if(q[3]>.02)break;x=x.parentElement;if(!x)bg=[255,255,255,1]}
const f=rgb(c.color);if(bg&&f[3]>.95){const a=lum(f)+.05,b=lum(bg)+.05,r=Math.max(a,b)/Math.min(a,b);if(r<(parseFloat(c.fontSize)>=24?3:4.5)*.95)faint.push('"'+nm(e)+'" '+r.toFixed(1)+':1')}}
some('text under 12 px',small);some('text too faint on its background',faint);
some('hard to tap (under 32 px)',[...document.querySelectorAll('button,[role=button],select,input:not([type=checkbox]):not([type=radio]):not([type=hidden]):not([type=range])')].filter(e=>vis(e)&&Math.min(e.getBoundingClientRect().width,e.getBoundingClientRect().height)<32).map(e=>'"'+nm(e)+'"'));
some('fields without a label',[...document.querySelectorAll('input:not([type=hidden]):not([type=submit]):not([type=button]),select,textarea')].filter(e=>vis(e)&&!(e.labels&&e.labels.length)&&!e.getAttribute('aria-label')&&!e.getAttribute('aria-labelledby')&&!e.title&&!e.placeholder).map(e=>e.name||e.id||e.type));
some('buttons without a name',[...document.querySelectorAll('button,[role=button]')].filter(e=>vis(e)&&!e.innerText.trim()&&!e.getAttribute('aria-label')&&!e.title&&!e.querySelector('img[alt],title')).map(e=>e.id||e.className||'button'));
some('pictures without a description',[...document.images].filter(e=>vis(e)&&!e.hasAttribute('alt')).map(e=>(e.getAttribute('src')||'').slice(-30)));return out})()`;
(async () => {
  const prof = fs.mkdtempSync(path.join(os.tmpdir(), 'aris-page-'));
  const br = spawn(job.browser, ['--headless=new', '--remote-debugging-port=0', '--user-data-dir=' + prof, '--no-first-run', '--no-default-browser-check',
    '--allow-file-access-from-files', '--enable-unsafe-swiftshader', ...(job.args || []), 'about:blank'], {stdio: 'ignore'});
  let bad = 0; const done = async code => { try { br.kill(); } catch (_) {} await sleep(400); try { fs.rmSync(prof, {recursive: true, force: true, maxRetries: 5, retryDelay: 200}); } catch (_) {} process.exit(code); };
  setTimeout(() => { console.log('FAIL: the test took over 110 seconds and was stopped'); done(1); }, 110000);
  try {
    let port; for (let i = 0; i < 100 && !port; i++) { await sleep(150); try { port = fs.readFileSync(path.join(prof, 'DevToolsActivePort'), 'utf8').split('\n')[0]; } catch (_) {} }
    if (!port) throw Error('the browser did not start');
    const tab = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(t => t.type === 'page'), ws = new WebSocket(tab.webSocketDebuggerUrl);
    await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
    let n = 0, main = '', opened = false; const wait = {}, errs = []; let loaded = () => {};
    ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id) return wait[d.id]?.(d);
      if (d.method === 'Runtime.exceptionThrown') errs.push((d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text).slice(0, 300));
      if (d.method === 'Log.entryAdded' && d.params.entry.level === 'error' && !/favicon/.test(d.params.entry.url || '') && !/Not allowed to launch|ERR_ABORTED/.test(d.params.entry.text)) errs.push((d.params.entry.text + ' ' + (d.params.entry.url || '')).slice(0, 300));
      if (d.method === 'Page.javascriptDialogOpening') cdp('Page.handleJavaScriptDialog', {accept: true});
      if (d.method === 'Fetch.requestPaused') { const out = opened && d.params.frameId === main && /^https?:/.test(d.params.request.url); cdp(out ? 'Fetch.failRequest' : 'Fetch.continueRequest', Object.assign({requestId: d.params.requestId}, out ? {errorReason: 'Aborted'} : {})); }
      if (d.method === 'Page.frameRequestedNavigation' && opened && /^(https?|mailto|tel|sms|whatsapp):/.test(d.params.url)) cdp('Runtime.evaluate', {expression: 'window.$fx++;window.$kept++'});  // it sends the visitor somewhere: that counts as doing something
      if (d.method === 'Page.loadEventFired') loaded(); };
    const cdp = (method, params = {}) => new Promise(r => { const id = ++n; wait[id] = r; ws.send(JSON.stringify({id, method, params})); });
    const run = async js => { const r = (await cdp('Runtime.evaluate', {expression: js, awaitPromise: true, returnByValue: true})).result; if (r.exceptionDetails) throw Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text).split('\n')[0]); return r.result.value; };
    const size = (w, h, mobile) => cdp('Emulation.setDeviceMetricsOverride', {width: w, height: h, deviceScaleFactor: 1, mobile});
    const go = async f => { const p = new Promise(r => loaded = r); const r = await f(); if (r.result?.errorText) throw Error('the page did not open: ' + r.result.errorText); await Promise.race([p, sleep(15000)]); await sleep(500); await run(HELP); };
    const shot = async f => fs.writeFileSync(f, Buffer.from((await cdp('Page.captureScreenshot', {format: 'png'})).result.data, 'base64'));
    for (const d of ['Page', 'Runtime', 'Log']) await cdp(d + '.enable');
    await cdp('Fetch.enable', {patterns: [{resourceType: 'Document'}]}); main = (await cdp('Page.getFrameTree')).result.frameTree.frame.id;
    await size(1366, 768, false); await go(() => cdp('Page.navigate', {url: job.url})); opened = true;
    console.log('Opened: ' + await run('document.title'));
    for (const s of job.steps) {
      const name = s.name || 'step';
      try { if (s.reload) { await go(() => cdp('Page.reload')); if (!s.js) { console.log('OK    ' + name + ' (reloaded)'); continue; } }
        const v = await run(`(async()=>{const {q,wait,click,text,count,fill}=$t;${/\breturn\b/.test(s.js) ? s.js : 'return (' + s.js.replace(/;\s*$/, '') + ')'}})()`);
        if (v === false || v === null || v === undefined && /\breturn\b/.test(s.js)) { bad++; console.log(`FAIL  ${name}: got ${JSON.stringify(v)}`); } else if (typeof v === 'string' && v.startsWith('WARN ')) console.log(`WARN  ${name}: ${v.slice(5, 500)}`); else console.log(`PASS  ${name}` + (v === true || v === undefined ? '' : ': ' + JSON.stringify(v).slice(0, 400)));
      } catch (e) { bad++; console.log(`FAIL  ${name}: ${e.message}`); }
    }
    await shot(job.wide); const a = await run(LAYOUT); await size(390, 800, true); await sleep(600); await shot(job.phone); const b = await run(LAYOUT);
    for (const [w, l] of [['Wide screen', a], ['Phone width', b]]) { if (l.length) bad++; console.log((l.length ? 'FAIL  ' : 'PASS  ') + w + ' layout' + (l.length ? ': ' + l.join('; ') : '')); }
    for (const w of [768, 375]) {  // a real phone's width: does the page slide sideways?
      await size(w, 800, false); await sleep(350); const o = await run(SIDEWAYS); const tag = !o ? 'PASS' : job.game ? 'WARN' : 'FAIL'; if (tag === 'FAIL') bad++;
      console.log(`${tag}  fits ${w} px${o ? ': ' + o : ''}`); }
    const d = await run(DETAIL); console.log(d.length ? 'WARN  easy to read and tap: ' + d.join('; ') : 'PASS  easy to read and tap');
    if (errs.length) bad++; console.log(errs.length ? 'FAIL  Page errors: ' + [...new Set(errs)].slice(0, 6).join(' | ') : 'PASS  No page errors');
    console.log(`Screenshots: ${job.wide} and ${job.phone}`);
  } catch (e) { bad++; console.log('FAIL  ' + e.message); }
  await done(bad ? 1 : 0);
})();
