/* ARIS Connectors, Skills and Browser views. Uses $, esc and post-like fetches; the liquid-glass tokens.
   One pane per view; everything inside it is flat (owner's liquid-glass rules). */
(() => {
const css = `
.mv[hidden]{display:none}
.mv{grid-template-columns:minmax(0,1fr)!important}
.mv .body{flex:1;overflow:auto;padding:18px 22px 24px;max-width:900px;width:100%;margin:0 auto;box-sizing:border-box}
.mv h2{margin:0 0 8px}.mv h2:not(:first-child){margin-top:26px}
.mv .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:8px}
.mv .tile{padding:12px 14px;border-radius:16px;background:var(--lg-fill);font-size:12.5px;line-height:1.45;display:flex;flex-direction:column;gap:6px}
.mv .tile b{font-size:13.5px}.mv .tile p{margin:0;color:var(--lg-l3);flex:1;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.mv .tile .row{margin:0;align-items:center}.mv .tile .row span{flex:1;color:var(--lg-ok);font-size:12px}
.mv .in{width:100%;box-sizing:border-box;border-radius:14px;padding:10px 13px;font-size:13px;margin-bottom:8px}
.mv textarea.in{min-height:130px;resize:vertical}
.lg-bar{display:flex;gap:8px;align-items:center;margin:0 0 14px;flex-wrap:wrap}.lg-bar .in{flex:1;min-width:160px;margin:0}
.lg-row{display:grid;grid-template-columns:8px minmax(0,1fr) auto;gap:4px 12px;padding:12px 14px;border-radius:16px;background:var(--lg-fill);margin-bottom:6px;font-size:12.5px;line-height:1.45}
.lg-row i{width:8px;height:8px;border-radius:50%;margin-top:5px;background:#e0a63c}.lg-row.error i{background:#ff5d6c}
.lg-row b{font-size:13px;font-weight:600;overflow-wrap:anywhere}.lg-row .n{color:var(--lg-l3);white-space:nowrap;font-variant-numeric:tabular-nums}
.lg-row p{grid-column:2/-1;margin:0;color:var(--lg-l3);overflow-wrap:anywhere}
.lg-line{display:grid;grid-template-columns:92px 90px minmax(0,1fr);gap:10px;padding:5px 2px;font-size:12px;line-height:1.45}
.lg-line span{color:var(--lg-l3);font-variant-numeric:tabular-nums;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.lg-line div{overflow-wrap:anywhere;white-space:pre-wrap}
.lg-line.warning div{color:#e0a63c}.lg-line.error div{color:#ff7d89}
@media(max-width:560px){.lg-line{grid-template-columns:auto 1fr}.lg-line div{grid-column:1/-1}.lg-row{grid-template-columns:8px minmax(0,1fr)}.lg-row .n{grid-column:2}}
.mv .shot{width:100%;border-radius:14px;background:var(--lg-fill);min-height:200px;display:block}
`;
document.head.appendChild(Object.assign(document.createElement('style'), {textContent: css}));

const seg = document.querySelector('.seg'), hive = document.getElementById('hiveView');
if (!seg || !hive) return;
const call = async (path, body) => { const r = await fetch(path, body === undefined ? undefined : {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.error || 'That did not work.'); return d; };
const views = {}, draw = {};
function add(id, label, html) {
  const btn = Object.assign(document.createElement('button'), {type: 'button', textContent: label}); btn.dataset.v = id; seg.appendChild(btn);
  const v = document.createElement('main'); v.className = 'layout mv'; v.id = id + 'View'; v.hidden = true;
  v.innerHTML = `<section class="panel chat" data-glass><div class="body">${html}</div></section>`;
  hive.parentNode.appendChild(v); views[id] = v; return v;
}
seg.addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return;
  const mine = views[b.dataset.v];
  for (const v of Object.values(views)) v.hidden = v !== mine;
  if (mine) { seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); hive.hidden = true;
    for (const id of ['codeView', 'contentView', 'tasksView']) { const v = document.getElementById(id); if (v) v.hidden = true; }
    draw[b.dataset.v](); }
  if (window.LiquidGlass) LiquidGlass.redraw(); });

