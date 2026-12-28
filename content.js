/* ARIS Content: source -> drafts per platform -> approve -> schedule. Uses $, esc from ui.html and the liquid-glass tokens.
   Glass only on the three panes and the primary button; everything inside is flat (owner's liquid-glass rules). */
(() => {
const css = `
#contentView[hidden]{display:none}
#ctMain{flex:1;overflow:auto;padding:18px 22px 10px}
#ctMain::-webkit-scrollbar,#ctSide .scroll::-webkit-scrollbar{width:8px}
#ctMain::-webkit-scrollbar-thumb{background:var(--lg-fill);border-radius:8px}
.ct-src{width:100%;box-sizing:border-box;min-height:180px;resize:vertical;border-radius:16px;padding:11px 13px;font-size:12.5px;line-height:1.5;color-scheme:dark}
.ct-plats{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.ct-plats label{display:inline-flex;align-items:center;gap:6px;padding:6px 11px;border-radius:999px;background:var(--lg-fill);font-size:12px;color:var(--lg-l2);cursor:pointer}
.ct-plats input{accent-color:#A08CFF;margin:0}
.ct-plats label:has(input:checked){background:var(--lg-fill2);color:var(--lg-l1)}
.ct-filter{display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap;align-items:center}
.ct-filter .mini.on{background:var(--lg-fill2);color:var(--lg-l1)}
.ct-post{padding:12px 14px;border-radius:16px;background:rgba(0,0,0,.16);font-size:13px;line-height:1.55}
.ct-post+.ct-post{margin-top:8px}
.ct-post .hd{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--lg-l3)}
.ct-post .hd b{color:var(--lg-l1);font-weight:600;font-size:13px}
.ct-post .hd .st{margin-left:auto}
.ct-post .fld{margin-top:7px;white-space:pre-wrap;overflow-wrap:anywhere}
.ct-post .fld small{display:block;font-size:10.5px;letter-spacing:.06em;text-transform:uppercase;color:var(--lg-l3)}
.ct-post .warn{margin-top:7px;font-size:12px;color:var(--lg-danger);overflow-wrap:anywhere}
.ct-post textarea{width:100%;box-sizing:border-box;margin-top:4px;border-radius:10px;padding:7px 9px;font:inherit;color-scheme:dark;resize:vertical}
.ct-job{display:flex;align-items:center;gap:9px;padding:9px 12px;border-radius:14px;background:var(--lg-fill);font-size:12.5px;margin-bottom:12px}
.ct-job.error{color:var(--lg-danger)}
.ct-clip{padding:10px 12px;border-radius:14px;background:rgba(0,0,0,.14);font-size:12.5px;line-height:1.45}
.ct-clip+.ct-clip{margin-top:6px}
.ct-clip b{font-variant-numeric:tabular-nums}
.ct-clip small{display:block;color:var(--lg-l3);margin-top:3px}
.ct-ed{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--lg-l2);margin-bottom:8px}
.ct-ed .dot{flex:none;width:8px;height:8px;border-radius:50%;background:var(--lg-l3)}.ct-ed .dot.on{background:var(--lg-ok)}
.ct-ed .mini{margin-left:auto}
.ct-exp{padding:9px 11px;border-radius:14px;background:rgba(0,0,0,.14);font-size:12.5px;line-height:1.4}
.ct-exp+.ct-exp{margin-top:6px}
.ct-exp b{display:block;font-weight:600;overflow-wrap:anywhere}
.ct-exp small{display:block;color:var(--lg-l3);font-size:11px;margin-top:1px}
.ct-exp .row{margin-top:7px}
.ct-stat{display:flex;justify-content:space-between;font-size:12px;padding:3px 2px;color:var(--lg-l2)}
.ct-stat b{color:var(--lg-l1);font-weight:600;font-variant-numeric:tabular-nums}
#contentView .memory h2:not(:first-child){margin-top:18px}
`;
document.head.appendChild(Object.assign(document.createElement('style'), {textContent: css}));

const seg = document.querySelector('.seg'), hive = document.getElementById('hiveView');
if (!seg || !hive) return;
const btn = Object.assign(document.createElement('button'), {type: 'button', textContent: 'Content'});
btn.dataset.v = 'content'; seg.appendChild(btn);

const view = document.createElement('main'); view.className = 'layout'; view.id = 'contentView'; view.hidden = true;
view.innerHTML = `
<aside class="panel agents" data-glass id="ctSide"><h2 class="lg-label">New content</h2><div class="scroll">
  <form id="ctForm">
    <textarea class="ct-src lg-input" id="ctSource" placeholder="Paste a podcast transcript, an article or an idea. Long sources are condensed once, then every platform gets its own post."></textarea>
    <div class="ct-plats" id="ctPlats"></div>
    <div class="errline" id="ctErr"></div>
    <div class="row"><button class="send lg-accent" type="submit" id="ctGo">Draft posts</button></div>
  </form>
  <div class="divider"></div>
  <h2 class="lg-label">Shorts from a transcript</h2>
  <form id="ctClipForm">
    <textarea class="ct-src lg-input" id="ctTranscript" style="min-height:110px" placeholder="Timestamped transcript: lines like [01:23] text, or SRT"></textarea>
    <div class="row"><select class="field lg-input" id="ctN" style="margin:0;width:auto"><option>3</option><option selected>5</option><option>8</option></select>
      <button class="mini" type="submit">Find clips</button></div>
  </form>
</div></aside>
<section class="panel chat" data-glass>
  <div id="ctMain">
    <div id="ctJob"></div>
    <div class="ct-filter" id="ctFilter">
      <button type="button" class="mini on" data-s="draft">Drafts</button><button type="button" class="mini" data-s="approved">Approved</button>
      <button type="button" class="mini" data-s="posted">Posted</button><button type="button" class="mini" data-s="rejected">Rejected</button>
      <span style="flex:1"></span><button type="button" class="mini" id="ctPlan" hidden>Give approved posts times</button></div>
    <div id="ctPosts"></div>
  </div>
</section>
<aside class="panel memory" data-glass><div class="scroll">
  <h2 class="lg-label">Video editor</h2>
  <div id="ctEd"><div class="hint">Checking the video editor…</div></div>
  <h2 class="lg-label">Clips</h2><div id="ctClips"><div class="hint">Press Find clips on a finished video above. ARIS picks the best moments, cuts them to 9:16 with the editor's ffmpeg, and sends them back to the editor.</div></div>
  <h2 class="lg-label">Saving</h2><div id="ctStats"></div>
  <h2 class="lg-label">Taste guide</h2><div class="hint">Edit <code>taste.md</code> in the ARIS folder. Every post is checked against it.</div>
  <div class="hint" id="ctLearned"></div>
</div></aside>`;
hive.parentNode.appendChild(view);

const S = {filter: 'draft', open: false, timer: 0, chosen: null, data: null, editing: null};
const NAMES = {x: 'X', threads: 'Threads', linkedin: 'LinkedIn', instagram: 'Instagram', tiktok: 'TikTok',
  youtube_shorts: 'YouTube Shorts', youtube: 'YouTube', facebook: 'Facebook'};
const call = async (what, body) => { const r = await fetch('/content/' + what, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body || {})});
  const d = await r.json(); if (!r.ok) throw new Error(d.error || 'That did not work.'); return d; };

