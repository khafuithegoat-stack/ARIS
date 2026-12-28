/* ARIS Tasks: every job with its state, steps and summary; channels; permissions and the action log;
   and the approval card, shown over every view. Uses $, esc from ui.html and the liquid-glass tokens.
   Glass only on the three panes and the primary button; the approval card is frosted (it floats over content). */
(() => {
const css = `
#tasksView[hidden]{display:none}
#tkMain{flex:1;overflow:auto;padding:18px 22px 10px}
#tkMain::-webkit-scrollbar,#tkSide .scroll::-webkit-scrollbar,#tkPerm .scroll::-webkit-scrollbar{width:8px}
#tkMain::-webkit-scrollbar-thumb{background:var(--lg-fill);border-radius:8px}
.tk-filter{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap}
.tk-filter .mini.on,.tk-ch.on{background:var(--lg-fill2);color:var(--lg-l1)}
.tk-task{padding:12px 14px;border-radius:16px;background:rgba(0,0,0,.16);font-size:13px;line-height:1.5}
.tk-task+.tk-task{margin-top:8px}
.tk-task .hd{display:flex;align-items:center;gap:8px}
.tk-task .hd b{font-weight:600;overflow-wrap:anywhere}
.tk-task .hd .st{margin-left:auto;flex:none;padding:2px 9px;border-radius:999px;font-size:11px;background:var(--lg-fill);color:var(--lg-l2)}
.tk-task .st.working{color:#9fd3ff}.tk-task .st.ready{color:#ffd36b}.tk-task .st.done{color:var(--lg-ok)}.tk-task .st.stopped{color:var(--lg-l3)}
.tk-task .meta{font-size:11.5px;color:var(--lg-l3);margin-top:2px}
.tk-task .now{font-size:12.5px;color:var(--lg-l2);margin-top:6px}
.tk-task .sum{margin-top:7px;white-space:pre-wrap;overflow-wrap:anywhere;font-size:12.5px}
.tk-task .row{margin-top:8px}
.tk-steps{margin-top:8px;padding-left:16px;font-size:12px;color:var(--lg-l2)}
.tk-steps li+li{margin-top:3px}
.tk-steps img{display:block;max-width:100%;border-radius:10px;margin-top:5px}
.tk-ch{display:flex;justify-content:space-between;width:100%;padding:8px 11px;border-radius:12px;font-size:12.5px;color:var(--lg-l2);text-align:left}
.tk-ch:hover{background:var(--lg-fill)}
.tk-ch small{color:#ffd36b}
.tk-goal{width:100%;box-sizing:border-box;min-height:90px;resize:vertical;border-radius:16px;padding:10px 12px;font-size:12.5px;color-scheme:dark}
.tk-in{width:100%;box-sizing:border-box;border-radius:999px;padding:8px 12px;font-size:12.5px;margin-top:8px}
.tk-rule{display:flex;align-items:center;gap:8px;font-size:12px;padding:4px 2px;color:var(--lg-l2)}
.tk-rule span{flex:1;overflow-wrap:anywhere}
.tk-rule select{border:0;border-radius:999px;padding:4px 8px;background:var(--lg-fill);color:var(--lg-l1);font:inherit;color-scheme:dark}
.tk-log{font-size:11.5px;padding:5px 2px;color:var(--lg-l2);border-top:1px solid rgba(255,255,255,.06)}
.tk-log b{font-weight:600}.tk-log .no{color:var(--lg-danger)}.tk-log small{display:block;color:var(--lg-l3)}
#tkPerm h2:not(:first-child){margin-top:18px}
#tkAsk{position:fixed;right:18px;bottom:18px;z-index:50;width:340px;max-width:calc(100vw - 36px);display:flex;flex-direction:column;gap:8px}
#tkAsk .card{padding:13px 15px;border-radius:20px;font-size:12.5px;line-height:1.45}
#tkAsk .card b{display:block;font-size:13.5px;margin-bottom:2px}
#tkAsk .card .dt{margin-top:6px;white-space:pre-wrap;overflow-wrap:anywhere;max-height:120px;overflow:auto;color:var(--lg-l2)}
#tkAsk .card .risky{color:#ffd36b;font-size:11.5px;margin-top:4px}
#tkAsk .card .row{display:flex;gap:6px;margin-top:10px}
`;
document.head.appendChild(Object.assign(document.createElement('style'), {textContent: css}));

const seg = document.querySelector('.seg'), hive = document.getElementById('hiveView');
if (!seg || !hive) return;
const btn = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Tasks'});
btn.dataset.v = 'tasks'; seg.appendChild(btn);
const badge = Object.assign(document.createElement('span'), {className: 'count'}); badge.style.marginLeft = '6px'; btn.appendChild(badge);

const view = document.createElement('main'); view.className = 'layout'; view.id = 'tasksView'; view.hidden = true;
view.innerHTML = `
<aside class="panel agents" data-glass id="tkSide"><h2 class="lg-label">New task</h2><div class="scroll">
  <form id="tkForm">
    <textarea class="tk-goal lg-input" id="tkGoal" placeholder="What should ARIS do? It runs in the background and reports back here."></textarea>
    <input class="tk-in lg-input" id="tkChan" placeholder="Channel (optional), e.g. School" list="tkChans">
    <datalist id="tkChans"></datalist>
    <label class="fl"><span class="switch" id="tkPc" role="switch" aria-checked="false"><span class="track"></span></span>Use the computer (open apps and sites, press buttons, fill boxes, write)</label>
    <div class="errline" id="tkErr"></div>
    <div class="row"><button class="send lg-accent" type="submit">Start task</button></div>
  </form>
  <div class="divider"></div>
  <h2 class="lg-label">Channels</h2><div id="tkChanList"></div>
  <div class="divider"></div>
  <h2 class="lg-label">Connections</h2><div id="tkMail"></div>
</div></aside>
<section class="panel chat" data-glass><div id="tkMain">
  <div class="tk-filter" id="tkFilter">
    <button type="button" class="mini on" data-f="">All</button><button type="button" class="mini" data-f="working">Working</button>
    <button type="button" class="mini" data-f="ready">Ready for you</button><button type="button" class="mini" data-f="stopped">Stopped</button>
    <button type="button" class="mini" data-f="done">Done</button></div>
  <div id="tkList"></div></div></section>
<aside class="panel memory" data-glass id="tkPerm"><div class="scroll">
  <h2 class="lg-label">Permissions</h2>
  <div class="hint">What ARIS may do without asking. Paying, sending, deleting, signing in and submitting always ask first.</div>
  <div id="tkRules"></div>
  <form id="tkRuleForm" class="row" style="margin-top:8px"><input class="tk-in lg-input" style="margin:0" id="tkRuleKey" placeholder="app:action, e.g. chrome:type">
    <select id="tkRuleVal" class="mini"><option>always</option><option>ask</option><option>never</option></select><button class="mini" type="submit">Add</button></form>
  <div class="errline" id="tkRuleErr"></div>
  <h2 class="lg-label">Action log</h2><div id="tkLog"><div class="hint">Every action ARIS takes on this PC shows up here.</div></div>
</div></aside>`;
hive.parentNode.appendChild(view);
const ask = document.createElement('div'); ask.id = 'tkAsk'; document.body.appendChild(ask);

const S = {open: false, filter: '', channel: '', timer: 0, perm: null, expanded: new Set(), seenAsk: ''};
const STATE = {working: 'Working', ready: 'Ready for you', stopped: 'Stopped', done: 'Done'};
const post = async (path, body) => { const r = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
  const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || 'That did not work.'); return d; };
const ago = ts => { const s = Date.now() / 1000 - ts; return s < 60 ? 'just now' : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : new Date(ts * 1000).toLocaleDateString(); };

seg.addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return;
  const on = b.dataset.v === 'tasks'; view.hidden = !on; S.open = on;
  if (on) { seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); try { localStorage.setItem('aris.view', 'tasks'); } catch (_) {}
    hive.hidden = true; for (const id of ['codeView', 'contentView']) { const v = document.getElementById(id); if (v) v.hidden = true; } refresh(); }
  if (window.LiquidGlass) LiquidGlass.redraw(); });

