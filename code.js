/* ARIS Code: the coding view. Uses $, esc, md and post from ui.html and the liquid-glass tokens. */
(() => {
const css = `
.seg{display:inline-flex;padding:3px;gap:2px;border-radius:999px;background:rgba(0,0,0,.16)}
.seg button{padding:6px 15px;border-radius:999px;font-size:12.5px;font-weight:600;color:var(--lg-l2)}
.seg button.on{background:var(--lg-fill2);color:var(--lg-l1)}
#codeView[hidden],#hiveView[hidden]{display:none}
.sess{display:block;width:100%;text-align:left;padding:9px 11px;border-radius:14px}
.sess+.sess{margin-top:3px}.sess:hover{background:var(--lg-fill)}.sess.on{background:var(--lg-fill2)}
.sess b{display:flex;gap:7px;align-items:center;font:600 13px/1.35 var(--lg-display)}
.sess b span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sess small{display:block;color:var(--lg-l3);font-size:11px;margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#cThread{flex:1;overflow:auto;padding:22px 26px 8px}
#cThread::-webkit-scrollbar{width:8px}#cThread::-webkit-scrollbar-thumb{background:var(--lg-fill);border-radius:8px}
.cx{max-width:800px;margin:0 auto 10px}
.cx .goal{margin-top:16px}
.say{font-size:13.5px;line-height:1.6;padding:4px 2px;overflow-wrap:anywhere}
details.step{border-radius:13px;background:rgba(0,0,0,.13);font-size:12.5px}
details.step.sub{margin-left:22px}
details.step summary{display:flex;align-items:center;gap:9px;padding:8px 12px;cursor:pointer;list-style:none;min-width:0}
details.step summary::-webkit-details-marker{display:none}
details.step summary:hover{background:var(--lg-fill);border-radius:13px}
.step .nm{font-weight:600;flex:none}.step .lb{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--lg-l2);font-family:ui-monospace,"Cascadia Code",Consolas,monospace;font-size:11.5px}
.step .lb.plain{font-family:inherit;font-size:12.5px}
.step .st{flex:none;width:8px;height:8px;border-radius:50%;background:var(--lg-ok)}
.step .st.error{background:var(--lg-danger)}.step .st.denied{background:var(--lg-l3)}.step .st.running{background:var(--lg-accent-text);animation:blink 1.1s infinite}
.out{margin:0 8px 8px;padding:10px 12px;border-radius:10px;background:rgba(0,0,0,.3);font:11.5px/1.5 ui-monospace,"Cascadia Code",Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;max-height:340px;overflow:auto;text-shadow:none;color:rgba(255,255,255,.88)}
.out.soft{font-family:inherit;font-size:12.5px;white-space:normal}
.out .a{display:block;background:rgba(90,220,140,.17)}.out .d{display:block;background:rgba(255,110,110,.17)}.out .h{display:block;color:rgba(255,255,255,.5)}
.askbox{padding:14px 16px;border-radius:18px;background:rgba(0,0,0,.24)}
.askbox .ttl{font-weight:600;font-size:14px}.askbox .why{color:var(--lg-l2);font-size:12.5px;margin-top:2px}
.askbox .out{margin:10px 0 0}.askbox .row{flex-wrap:wrap}
.askbox .danger{color:var(--lg-danger)}
.askbox .md{margin-top:8px;max-height:460px;overflow:auto;font-size:13.5px;line-height:1.55}
.now{display:flex;align-items:center;gap:9px;font-size:12.5px;color:var(--lg-l2);padding:6px 2px}.now span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.now em{font-style:normal;color:var(--lg-l3);font-variant-numeric:tabular-nums}
.thought{font-size:12px;line-height:1.5;color:var(--lg-l3);padding:2px 2px 2px 16px;white-space:pre-wrap;max-height:110px;overflow:hidden;display:flex;flex-direction:column;justify-content:flex-end}
.jobcard{border-radius:16px;background:rgba(0,0,0,.17);padding:11px 14px}
.jh{display:flex;gap:9px;align-items:baseline;font-size:13px;line-height:1.45}.jh b{flex:none;font-weight:600}.jg{color:var(--lg-l2);min-width:0;overflow-wrap:anywhere}
.jobcard .st{flex:none;width:8px;height:8px;border-radius:50%;background:var(--lg-ok)}.jobcard .st.error{background:var(--lg-danger)}.jobcard .st.waiting{background:var(--lg-l3)}.jobcard .st.running{background:var(--lg-accent-text);animation:blink 1.1s infinite}
.jn{font-size:12px;color:var(--lg-l3);margin:5px 0 0 17px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.jn[hidden],.jobcard details[hidden]{display:none}
.jc{margin:8px 0 2px 17px;font-size:12px;line-height:1.5;color:var(--lg-l3)}.jc div{padding-left:18px;position:relative;overflow-wrap:anywhere}.jc div::before{content:"○";position:absolute;left:0}
.jc .y{color:var(--lg-l2)}.jc .y::before{content:"✓";color:var(--lg-ok)}.jc .n::before{content:"✕";color:var(--lg-danger)}.jc em{color:var(--lg-danger);font-style:normal}
.jobcard details{margin:6px 0 0 17px;font-size:12px}.jobcard details>summary{cursor:pointer;color:var(--lg-l3)}.kids{margin-top:6px}.kids .cx{margin-bottom:5px}.kids details.step{margin:0}
.note{font-size:12px;color:var(--lg-l3);padding:2px}.note.bad{color:var(--lg-danger);font-size:13px}
.endline{display:flex;flex-wrap:wrap;align-items:center;gap:8px;font-size:11.5px;color:var(--lg-l3);padding:2px}
.cbar{display:flex;align-items:center;gap:8px;margin:0 18px 12px;font-size:12px;color:var(--lg-l3)}
.cbar select{background:var(--lg-fill);border:0;outline:0;border-radius:999px;padding:6px 10px;font-size:12px;color:var(--lg-l1)}
.cbar select option{color:#111;background:#fff}
.cbar .path{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.td{display:flex;gap:9px;padding:5px 4px;font-size:12.5px;line-height:1.45}
.td i{flex:none;width:14px;height:14px;margin-top:2px;border-radius:50%;box-shadow:inset 0 0 0 1.5px var(--lg-l3)}
.td.doing i{box-shadow:inset 0 0 0 4px var(--lg-accent-text)}.td.done i{background:var(--lg-ok);box-shadow:none}.td.done{color:var(--lg-l3)}
.chg{display:flex;gap:8px;font-size:12px;padding:3px 4px;overflow-wrap:anywhere}.chg em{margin-left:auto;font-style:normal;color:var(--lg-l3);flex:none}
.slash{margin:0 14px;padding:6px;border-radius:16px;background:rgba(0,0,0,.28);display:flex;flex-wrap:wrap;gap:5px}
.slash[hidden]{display:none}
#codeView .memory h2:not(:first-child){margin-top:18px}
`;
document.head.appendChild(Object.assign(document.createElement('style'), {textContent: css}));

const hive = document.querySelector('main.layout'); hive.id = 'hiveView';
const seg = document.createElement('div'); seg.className = 'seg';
seg.innerHTML = '<button type="button" data-v="hive" class="on">Hive</button><button type="button" data-v="code">Code</button>';
document.querySelector('.brand').after(seg);

const view = document.createElement('main'); view.className = 'layout'; view.id = 'codeView'; view.hidden = true;
view.innerHTML = `
<aside class="panel agents" data-glass><h2 class="lg-label">Sessions</h2>
  <button type="button" class="mini go" id="cNew" style="margin-bottom:10px;padding:9px 13px">New session</button>
  <div class="scroll" id="cList"></div></aside>
<section class="panel chat" data-glass>
  <div id="cThread"></div>
  <div class="slash" id="cSlash" hidden></div>
  <form class="composer" id="cForm"><textarea id="cInput" rows="1" placeholder="What should ARIS build or fix?"></textarea>
    <button type="button" class="mini" id="cStop" hidden style="padding:10px 16px">Stop</button>
    <button class="send lg-accent" data-glass="accent" id="cSend" type="submit">Send</button></form>
  <div class="cbar"><select id="cMode" aria-label="Permissions">
      <option value="plan">Plan only</option><option value="ask">Ask before everything</option>
      <option value="edits">Edit freely, ask for commands</option><option value="full">Full access</option></select>
    <select id="cTeam" aria-label="Who does the work"><option value="1">Team: lead directs workers</option><option value="">Solo: one model</option></select>
    <span class="path" id="cPath"></span><span id="cUsed"></span></div>
</section>
<aside class="panel memory" data-glass><div class="scroll">
  <h2 class="lg-label">Tasks</h2><div id="cTodo"></div>
  <h2 class="lg-label">Files changed</h2><div id="cFiles"></div>
  <div id="cBgWrap" hidden><h2 class="lg-label" style="margin-top:18px">Running in the background</h2><div id="cBg"></div></div>
</div></aside>`;
hive.after(view);

const S = {id: null, seen: {}, ev: {}, els: {}, busy: false, mode: 'edits', timer: 0, commands: [], open: false, gen: 0};
const store = (k, v) => { try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (_) { return null; } };
const call = async (what, body) => { const r = await fetch('/code/' + what, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const d = await r.json(); if (!r.ok) throw new Error(d.error || 'That did not work.'); return d; };
const base = p => (p || '').split(/[\\/]/).filter(Boolean).pop() || p;
const NAMES = {read_file: 'Read', glob: 'Find files', grep: 'Search', edit_file: 'Edit', write_file: 'Write', run: 'Run', test_page: 'Test page', background: 'Background', web_search: 'Web search', web_fetch: 'Read page',
  look_at_image: 'Look at', agent: 'Helper', skill: 'Skill', review: 'Review'};

seg.onclick = e => { const b = e.target.closest('button'); if (b) show(b.dataset.v); };
function show(v){
  seg.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.v === v));
  hive.hidden = v !== 'hive'; view.hidden = v !== 'code'; S.open = v === 'code'; store('aris.view', v);
  if (S.open) { list(); poll(); }
}

async function list(){
  let d; try { d = await (await fetch('/code/list')).json(); } catch (_) { return; }
  $('#cList').innerHTML = d.map(s => `<button type="button" class="sess${s.id === S.id ? ' on' : ''}" data-id="${esc(s.id)}"><b>${s.asking ? '<i class="dot bad"></i>' : s.busy ? '<i class="dot busy"></i>' : ''}<span>${esc(s.title)}</span></b><small>${s.asking ? 'Waiting for you · ' : ''}${esc(base(s.folder))}</small></button>`).join('')
    || '<div class="hint">Each session works in one project folder. Start one to begin.</div>';
  if (!S.id) { const last = store('aris.code'); if (d.some(s => s.id === last)) open(last); else if (!$('#cOpen')) welcome(); }
}
$('#cList').onclick = e => { const b = e.target.closest('.sess'); if (b) open(b.dataset.id); };
$('#cList').oncontextmenu = async e => { const b = e.target.closest('.sess'); if (!b) return; e.preventDefault();
  if (!confirm('Delete this session and its restore points? Your project files stay.')) return;
  await call('delete', {id: b.dataset.id}).catch(() => {}); if (S.id === b.dataset.id) { S.id = null; store('aris.code', ''); } list(); };

function welcome(err){
  S.id = null; S.gen++; $('#cPath').textContent = $('#cUsed').textContent = ''; $('#cTodo').innerHTML = $('#cFiles').innerHTML = ''; $('#cBgWrap').hidden = true; setBusyC(false);
  $('#cThread').innerHTML = `<div class="empty"><h1 class="lg-heading">Open a project</h1><p>Choose a project folder, or type a new name at the end of the path and ARIS creates it.</p>
    <form id="cOpen" style="display:flex;gap:8px;width:min(460px,80vw);margin:8px auto 0"><input class="lg-input" id="cFolder" placeholder="C:\\Users\\PC\\Projects\\MyApp" style="border-radius:999px;padding:10px 16px"><button type="button" class="mini" id="cBrowse" style="flex:none">Browse</button><button class="mini go" style="flex:none">Open</button></form>
    <div class="errline" id="cErr">${esc(err || '')}</div></div>`;
  $('#cBrowse').onclick = async e => { e.target.disabled = true; try { const r = await call('pick', {}); if (r.folder) $('#cFolder').value = r.folder; } catch (x) { $('#cErr').textContent = 'The folder window did not open. Paste the path instead.'; } e.target.disabled = false; };
  $('#cOpen').onsubmit = async e => { e.preventDefault(); try { const r = await call('new', {folder: $('#cFolder').value}); await call('mode', {id: r.id, mode: store('aris.codemode') || 'edits'}); open(r.id); } catch (x) { $('#cErr').textContent = x.message; } };
}
$('#cNew').onclick = () => { welcome(); list2(); };
const list2 = () => document.querySelectorAll('.sess.on').forEach(x => x.classList.remove('on'));

function open(id){
  Object.assign(S, {id, seen: {}, ev: {}, els: {}}); S.gen++; store('aris.code', id);
  $('#cThread').innerHTML = '<div id="cLive" class="cx say"></div>'; document.querySelectorAll('.sess').forEach(b => b.classList.toggle('on', b.dataset.id === id));
  poll(); $('#cInput').focus();
}

async function poll(){
  clearTimeout(S.timer); if (!S.open) return;
  const gen = S.gen;
  if (S.id) try {
    const d = await call('state', {id: S.id, seen: S.seen});
    if (gen !== S.gen) return;
    const t = $('#cThread'), stick = t.scrollHeight - t.scrollTop - t.clientHeight < 160;
    d.events.forEach(draw);
    const live = $('#cLive'); live.innerHTML = (d.partial ? md(d.partial) : '') + (d.busy && !document.querySelector('.askbox[data-open]') ? `<div class="now"><i class="dot busy"></i><span>${esc(d.activity || 'Working')}</span><em>${Math.floor(d.secs / 60)}:${String(d.secs % 60).padStart(2, '0')}</em></div>${d.thought ? `<div class="thought">${esc(d.thought)}</div>` : ''}` : '');
    if (d.commands) S.commands = d.commands;
    setBusyC(d.busy); S.mode = d.mode; if (document.activeElement !== $('#cMode')) $('#cMode').value = d.mode;
    if (document.activeElement !== $('#cTeam')) $('#cTeam').value = d.team ? '1' : '';
    $('#cPath').textContent = d.folder; $('#cPath').title = d.folder; $('#cUsed').textContent = d.used > 20 ? `Memory ${d.used}% full` : '';
    $('#cTodo').innerHTML = d.todos.map(x => `<div class="td ${esc(x.status)}"><i></i><span>${esc(x.text)}</span></div>`).join('') || '<div class="hint">Bigger jobs get a task list here.</div>';
    const ends = Object.values(S.ev).filter(e => e.kind === 'end' && !e.undone), f = {}; ends.forEach(e => e.changes.forEach(([p, k]) => f[p] = k));
    $('#cFiles').innerHTML = Object.entries(f).map(([p, k]) => `<div class="chg"><span>${esc(p)}</span><em>${k}</em></div>`).join('') || '<div class="hint">Nothing yet.</div>';
    $('#cBgWrap').hidden = !d.background.length; $('#cBg').innerHTML = d.background.map(([i, c]) => `<div class="chg"><span>${esc(c)}</span><button type="button" class="mini" style="margin-left:auto" data-kill="${esc(i)}">Stop</button></div>`).join('');
    if (stick && (d.events.length || d.busy)) t.scrollTop = t.scrollHeight;
  } catch (x) { if (gen === S.gen && /gone/.test(x.message)) { store('aris.code', ''); welcome(); } }
  if (gen === S.gen) S.timer = setTimeout(poll, S.busy ? 500 : 2500);
}
setInterval(() => { if (S.open) list(); }, 5000);
$('#cBg').onclick = e => { const k = e.target.dataset.kill; if (k) call('kill', {id: S.id, proc: k}).catch(() => {}).then(poll); };

const diffHtml = d => d.split('\n').map(l => `<span class="${l[0] === '+' ? 'a' : l[0] === '-' ? 'd' : l.startsWith('@@') ? 'h' : 'n'}">${esc(l) || ' '}${/^[+\-@]/.test(l) ? '' : '\n'}</span>`).join('');
function draw(e){
  S.seen[e.id] = e.v; S.ev[e.id] = e;
  let el = S.els[e.id];
  if (!el) { el = S.els[e.id] = document.createElement('div'); el.className = 'cx'; const job = e.sub != null && S.els[e.sub]?.querySelector('.kids');
    if (job) { job.appendChild(el); S.els[e.sub].querySelector('.js').hidden = false; S.els[e.sub].querySelector('.js summary').textContent = `Steps (${job.children.length})`; } else $('#cLive').before(el); }
  if (e.kind === 'user') el.innerHTML = `<div class="goal">${esc(e.text)}</div>`;
  else if (e.kind === 'text') { el.className = 'cx say md'; el.innerHTML = md(e.text); }
  else if (e.kind === 'notice') el.innerHTML = `<div class="note${e.bad ? ' bad' : ''}">${esc(e.text)}</div>`;
  else if (e.kind === 'tool') {
    if (e.tool === 'job') return drawJob(e, el);
    const was = el.querySelector('details')?.open, plain = ['agent', 'review'].includes(e.tool) || (e.tool === 'run' && e.why);
    el.innerHTML = `<details class="step${e.sub != null ? ' sub' : ''}"${was ? ' open' : ''}><summary><i class="st ${esc(e.state)}"></i><span class="nm">${esc(NAMES[e.tool] || e.tool.replace(/^mcp__/, '').replace('__', ': '))}</span><span class="lb${plain ? ' plain' : ''}">${esc(e.tool === 'run' && e.why ? e.why : e.label)}</span></summary>
      ${e.tool === 'run' ? `<div class="out">&gt; ${esc(e.label)}</div>` : ''}${e.diff ? `<div class="out">${diffHtml(e.diff)}</div>` : e.result ? (plain && e.tool !== 'run' ? `<div class="out soft md">${md(e.result)}</div>` : `<div class="out">${esc(e.result)}</div>`) : ''}</details>`;
  }
  else if (e.kind === 'ask') drawAsk(e, el);
  else if (e.kind === 'end') {
    const n = e.changes.length;
    el.innerHTML = `<div class="endline"><span>${e.secs < 100 ? e.secs + 's' : Math.round(e.secs / 60) + ' min'}${e.waited > 20 ? ` · plus ${e.waited < 100 ? e.waited + 's' : Math.round(e.waited / 60) + ' min'} waiting for you` : ''}${e.model ? ' · ' + esc(e.model.split('/').pop()) : ''}${n ? ` · ${n} file${n > 1 ? 's' : ''} changed` : ''}${e.undone ? ' · undone' : ''}</span>${n && !e.undone ? '<button type="button" class="mini">Undo</button>' : ''}</div>`;
    const b = el.querySelector('button'); if (b) b.onclick = async () => {
      if (!confirm('Put the files back to how they were before this message? Later changes in this session are undone too.')) return;
      try { await call('undo', {id: S.id, event: e.turn}); } catch (x) { alert(x.message); } poll(); };
  }
}
function drawJob(e, el){
  if (!el.firstChild) el.innerHTML = '<div class="jobcard"><div class="jh"><i class="st"></i><b></b><span class="jg"></span></div><div class="jn"></div><div class="jc"></div><details class="js"><summary>Steps</summary><div class="kids"></div></details><details class="jr"><summary>Report</summary><div class="md say"></div></details></div>';
  const q = s => el.querySelector(s); q('.st').className = 'st ' + e.state; q('b').textContent = e.worker[0].toUpperCase() + e.worker.slice(1); q('.jg').textContent = e.label;
  q('.jn').textContent = e.state === 'waiting' ? 'Waiting for an earlier job' : e.now || ''; q('.jn').hidden = !q('.jn').textContent;
  q('.jc').innerHTML = (e.checks || []).map(c => `<div class="${c.ok === true ? 'y' : c.ok === false ? 'n' : ''}" title="${esc(c.why || '')}">${esc(c.text)}${c.ok === false && c.why ? ` <em>${esc(c.why)}</em>` : ''}</div>`).join('');
  q('.jr').hidden = !e.result; q('.jr .md').innerHTML = md(e.result || ''); q('.js').hidden = !q('.kids').children.length;
}
function drawAsk(e, el){
  const reply = async v => { el.querySelectorAll('button').forEach(b => b.disabled = true); await call('answer', {id: S.id, ask: e.ask, value: v}).catch(() => {}); poll(); };
  if (e.state !== 'open') {
    const a = String(e.answer || ''), said = e.type === 'question' ? a : a.startsWith('no:') ? 'No' + (a.slice(3) ? ': ' + a.slice(3) : '') : a === 'stopped' ? 'Stopped' : e.type === 'plan' ? 'Approved' : a === 'always' ? 'Allowed for this session' : 'Allowed once';
    el.innerHTML = e.type === 'plan' ? `<div class="askbox"><div class="ttl">Plan · ${esc(said)}</div><div class="md">${md(e.detail)}</div></div>` : `<div class="note">${esc(e.title)} · ${esc(said)}</div>`; return;
  }
  const P = e.type === 'permission', what = e.rule.startsWith ? e.rule : '';
  el.innerHTML = `<div class="askbox" data-open><div class="ttl${e.danger ? ' danger' : ''}">${esc(e.title)}</div>${e.why ? `<div class="why">${esc(e.why)}</div>` : ''}
    ${P && e.detail ? `<div class="out">${esc(e.detail)}</div>` : ''}${e.diff ? `<div class="out">${diffHtml(e.diff)}</div>` : ''}${e.type === 'plan' ? `<div class="md">${md(e.detail)}</div>` : ''}
    <div class="row"></div><input class="field lg-input" placeholder="${e.type === 'question' ? 'Or type your own answer' : e.type === 'plan' ? 'What should change?' : 'No, do this instead… (optional)'}"></div>`;
  const row = el.querySelector('.row'), inp = el.querySelector('input');
  const btn = (t, v, go) => { const b = document.createElement('button'); b.type = 'button'; b.className = 'mini' + (go ? ' go' : ''); b.textContent = t; b.onclick = () => reply(typeof v === 'function' ? v() : v); row.appendChild(b); };
  if (P) { btn('Allow', 'yes', true);
    if (what) btn(what.startsWith('run:') ? `Always allow "${what.slice(4)}"` : what === 'edit:project' ? 'Allow all edits' : 'Always allow this session', 'always');
    btn('No', () => 'no:' + inp.value); }
  else if (e.type === 'plan') { btn('Build it, ask for commands', 'edits', true); btn('Build it with full access', 'full'); btn('Change the plan', () => 'no:' + inp.value); }
  else { e.options.forEach(o => btn(o, o)); btn('Send', () => inp.value || '(no answer)', !e.options.length); }
  inp.onkeydown = k => { if (k.key === 'Enter' && inp.value.trim()) { k.preventDefault(); reply(e.type === 'question' ? inp.value : 'no:' + inp.value); } };
}

function setBusyC(b){ S.busy = b; $('#cStop').hidden = !b; $('#cInput').placeholder = b ? 'Add something while it works…' : 'What should ARIS build or fix?'; }
$('#cStop').onclick = () => call('stop', {id: S.id}).catch(() => {}).then(poll);
$('#cMode').onchange = async e => { const v = e.target.value;
  if (v === 'full' && !confirm('Full access: ARIS changes files and runs commands without asking, anywhere on this PC. It still asks before a few things that can\'t be undone, such as deleting outside the project. Undo only covers files inside the project.\n\nTurn it on?')) { e.target.value = S.mode; return; }
  S.mode = v; store('aris.codemode', v); if (S.id) await call('mode', {id: S.id, mode: v}).catch(() => {}); e.target.blur(); };
$('#cTeam').onchange = async e => { if (S.id) await call('team', {id: S.id, on: !!e.target.value}).catch(() => {}); e.target.blur(); };
const ci = $('#cInput');
const slash = () => { const m = ci.value.match(/^\/([\w-]*)$/), hits = m ? S.commands.filter(c => c.startsWith(m[1])).slice(0, 14) : [];
  $('#cSlash').hidden = !hits.length; $('#cSlash').innerHTML = hits.map(c => `<button type="button" class="mini">/${esc(c)}</button>`).join(''); };
$('#cSlash').onclick = e => { const b = e.target.closest('button'); if (b) { ci.value = b.textContent + ' '; slash(); ci.focus(); } };
ci.oninput = () => { ci.style.height = 'auto'; ci.style.height = Math.min(ci.scrollHeight, 180) + 'px'; slash(); };
ci.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('#cForm').requestSubmit(); } if (e.key === 'Escape' && S.busy) $('#cStop').click(); };
$('#cForm').onsubmit = async e => { e.preventDefault(); const t = ci.value.trim(); if (!t || !S.id) return;
  try { await call('send', {id: S.id, text: t}); ci.value = ''; ci.oninput(); $('#cThread').scrollTop = 1e9; setBusyC(true); poll(); } catch (x) { alert(x.message); } };
$('#cMode').value = store('aris.codemode') || 'edits';
if (store('aris.view') === 'code') show('code');
})();