// code.js hides the Hive and Code views for any other button; this file shows or hides its own.
seg.addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return;
  const on = b.dataset.v === 'content'; view.hidden = !on; S.open = on;
  if (on) { seg.querySelectorAll('button').forEach(x => x.classList.toggle('on', x === b)); try { localStorage.setItem('aris.view', 'content'); } catch (_) {}
    hive.hidden = true; const cv = document.getElementById('codeView'); if (cv) cv.hidden = true; refresh(); }
  if (window.LiquidGlass) LiquidGlass.redraw(); });

async function refresh(){
  clearTimeout(S.timer);
  if (!S.open) return;
  try { S.data = await (await fetch('/content')).json(); draw(); } catch (_) {}
  S.timer = setTimeout(refresh, S.data && S.data.job.state === 'running' ? 1500 : 6000);
}

function draw(){
  const d = S.data;
  if (!S.chosen) { S.chosen = new Set(d.chosen);
    $('#ctPlats').innerHTML = d.platforms.map(p => `<label><input type="checkbox" value="${p}" ${S.chosen.has(p) ? 'checked' : ''}>${NAMES[p] || p}</label>`).join(''); }
  const j = d.job;
  $('#ctJob').innerHTML = j.state === 'running' ? `<div class="ct-job"><span class="spin"></span>${esc(j.what)}…</div>`
    : j.state === 'done' ? `<div class="ct-job">${esc(j.what)}: ${esc(j.note)}${j.secs ? ` · ${j.secs}s` : ''}</div>`
    : j.state === 'error' ? `<div class="ct-job error">${esc(j.what)} failed: ${esc(j.note)}</div>` : '';
  $('#ctGo').disabled = j.state === 'running';
  const posts = d.posts.filter(p => p.status === S.filter);
  $('#ctPlan').hidden = S.filter !== 'approved' || !posts.some(p => !p.due_at);
  if (S.editing === null) $('#ctPosts').innerHTML = posts.length ? posts.map(post).join('')
    : `<div class="hint">${S.filter === 'draft' ? 'Paste something on the left and press Draft posts. Drafts wait here for you; nothing is posted without your OK.' : 'Nothing here yet.'}</div>`;
  const ed = d.editor;
  if (ed) $('#ctEd').innerHTML = !ed.installed
    ? `<div class="hint">The video editor isn't set up at ${esc(ed.home || 'its folder')}. ${esc(ed.error || 'Run its setup.bat, or set "editor.home" in config.json.')}</div>`
    : `<div class="ct-ed"><span class="dot ${ed.running ? 'on' : ''}"></span>${ed.running ? 'Running' : 'Closed'}
         <button type="button" class="mini" data-ed="open">${ed.running ? 'Open' : 'Start and open'}</button></div>`
      + (ed.exports.length ? ed.exports.map(x => `<div class="ct-exp"><b>${esc(x.title)}</b>
          <small>${x.shapes.join(' · ')} · ${new Date(x.updated * 1000).toLocaleDateString()}</small>
          <div class="row"><button type="button" class="mini" data-ed="posts" data-b="${esc(x.base)}">Make posts</button>
          ${x.has_srt ? `<button type="button" class="mini" data-ed="clips" data-b="${esc(x.base)}">Find clips</button>` : ''}</div></div>`).join('')
        : '<div class="hint">Finished videos you export in the editor show up here, ready to turn into posts and clips.</div>');
  const noFF = d.editor && d.editor.ffmpeg === false;
  const cutBar = d.clip_source && d.clips.length ? `<div class="row" style="margin-bottom:8px">${noFF
      ? `<div class="hint">Cutting needs ffmpeg, which isn't on this PC yet. Run the editor's setup.bat, or <code>scoop install ffmpeg</code> (about 80 MB). The clip list below is kept.</div>`
      : `<button type="button" class="mini" data-ed="cut">Cut ${d.clips.length} clips to 9:16</button>`}
      ${d.cut.length ? `<button type="button" class="mini go" data-ed="send">Send ${d.cut.length} to the editor</button>` : ''}</div>` : '';
  $('#ctClips').innerHTML = d.clips.length ? cutBar + d.clips.map(c => `<div class="ct-clip"><b>${esc(c.start)}–${esc(c.end)}</b> ${esc(c.hook)}<small>${esc(c.why || '')}</small></div>`).join('')
    : $('#ctClips').innerHTML;
  const c = d.stats.calls || {};
  $('#ctStats').innerHTML = [['Local model calls', c.local || 0], ['NVIDIA fast calls', c.cloud_fast || 0], ['NVIDIA big calls', c.cloud_big || 0],
    ['Answers from cache', d.stats.cache_hits || 0], ['Saved answers', d.cache.entries]].map(([k, v]) => `<div class="ct-stat">${k}<b>${v}</b></div>`).join('');
  const learned = Object.entries(d.learned || {});
  $('#ctLearned').textContent = learned.length
    ? 'Learning your style from approved posts: ' + learned.map(([p, n]) => `${NAMES[p] || p} ${n}`).join(', ') + '. Edits you make before approving count most.'
    : 'Approve or edit drafts and ARIS learns your style from them for the next ones.';
}