async function refresh(){
  clearTimeout(S.timer);
  let d = null;
  try {
    const [t, p] = await Promise.all([S.open ? fetch('/tasks' + (S.channel ? '?channel=' + encodeURIComponent(S.channel) : '')).then(r => r.json()) : null,
                                      fetch('/permissions').then(r => r.json())]);
    d = t; S.perm = p; drawAsk(p.pending);
    if (d) drawTasks(d);
    if (S.open) drawPerm(p);
  } catch (_) {}
  const busy = (d && d.tasks.some(t => t.state === 'working')) || (S.perm && S.perm.pending.length);
  S.timer = setTimeout(refresh, S.open && busy ? 1500 : 5000);
}

function drawTasks(d){
  const ready = d.tasks.filter(t => t.state === 'ready').length; badge.textContent = ready || '';
  $('#tkChans').innerHTML = d.channels.map(c => `<option value="${esc(c.name)}">`).join('');
  $('#tkChanList').innerHTML = `<button type="button" class="tk-ch${S.channel ? '' : ' on'}" data-c="">All tasks</button>` +
    d.channels.map(c => `<button type="button" class="tk-ch${S.channel === c.name ? ' on' : ''}" data-c="${esc(c.name)}">${esc(c.name)}<span>${c.ready ? `<small>${c.ready} for you</small> ` : ''}${c.tasks}</span></button>`).join('') +
    (d.channels.length ? '' : '<div class="hint">Give a task a channel (School, Money, Content…) to keep each subject together. Every channel shares one memory.</div>');
  const list = d.tasks.filter(t => !S.filter || t.state === S.filter);
  $('#tkList').innerHTML = list.length ? list.map(t => `<div class="tk-task" data-id="${t.id}">
      <div class="hd"><b>${esc(t.title)}</b><span class="st ${t.state}">${STATE[t.state] || t.state}</span></div>
      <div class="meta">${esc(t.kind === 'routine' ? 'Background routine' : t.kind === 'operator' ? 'Computer control' : 'Hive')}${t.channel ? ' · ' + esc(t.channel) : ''} · ${ago(t.updated)} · ${t.steps.length} step${t.steps.length === 1 ? '' : 's'}</div>
      ${t.now ? `<div class="now">${esc(t.now)}</div>` : ''}
      ${t.summary ? `<div class="sum">${esc(t.summary.length > 700 && !S.expanded.has(t.id) ? t.summary.slice(0, 700) + '…' : t.summary)}</div>` : ''}
      ${S.expanded.has(t.id) ? `<ol class="tk-steps">${t.steps.map(s => `<li>${esc(s.text)}${s.image ? `<img alt="" loading="lazy" src="/tasks/shot?f=${encodeURIComponent(s.image)}">` : ''}</li>`).join('')}</ol>` : ''}
      <div class="row">${t.steps.length || (t.summary || '').length > 700 ? `<button type="button" class="mini" data-a="toggle">${S.expanded.has(t.id) ? 'Hide steps' : 'Show steps'}</button>` : ''}
        ${t.stoppable ? '<button type="button" class="mini" data-a="stop">Stop</button>' : ''}</div></div>`).join('')
    : `<div class="hint">${d.tasks.length ? 'No tasks in this state.' : 'Goals you give the Hive, background routines and computer-control jobs show up here with their steps.'}</div>`;
  if (window.LiquidGlass) LiquidGlass.redraw();
}