/* ---------------------------------------------------------------- connectors */
const con = add('connect', 'Connectors', `<h2 class="lg-label">Google</h2><div id="mvGoogle"></div>
  <h2 class="lg-label">Every other app</h2>
  <div class="hint">Slack, Notion, GitHub and hundreds more, through Composio. ARIS asks before it reads from one, and asks every single time before it changes, posts, sends or deletes anything.</div>
  <input class="in lg-input" id="mvFind" placeholder="Search apps" autocomplete="off"><div class="errline" id="mvAppErr"></div><div class="grid" id="mvApps"></div>`);
const mail = document.getElementById('tkMail');   // Google's sign-ins (tasks.js) live here now
if (mail) { mail.previousElementSibling?.remove(); mail.previousElementSibling?.remove(); con.querySelector('#mvGoogle').appendChild(mail); }
let apps = [];
draw.connect = async () => {
  window.arisDrawMail?.();
  const q = $('#mvFind').value.trim();
  let d; try { d = await call('/apps?search=' + encodeURIComponent(q)); } catch (x) { $('#mvAppErr').textContent = x.message; return; }
  if (q !== $('#mvFind').value.trim()) return;
  $('#mvAppErr').textContent = d.error || '';
  apps = d.items.slice().sort((a, b) => b.on - a.on);
  $('#mvApps').innerHTML = !d.key ? '<div class="hint">Add your Composio key above first (Google through Composio).</div>'
    : apps.map(a => `<div class="tile"><b>${esc(a.name)}</b><p>${esc(a.about)}</p><div class="row">${a.on ? `<span>Connected</span><button type="button" class="mini" data-off="${esc(a.slug)}">Disconnect</button>`
      : a.open ? '<span>Needs no sign-in</span>' : `<button type="button" class="mini" data-in="${esc(a.slug)}">Connect</button>`}</div></div>`).join('') || '<div class="hint">No app by that name.</div>';
};
let typing = 0; $('#mvFind').oninput = () => { clearTimeout(typing); typing = setTimeout(draw.connect, 400); };
$('#mvApps').onclick = async e => { const b = e.target.closest('button'); if (!b) return; const {in: on, off} = b.dataset, err = t => $('#mvAppErr').textContent = t; err('');
  b.disabled = true;
  if (off) { try { const r = await call('/apps/disconnect', {app: off}); if (!r.signed_out) err('Removed here, but Composio didn’t confirm the sign-out. Check composio.dev.'); } catch (x) { err(x.message); } return draw.connect(); }
  const tab = window.open('about:blank', '_blank'); b.textContent = 'Waiting for you to sign in…';
  try {
    const r = await call('/apps/signin', {app: on});
    if (!tab) return err('Your browser blocked the sign-in page. Allow pop-ups for ARIS and try again.');
    tab.opener = null; tab.location = r.url;
    for (let n = 0; n < 45; n++) { await new Promise(ok => setTimeout(ok, 4000)); if ((await call('/apps/check', {})).connected[on]) return draw.connect(); }
    err('No sign-in arrived. Try again.');
  } catch (x) { tab?.close(); err(x.message); }
  b.disabled = false; b.textContent = 'Connect'; };

/* ---------------------------------------------------------------- skills */
add('skills', 'Skills', `<h2 class="lg-label">Skills</h2>
  <div class="hint">How you like a kind of job done. ARIS sees each skill's one-line description and opens the skill when a job fits it.</div>
  <div class="grid" id="mvSkills"></div>
  <h2 class="lg-label">Add one</h2>
  <form id="mvSkillForm"><input class="in lg-input" id="skName" placeholder="Name, e.g. CV writing" autocomplete="off">
    <input class="in lg-input" id="skAbout" placeholder="When should ARIS use it?" autocomplete="off">
    <textarea class="in lg-input" id="skText" placeholder="What should ARIS do, step by step?"></textarea>
    <div class="row"><button class="mini go" type="submit">Save skill</button><button class="mini" type="button" id="skUp">Add a .skill, .zip or .md file</button></div>
    <input type="file" id="skFile" accept=".skill,.zip,.md" hidden><div class="errline" id="skErr"></div></form>`);