function post(p){
  const fields = Object.entries(p.content).map(([k, v]) => `<div class="fld"><small>${esc(k)}</small>${esc(v)}</div>`).join('');
  const acts = p.status === 'draft' ? `<div class="row"><button class="mini go" data-a="approve" data-id="${p.id}">Approve</button>
      <button class="mini" data-a="edit" data-id="${p.id}">Edit</button><button class="mini" data-a="reject" data-id="${p.id}">Reject</button></div>` : '';
  return `<div class="ct-post" data-id="${p.id}"><div class="hd"><b>${NAMES[p.platform] || esc(p.platform)}</b>${esc(p.source || '')}
    <span class="st">${p.due_at ? esc(p.due_at) : ''}</span></div>${fields}
    ${p.passed ? '' : `<div class="warn">Didn't pass every check: ${esc(p.note || '')}</div>`}${acts}</div>`;
}

$('#ctPosts').onclick = async e => { const b = e.target.closest('button[data-a]'); if (!b) return; const id = +b.dataset.id;
  if (b.dataset.a === 'edit') { const p = S.data.posts.find(x => x.id === id); S.editing = id;
    const card = b.closest('.ct-post');
    card.querySelectorAll('.fld').forEach((f, i) => { const k = Object.keys(p.content)[i];
      f.innerHTML = `<small>${esc(k)}</small><textarea class="lg-input" data-k="${esc(k)}" rows="${Math.min(10, String(p.content[k]).split('\n').length + 1)}">${esc(p.content[k])}</textarea>`; });
    b.parentNode.innerHTML = `<button class="mini go" data-a="save" data-id="${id}">Save</button><button class="mini" data-a="cancel" data-id="${id}">Cancel</button>`; return; }
  if (b.dataset.a === 'save') { const content = {}; b.closest('.ct-post').querySelectorAll('textarea').forEach(t => content[t.dataset.k] = t.value);
    try { await call('edit', {id, content}); } catch (x) { alert(x.message); return; } }
  if (b.dataset.a === 'approve' || b.dataset.a === 'reject') await call(b.dataset.a, {ids: [id]}).catch(x => alert(x.message));
  S.editing = null; refresh(); };