function drawPerm(p){
  const opts = (cur, risky, dflt) => ['default', 'always', 'ask', 'never'].filter(o => !(risky && o === 'always'))
    .map(o => `<option value="${o}"${o === cur ? ' selected' : ''}>${o === 'default' ? `default (${dflt})` : o}</option>`).join('');
  const rows = Object.entries(p.actions).map(([a, label]) => {
    const key = '*:' + a, risky = p.risky.includes(a), dflt = risky ? 'ask' : (p.defaults[key] || 'ask');
    return `<div class="tk-rule"><span>${esc(label)}</span><select data-k="${key}">${opts(p.rules[key] || 'default', risky, dflt)}</select></div>`; });
  const custom = Object.entries(p.rules).filter(([k]) => !k.startsWith('*:')).map(([k, v]) =>
    `<div class="tk-rule"><span>${esc(k)}</span><select data-k="${esc(k)}">${opts(v, p.risky.includes(k.split(':')[1]), 'ask')}</select></div>`);
  if (!document.activeElement || !document.activeElement.closest('#tkRules')) $('#tkRules').innerHTML = rows.concat(custom).join('');
  const WORD = {allowed: 'Allowed', done: 'Did', blocked: 'Blocked'};
  $('#tkLog').innerHTML = p.log.length ? p.log.map(r => `<div class="tk-log"><b class="${r.decision === 'blocked' ? 'no' : ''}">${WORD[r.decision] || r.decision}</b> ${esc((p.labels || p.actions)[r.action] || r.action)} · ${esc(r.app)}${r.result && r.result !== 'ok' ? ' · ' + esc(r.result.slice(0, 80)) : ''}
      <small>${esc(r.detail.slice(0, 140))}${r.detail.length > 140 ? '…' : ''} · ${esc(r.by)} · ${ago(r.ts)}</small></div>`).join('')
    : '<div class="hint">Every action ARIS takes on this PC shows up here.</div>';
}