draw.skills = async () => {
  let list = []; try { list = await call('/skills'); } catch (x) { $('#skErr').textContent = x.message; }
  $('#mvSkills').innerHTML = list.map(s => `<div class="tile"><b>${esc(s.name)}</b><p>${esc(s.about || 'No description.')}</p><div class="row">
      <span>${s.on ? 'On' : 'Off'}</span><button type="button" class="mini" data-t="${esc(s.name)}" data-on="${s.on ? '' : '1'}">${s.on ? 'Turn off' : 'Turn on'}</button>
      ${s.yours ? `<button type="button" class="mini" data-rm="${esc(s.name)}">Remove</button>` : ''}</div></div>`).join('') || '<div class="hint">No skills yet.</div>';
};
$('#mvSkills').onclick = async e => { const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.rm && b.textContent !== 'Sure?') { b.textContent = 'Sure?'; return; }
  try { await call(b.dataset.rm ? '/skills/remove' : '/skills/toggle', b.dataset.rm ? {name: b.dataset.rm} : {name: b.dataset.t, on: !!b.dataset.on}); $('#skErr').textContent = ''; }
  catch (x) { $('#skErr').textContent = x.message; } draw.skills(); };
$('#mvSkillForm').onsubmit = async e => { e.preventDefault();
  try { await call('/skills/add', {name: $('#skName').value, about: $('#skAbout').value, text: $('#skText').value}); e.target.reset(); $('#skErr').textContent = ''; draw.skills(); }
  catch (x) { $('#skErr').textContent = x.message; } };
$('#skUp').onclick = () => $('#skFile').click();
$('#skFile').onchange = e => { const f = e.target.files[0]; if (!f) return; const r = new FileReader();
  r.onload = async () => { try { await call('/skills/upload', {name: f.name, data: String(r.result).split(',')[1]}); $('#skErr').textContent = ''; } catch (x) { $('#skErr').textContent = x.message; } e.target.value = ''; draw.skills(); };
  r.readAsDataURL(f); };

/* ---------------------------------------------------------------- browser */
const br = add('browser', 'Browser', `<h2 class="lg-label">ARIS’s browser</h2>
  <div class="hint">Its own window and profile: it never sees your browser, history or sign-ins. To let ARIS use a site you have an account on, open the window and sign in there yourself. ARIS never types passwords, codes or card numbers, and asks before anything that pays, sends, deletes or submits.</div>
  <div class="row"><button type="button" class="mini go" id="brOpen">Open the window to sign in</button><button type="button" class="mini" id="brClose">Close it</button></div>
  <label class="fl"><span class="switch" id="brHidden" role="switch" aria-checked="false"><span class="track"></span></span>Keep the window hidden while ARIS works (some sites block hidden browsers)</label>
  <div class="errline" id="brErr"></div><div class="hint" id="brWhere"></div><img class="shot" id="brShot" alt="What ARIS’s browser shows" hidden>`);
let shot = -1, timer = 0;
draw.browser = async () => {
  clearTimeout(timer); if (br.hidden) return;
  try { const d = await call('/browser');
    $('#brHidden').classList.toggle('on', d.hidden); $('#brHidden').setAttribute('aria-checked', d.hidden);
    $('#brWhere').textContent = !d.found ? 'No Edge or Chrome was found on this PC.' : d.url ? `${d.title} · ${d.url}` : 'Nothing open yet.';
    if (d.shot && d.shot !== shot) { shot = d.shot; $('#brShot').src = '/browser/shot?v=' + shot; $('#brShot').hidden = false; }
  } catch (_) {}
  timer = setTimeout(draw.browser, 2000);
};
const brDo = (path, body) => async () => { $('#brErr').textContent = ''; try { await call(path, body ? body() : {}); } catch (x) { $('#brErr').textContent = x.message; } draw.browser(); };
$('#brOpen').onclick = brDo('/browser/window'); $('#brClose').onclick = brDo('/browser/close');
$('#brHidden').onclick = brDo('/browser/settings', () => ({hidden: !$('#brHidden').classList.contains('on')}));