$('#ctFilter').onclick = async e => { const b = e.target.closest('button'); if (!b) return;
  if (b.id === 'ctPlan') { await call('plan').catch(x => alert(x.message)); return refresh(); }
  S.filter = b.dataset.s; S.editing = null; $('#ctFilter').querySelectorAll('[data-s]').forEach(x => x.classList.toggle('on', x === b)); draw(); };

// Video editor actions live in the right pane (status, finished videos) and the clip list.
view.querySelector('.memory').addEventListener('click', async e => { const b = e.target.closest('[data-ed]'); if (!b) return;
  const a = b.dataset.ed, base = b.dataset.b; b.disabled = true;
  try {
    if (a === 'open') { const w = window.open('about:blank', '_blank'); const r = await call('editor-start');
      if (w) w.location = r.url; else location.assign(r.url); }
    else if (a === 'posts') { await call('export-posts', {base, platforms: [...S.chosen]}); S.filter = 'draft'; }
    else if (a === 'clips') await call('export-clips', {base, n: +$('#ctN').value});
    else if (a === 'cut') await call('cut');
    else if (a === 'send') { const r = await call('send', {all: true});
      alert(r.sent.map(([f, where]) => `${f.split(/[\\/]/).pop()} → ${where}`).join('\n')); }
  } catch (x) { alert(x.message); }
  b.disabled = false; refresh(); });

$('#ctPlats').onchange =e => { const i = e.target; if (i.checked) S.chosen.add(i.value); else S.chosen.delete(i.value); };
$('#ctForm').onsubmit = async e => { e.preventDefault(); $('#ctErr').textContent = '';
  try { await call('repurpose', {source: $('#ctSource').value, platforms: [...S.chosen]}); S.filter = 'draft'; refresh(); }
  catch (x) { $('#ctErr').textContent = x.message; } };
$('#ctClipForm').onsubmit = async e => { e.preventDefault(); $('#ctErr').textContent = '';
  try { await call('clips', {transcript: $('#ctTranscript').value, n: +$('#ctN').value}); refresh(); }
  catch (x) { $('#ctErr').textContent = x.message; } };

try { if (localStorage.getItem('aris.view') === 'content') btn.click(); } catch (_) {}
})();