window.arisDrawMail = () => drawMail();
async function drawMail(){
  let m; try { m = await (await fetch('/mail')).json(); } catch (_) { return; }
  const link = (href, text) => `<a href="${esc(href)}" target="_blank" rel="noopener">${text}</a>`;
  const on = (what, name, value, can, extra) => `<div class="hint"><b>${name}</b> · ${esc(value)}<br>${can}</div>${extra || ''}
      <button type="button" class="mini" data-off="${what}">Disconnect</button>`;
  const form = (what, name, how, fields, button) => `<details><summary class="hint" style="cursor:pointer"><b>${name}</b> · not connected, click to set up</summary><div class="hint">${how}</div>
      <form class="tkConn" data-what="${what}" autocomplete="off">${fields}<div class="errline"></div><div class="row"><button class="mini" type="submit">${button}</button></div></form></details>`;
  const box = (name, ph, type) => `<input class="tk-in lg-input" name="${name}" type="${type || 'text'}" placeholder="${ph}" autocomplete="${type === 'password' ? 'new-password' : 'off'}">`;
  const calForm = `${box('link', 'https://calendar.google.com/calendar/ical/…', 'password')}`;
  const calHow = `1. Open ${link(m.calendar_page, "Google Calendar's settings")} on this laptop and click your calendar's name on the left.<br>2. Under "Integrate calendar", copy <b>Secret address in iCal format</b> and paste it here. Anyone with that link can see your calendar, so keep it to yourself.`;
  const via = m.composio, app = (k, name) => via[k] ? `<div class="hint"><b>${name}</b> · ${esc(via[k])}</div>`
      : `<div class="row" style="align-items:center"><span class="hint" style="flex:1"><b>${name}</b></span><button type="button" class="mini" data-cin="${k}">Sign in with Google</button></div>`;
  const comp = via ? `<div class="hint"><b>Google through Composio</b></div>${app('mail', 'Gmail')}${app('calendar', 'Calendar')}${app('drive', 'Drive')}
        <div class="hint">ARIS can read, save drafts, and add an event after you say yes. It can't send or delete.</div><div class="errline" id="tkComp"></div>
        <button type="button" class="mini" data-coff="1">Disconnect Composio</button>`
      : `<details><summary class="hint" style="cursor:pointer"><b>Google through Composio</b> · one sign-in, click to set up</summary>
        <div class="hint">Your Google data and sign-in go through Composio's servers.<br>1. Make a free account at ${link(m.composio_page, 'Composio')}.<br>2. Open its ${link(m.composio_keys, "API keys page")}, make a project API key with full access, and copy it straight away. It starts with <b>ak_</b>.<br>3. Paste it here. It's stored encrypted on this laptop.</div>
        <form class="tkKey" autocomplete="off">${box('key', 'Project API key', 'password')}<div class="errline"></div><div class="row"><button class="mini" type="submit">Connect</button></div></form></details>`;
  const priv = k => !(via && via[k]);
  $('#tkMail').innerHTML = '<div class="hint">Only the model on this laptop reads these, never NVIDIA. ARIS can\'t send or delete anything.</div>' + comp + '<div class="divider"></div>' + [
    !priv('mail') ? '' : m.mail ? on('mail', 'Gmail', m.mail, `Search, read and save drafts. To cancel the password itself, delete it on ${link(m.page, "Google's page")}.`)
      : form('mail', 'Gmail', `1. Open ${link(m.page, "Google's app passwords page")} and make one called ARIS. It needs 2-Step Verification on.<br>2. Paste the 16 letters here. Don't use your normal password.`,
          box('address', 'you@gmail.com', 'email') + box('password', '16-letter app password', 'password'), 'Connect Gmail'),
    !priv('calendar') ? '' : m.calendar ? on('calendar', 'Calendar', m.calendar, 'See your events, and prepare new ones for you to save. Google can take a while to show new events here.',
          `<details><summary class="hint" style="cursor:pointer">Add another calendar</summary><form class="tkConn" data-what="calendar" autocomplete="off">${calForm}<div class="errline"></div><div class="row"><button class="mini" type="submit">Add</button></div></form></details>`)
      : form('calendar', 'Calendar', calHow, calForm, 'Connect Calendar'),
    !priv('drive') ? '' : m.drive ? on('drive', 'Drive', m.drive, 'Find and read files: PDF, Word, Excel, PowerPoint and text. Google Docs are only shortcuts here, so download those as Word or PDF first.')
      : form('drive', 'Drive', `1. Install ${link(m.drive_page, "Google Drive for desktop")} and sign in. Choose "Stream files" to save data.<br>2. Paste the folder it makes, usually G:\\My Drive. Any other folder with your files works too.`,
          box('folder', 'G:\\My Drive'), 'Connect Drive')].filter(Boolean).join('<div class="divider"></div>');
  if (m.guess && $('#tkMail [name=folder]')) $('#tkMail [name=folder]').value = m.guess;
}
document.addEventListener('submit', async e => { const f = e.target; if (!f.matches('.tkConn, .tkKey')) return; e.preventDefault();
  const b = f.querySelector('button'), err = f.querySelector('.errline'), was = b.textContent; b.disabled = true; b.textContent = 'Checking…'; err.textContent = '';
  const data = Object.fromEntries(new FormData(f));
  try { await (f.classList.contains('tkKey') ? post('/composio/connect', data) : post('/mail/connect', {what: f.dataset.what, ...data})); drawMail(); }
  catch (x) { err.textContent = x.message; b.disabled = false; b.textContent = was; } });