/* ---------------------------------------------------------------- logs: repeated problems are one entry, with a count */
const lo = add('logs', 'Logs', `<div class="lg-bar"><input class="in lg-input" id="loFind" placeholder="Search the logs" autocomplete="off" aria-label="Search the logs">
    <button type="button" class="mini" id="loCopy">Copy</button><button type="button" class="mini" id="loClear">Clear problems</button></div>
  <div class="errline" id="loErr"></div><h2 class="lg-label" id="loHead">Problems</h2><div id="loBad"></div>
  <h2 class="lg-label">Everything ARIS did, newest first</h2><div id="loAll"></div>`);
const ago = t => { const s = Date.now() / 1000 - t; return s < 60 ? 'just now' : s < 3600 ? Math.round(s / 60) + ' min ago' : s < 86400 ? Math.round(s / 3600) + ' h ago' : Math.round(s / 86400) + ' d ago'; };
const at = t => { const d = new Date(t * 1000), p = n => String(n).padStart(2, '0'); return `${p(d.getDate())}/${p(d.getMonth() + 1)} ${p(d.getHours())}:${p(d.getMinutes())}`; };
let logTimer = 0, logs = null, was = '', sure = 0;
draw.logs = async () => {
  clearTimeout(logTimer); if (lo.hidden) return;
  try { logs = await call('/logs?search=' + encodeURIComponent($('#loFind').value.trim())); $('#loErr').textContent = ''; } catch (x) { $('#loErr').textContent = 'ARIS did not answer. Is it still running?'; }
  if (logs) {
    const now = JSON.stringify([logs.problems, logs.lines[0], logs.lines.length, Math.floor(Date.now() / 60000)]);
    if (now !== was && !String(getSelection())) { was = now;
      const finding = $('#loFind').value.trim();
      $('#loHead').textContent = logs.problems.length ? `Problems (${logs.problems.length})` : 'Problems';
      $('#loBad').innerHTML = logs.problems.map(g => `<div class="lg-row ${esc(g.bad)}"><i title="${g.bad === 'error' ? 'Serious' : 'ARIS usually copes with this by itself'}"></i><b>${esc(g.means || g.msg.split('\n')[0].slice(0, 160))}</b>
        <span class="n">${g.count > 1 ? g.count + ' times · ' : ''}${ago(g.last)}</span><p>${g.means ? esc(g.who + ': ' + g.msg.split('\n')[0].slice(0, 260)) : esc(g.who)}${g.count > 1 ? ' · first ' + at(g.first) : ''}</p></div>`).join('')
        || `<div class="hint">${finding ? 'No problem matches that.' : 'Nothing has gone wrong.'}</div>`;
      $('#loAll').innerHTML = logs.lines.map(l => `<div class="lg-line ${esc(l.bad)}"><span>${at(l.t)}</span><span>${esc(l.who)}</span><div>${esc(l.msg.slice(0, 400))}</div></div>`).join('') || `<div class="hint">${finding ? 'No line matches that.' : 'Nothing yet.'}</div>`;
    }
  }
  logTimer = setTimeout(draw.logs, 4000);
};
$('#loFind').oninput = () => { clearTimeout(logTimer); logTimer = setTimeout(draw.logs, 250); };
$('#loCopy').onclick = async e => { if (!logs) return; const b = e.target;
  const text = 'ARIS problems\n' + logs.problems.map(g => `[${g.bad}] ${g.count}x, last ${at(g.last)}, ${g.who}: ${g.msg}`).join('\n') + '\n\nLast lines, newest first\n' + logs.lines.slice(0, 80).map(l => `${at(l.t)} ${l.who}: ${l.msg}`).join('\n');
  try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch (_) { b.textContent = 'Could not copy'; } setTimeout(() => b.textContent = 'Copy', 1600); };
$('#loClear').onclick = async e => { const b = e.target; if (Date.now() - sure > 4000) { sure = Date.now(); b.textContent = 'Sure?'; setTimeout(() => b.textContent = 'Clear problems', 4000); return; }
  sure = 0; b.textContent = 'Clear problems'; try { logs = await call('/logs/clear', {}); was = ''; } catch (x) { $('#loErr').textContent = x.message; } draw.logs(); };
})();