document.addEventListener('click', async e => { if (!e.target.closest?.('#tkMail')) return; const w = e.target.dataset && e.target.dataset.off; if (!w) return; try { await post('/mail/disconnect', {what: w}); } catch (_) {} drawMail(); });

// Composio: open Google's sign-in, then ask every few seconds whether it's done
document.addEventListener('click', async e => { if (!e.target.closest?.('#tkMail')) return; const d = e.target.dataset || {}; if (!d.cin && !d.coff) return;
  const b = e.target, err = t => { const x = $('#tkComp'); if (x) x.textContent = t; }; b.disabled = true;
  if (d.coff) { try { const r = await post('/composio/off'); await drawMail();
      if (!r.signed_out) $('#tkMail').insertAdjacentHTML('afterbegin', '<div class="errline">The key is deleted here, but Composio didn\'t confirm the Google sign-out. Remove Composio at myaccount.google.com/connections.</div>'); }
    catch (x) { err(x.message); b.disabled = false; } return; }
  const tab = window.open('about:blank', '_blank'); b.textContent = 'Waiting for Google…';
  try { const r = await post('/composio/signin', {app: d.cin}); if (tab) { tab.opener = null; tab.location = r.url; } else err('Your browser blocked the sign-in page. Allow pop-ups for ARIS and try again.');
    for (let n = 0; tab && n < 45; n++) { await new Promise(ok => setTimeout(ok, 4000)); const c = await post('/composio/check'); if (c.apps[d.cin]) return drawMail(); }
    if (tab) err('No sign-in arrived. Try again.'); }
  catch (x) { if (tab) tab.close(); err(x.message); }
  b.disabled = false; b.textContent = 'Sign in with Google'; });

function drawAsk(pending){
  const sig = JSON.stringify(pending.map(r => r.id)); if (sig === S.seenAsk) return; S.seenAsk = sig;
  ask.innerHTML = pending.map(r => `<div class="card lg-frost" data-id="${r.id}"><b>${esc(r.label)}?</b>
      <div>${esc(r.app === '*' ? 'ARIS' : r.app)} · task ${esc(r.task)}</div>
      ${r.detail ? `<div class="dt">${esc(r.detail)}</div>` : ''}
      ${r.risky ? '<div class="risky">This pays, sends, deletes, signs in or submits, so ARIS asks every time.</div>' : ''}
      <div class="row"><button type="button" class="send lg-accent" data-a="yes">Allow</button>
        ${r.risky ? '' : '<button type="button" class="mini" data-a="always">Always allow</button>'}
        <button type="button" class="mini" data-a="no">Don't allow</button></div></div>`).join('');
}

ask.addEventListener('click', async e => { const b = e.target.closest('button'), c = e.target.closest('.card'); if (!b || !c) return;
  b.disabled = true; try { await post('/permissions/answer', {id: +c.dataset.id, answer: b.dataset.a}); } catch (_) {}
  S.seenAsk = ''; refresh(); });
$('#tkPc').addEventListener('click', () => { const on = !$('#tkPc').classList.contains('on');
  $('#tkPc').classList.toggle('on', on); $('#tkPc').setAttribute('aria-checked', on); });
$('#tkFilter').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; S.filter = b.dataset.f;
  $('#tkFilter').querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); refresh(); });
$('#tkChanList').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; S.channel = b.dataset.c; refresh(); });
$('#tkList').addEventListener('click', async e => { const b = e.target.closest('button'), c = e.target.closest('.tk-task'); if (!b || !c) return;
  const id = +c.dataset.id;
  if (b.dataset.a === 'toggle') { S.expanded.has(id) ? S.expanded.delete(id) : S.expanded.add(id); refresh(); }
  if (b.dataset.a === 'stop') { b.disabled = true; b.textContent = 'Stopping…'; try { await post('/tasks/stop', {id}); } catch (_) {} refresh(); } });
$('#tkRules').addEventListener('change', async e => { const s = e.target.closest('select'); if (!s) return;
  try { await post('/permissions/rule', {key: s.dataset.k, choice: s.value}); $('#tkRuleErr').textContent = ''; } catch (err) { $('#tkRuleErr').textContent = err.message; }
  s.blur(); refresh(); });
$('#tkRuleForm').addEventListener('submit', async e => { e.preventDefault();
  try { await post('/permissions/rule', {key: $('#tkRuleKey').value.trim(), choice: $('#tkRuleVal').value}); $('#tkRuleKey').value = ''; $('#tkRuleErr').textContent = ''; }
  catch (err) { $('#tkRuleErr').textContent = err.message; } refresh(); });
$('#tkForm').addEventListener('submit', async e => { e.preventDefault(); const goal = $('#tkGoal').value.trim(); if (!goal) return;
  const pc = $('#tkPc').classList.contains('on');
  try { await post(pc ? '/pilot/run' : '/run', {goal, channel: $('#tkChan').value.trim()}); $('#tkGoal').value = ''; $('#tkErr').textContent = ''; }
  catch (err) { $('#tkErr').textContent = err.message === 'the hive is busy' ? 'ARIS is busy with another task. Try again when it finishes.' : err.message; }
  setTimeout(refresh, 400); });

try { if (localStorage.getItem('aris.view') === 'tasks') btn.click(); } catch (_) {}
refresh();
})();
