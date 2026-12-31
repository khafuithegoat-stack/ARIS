"""Proof for the critic: what a worker really made, looked at by code instead of taken on its word.

page(path) opens an .html file in a hidden browser, presses its Start button, its keys and its buttons, and says what
happened. files() reads the files, checks that code can run at all, and returns (text for the critic, things that are
simply broken). Broken things go straight back to the worker: no model gets to wave them through."""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NOWIN = 0x08000000 if os.name == "nt" else 0
OVER = r"/game\s*over|you (lost|lose|died)|\btry again\b|play again/i"

# Runs in the page before the steps. $see() is what a person would see now, words drawn on a canvas included. $fx counts what a page
# can do without changing its looks: copy, save, send, open a link, print, make a sound.
SEE = r"""if(!window.$see){const P=CanvasRenderingContext2D.prototype,F=P.fillText;window.$drawn=[];window.$fx=window.$fx||0;window.$kept=window.$kept||0;
P.fillText=function(t){$drawn.push([performance.now(),String(t)]);if($drawn.length>400)$drawn.splice(0,200);return F.apply(this,arguments)};
const spy=(o,k,kept,out)=>{try{const f=o[k];if(!f)return;o[k]=function(...a){$fx++;if(kept)$kept++;return out?out():f.apply(this,a)}}catch(_){}};
spy(window,'open',1,()=>null);spy(window,'alert');spy(window,'confirm');spy(window,'prompt');spy(window,'print',0,()=>{});spy(window,'fetch',1);spy(Storage.prototype,'setItem',1);spy(XMLHttpRequest.prototype,'send',1);
spy(HTMLMediaElement.prototype,'play');spy(URL,'createObjectURL',1);spy(Element.prototype,'scrollIntoView');spy(window,'scrollTo');try{spy(speechSynthesis.__proto__,'speak')}catch(_){}
try{spy(navigator.sendBeacon?Navigator.prototype:{},'sendBeacon',1);spy(IDBFactory.prototype,'open',1);spy((window.AudioContext||{}).prototype||{},'createOscillator');Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{$fx++},readText:async()=>''},configurable:true})}catch(_){}
addEventListener('click',e=>{const l=e.target.closest&&e.target.closest('a[href]');if(l&&!/^#/.test(l.getAttribute('href'))&&!e.defaultPrevented){e.preventDefault();$fx++;$kept++}});
addEventListener('submit',e=>{if(!e.defaultPrevented){e.preventDefault();const t=e.target.getAttribute('action');if(t&&t!='#'){$fx++;$kept++}else window.$lost=1}});
window.$store=()=>{try{return JSON.stringify([{...localStorage},{...sessionStorage},document.cookie])}catch(_){return ''}};
window.$shown=e=>{for(let x=e;x&&x!==document;x=x.parentElement){const c=getComputedStyle(x);if(c.display=='none'||c.visibility=='hidden'||+c.opacity<.05)return false}const r=e.getBoundingClientRect();return r.width>0&&r.height>0};
window.$words=()=>{const o=[];const w=document.createTreeWalker(document.body,4);while(w.nextNode()){const p=w.currentNode.parentElement,t=w.currentNode.data.trim();if(t&&p&&!/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE|TEXTAREA)$/.test(p.tagName)&&$shown(p))o.push(t)}
const n=performance.now();return o.join(' ')+' '+[...new Set($drawn.filter(d=>n-d[0]<400).map(d=>d[1]))].join(' ')};
window.$pix=()=>[...document.querySelectorAll('canvas')].map(c=>{try{return c.toDataURL()}catch(_){return ''}}).join('|');
window.$see=()=>$words()+'#'+$pix()+'#'+document.documentElement.outerHTML+'#'+[...document.querySelectorAll('input,select,textarea,details,dialog')].map(e=>[e.value,e.checked,e.open].join()).join(';')+'#'+[...document.body.querySelectorAll('*')].slice(0,1500).map(e=>{const r=e.getBoundingClientRect();return [r.x|0,r.y|0,r.width|0,r.height|0].join()}).join(';');
window.$press=k=>['keydown','keyup'].forEach(t=>(document.activeElement||document.body).dispatchEvent(new KeyboardEvent(t,{key:k,code:k==' '?'Space':k.length==1?'Key'+k.toUpperCase():k,keyCode:{ArrowLeft:37,ArrowUp:38,ArrowRight:39,ArrowDown:40,' ':32,Enter:13}[k]||k.toUpperCase().charCodeAt(0),bubbles:true,cancelable:true})));
window.$name=e=>(e.innerText||e.value||e.getAttribute('aria-label')||e.title||e.placeholder||e.id||e.tagName).trim().replace(/\s+/g,' ').slice(0,28);
window.$start=()=>[...document.querySelectorAll('button,[role=button],a,div,span')].filter(e=>$shown(e)&&e.innerText&&e.innerText.length<30&&/\b(start|play|begin|new game|restart|try again|tap|click)\b/i.test(e.innerText)).sort((a,b)=>(a.tagName!='BUTTON')-(b.tagName!='BUTTON'))[0];
window.$put=(e,v)=>{e.focus();const p=Object.getOwnPropertyDescriptor(Object.getPrototypeOf(e),'value');p&&p.set?p.set.call(e,v):e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}))};
window.$sample=e=>{const n=(e.type+' '+e.name+' '+e.id+' '+e.placeholder).toLowerCase();if(e.type=='date')return '2027-01-15';if(e.type=='time')return '10:30';if(e.type=='datetime-local')return '2027-01-15T10:30';if(e.type=='month')return '2027-01';if(e.type=='color')return '#336699';
if(/mail/.test(n))return 'ama@example.com';if(/phone|tel|whatsapp/.test(n))return '0244000000';if(e.type=='url')return 'https://example.com';if(e.type=='number'||e.type=='range'||/amount|price|qty|quantity|number|bill|tip|weight|height|age/.test(n)){const a=+e.min||0,b=e.max===''?NaN:+e.max,v=12;return String(v<a?a:v>b?b:v)}return 'Ama Test'};
window.$fields=r=>[...r.querySelectorAll('input,textarea,select')].filter(e=>$shown(e)&&!e.disabled&&!e.readOnly&&!/hidden|submit|button|file|image|reset/.test(e.type));
window.$fillAll=(r,v)=>{for(const e of $fields(r)){if(e.tagName=='SELECT'){if(e.options.length>1){e.selectedIndex=e.options.length-1;e.dispatchEvent(new Event('change',{bubbles:true}))}}else if(/checkbox|radio/.test(e.type)){if(!e.checked)e.click()}else $put(e,v&&/^(text|search|textarea|)$/.test(e.type)?v:$sample(e))}};
window.$go=r=>r.querySelector('button[type=submit],input[type=submit]')||[...r.querySelectorAll('button')].filter($shown).pop()}"""

OK_WORDS = r"/\b(thank you|thanks|was sent|been sent|message sent|success(ful(ly)?)?|confirmed|booked|received|we('|’)ll be in touch|order placed|subscribed|signed up)\b/i"

PRESS = r"""const idle=$see();await wait(260);const alive=$see()!==idle,look=()=>alive?$words():$see();
const list=()=>[...document.querySelectorAll('button,[role=button],[role=tab],input[type=submit],input[type=button],summary,a[href="#"],a[href=""],a:not([href])[class]')].filter(e=>$shown(e)&&!e.disabled&&$name(e)).slice(0,24);
const all=list();if(!all.length)return 'no buttons';const did=new Set(),tried=new Map();
for(let pass=0;pass<2;pass++)for(const b of pass?[...all,...list()]:all){if(pass&&!did.has(b)&&$fields(document.body).length){$fillAll(document.body);for(const r of document.forms){const g=$go(r);if(g&&g!==b){g.click();await wait(60)}}}if(!b.isConnected||!$shown(b)||b.disabled||did.has(b))continue;tried.set(b,$name(b));const q=look(),f=$fx;b.click();await wait(130);if(look()!==q||$fx!==f)did.add(b)}
for(const [b] of tried){if(did.has(b)||!b.isConnected||!$shown(b))continue;for(const o of [...did].slice(0,6)){if(!o.isConnected||!$shown(o))continue;o.click();await wait(60);if(!$shown(b)||b.disabled)continue;const q=look(),f=$fx;b.click();await wait(100);if(look()!==q||$fx!==f){did.add(b);break}}}
const dead=[...tried].filter(([b])=>!did.has(b)&&b.isConnected&&$shown(b)&&!b.closest('form')&&b.getAttribute('aria-selected')!='true'&&b.getAttribute('aria-current')==null);const names=[...new Set(dead.map(d=>'"'+d[1]+'"'))].join(', ');
const sure=dead.filter(([b])=>!/\b(clear|reset|undo|redo|delete|remove|stop|cancel|pause|close|prev|previous|back|home)\b/i.test($name(b))).filter(([b])=>b.tagName!='A'||/btn|button|cta/i.test(b.className)||/\b(book|buy|order|sign|start|contact|call|send|get|shop|download|learn|add|save|play)\b/i.test($name(b)));
if(!dead.length)return tried.size+' pressed, all react';if(sure.length&&!alive)throw Error('pressing these does nothing at all: '+names);return 'WARN '+tried.size+' pressed; nothing visible happened for '+names"""

FORMS = r"""const out=[];const roots=[...document.querySelectorAll('form')].filter($shown).slice(0,4);if(!roots.length&&$fields(document.body).length)roots.push(document.body);if(!roots.length)return 'no forms';
for(const r of roots){const contact=[...r.querySelectorAll('input,textarea')].some(e=>/mail|tel|phone|name|message|address/i.test(e.type+e.name+e.id+e.placeholder)),press=async()=>{const b=$go(r);if(b)b.click();else if(r.requestSubmit)try{r.requestSubmit()}catch(_){}await wait(500)};
const before=$words(),was=$words().match(OKW);if(r.tagName=='FORM'){const k0=$fx;await press();if(!was&&OKW.test($words())&&$fields(r).some(e=>/^(text|email|tel|textarea)$/.test(e.type)))throw Error('sent with every field empty, it still says: '+$words().match(OKW)[0]);out.push($words()!==before||$fx!==k0||!r.checkValidity()?'empty: it asks for what is missing or stays put':'empty: nothing happens')}
if(!r.isConnected)continue;$fillAll(r);const a=$see(),k=$kept,f=$fx,s0=$store();window.$lost=0;await press();const w=$words(),ok=OKW.test(w)&&!was;
if(ok&&(contact||/\b(sent|received|booked|submitted|subscribed|signed up)\b/i.test(w))&&$kept===k&&$store()===s0)throw Error('it says "'+w.match(OKW)[0]+'", but what was typed was not sent, saved or passed on anywhere');
if($lost)throw Error('pressing '+($go(r)?'"'+$name($go(r))+'"':'Enter')+' throws away what was typed: the form has nowhere to send it');
if($see()===a&&$fx===f&&($go(r)||r.tagName=='FORM'))throw Error('filled in and pressed, the form does nothing');out.push('filled in: '+($fx>f?'it does its job':'the page reacts'))}return out.join('; ')""".replace("OKW", OK_WORDS)

ROUGH = r"""window.$ran=0;const long='W'.repeat(140)+' <img src=x onerror="window.$ran=1"> \'"& 😀';for(const r of [document.body]){$fillAll(r,long);for(const b of [...r.querySelectorAll('button,input[type=submit]')].filter($shown).slice(0,6)){b.click();b.click();await wait(40)}}
for(const e of $fields(document.body).filter(e=>e.type=='number'))$put(e,'-1');for(const b of [...document.querySelectorAll('button,input[type=submit]')].filter($shown).slice(0,6)){b.click();await wait(40);if(/\b(NaN|undefined|Infinity)\b/.test($words()))break}for(const k of ['Enter','Escape',' ','ArrowDown'])$press(k);await wait(400);
if(!$words().trim()&&!document.querySelector('canvas,img,svg,input'))throw Error('after quick double presses and odd text the page is blank');if(/\b(NaN|undefined|\[object Object\]|Infinity)\b/.test($words()))throw Error('after odd input it shows: '+$words().match(/.{0,30}\b(NaN|undefined|\[object Object\]|Infinity)\b.{0,20}/)[0]);
if($ran)return 'WARN text typed into the page is run as code (use textContent, not innerHTML)';return 'it survives'"""

LINKS = r"""const bad=[...document.querySelectorAll('a[href^="#"]')].filter(a=>a.getAttribute('href').length>1&&!document.getElementById(decodeURIComponent(a.getAttribute('href').slice(1)))&&!document.getElementsByName(a.getAttribute('href').slice(1)).length&&$shown(a)).map(a=>'"'+$name(a)+'" to '+a.getAttribute('href'));
const imgs=[...document.images].filter(i=>i.complete&&!i.naturalWidth&&i.getAttribute('src')).map(i=>i.getAttribute('src').slice(0,60));const t=$words(),ph=t.match(/lorem ipsum|your (text|company|name|logo) here|\bTODO\b|\bxxx+\b|\[[A-Z][A-Za-z ]{2,24}\]|coming soon/i);
if(/lorem ipsum/i.test(t))throw Error('it still has Lorem ipsum text');const o=[];if(bad.length)throw Error('links to places that are not on the page: '+bad.slice(0,5).join(', '));if(imgs.length)o.push('pictures that do not load: '+imgs.slice(0,5).join(', '));if(ph)o.push('placeholder text: '+ph[0]);return o.length?'WARN '+o.join('; '):'links and pictures are fine'"""


def is_game(html):
    """A game says so in its title, a heading or its file, or has at least two things only games have. "Log level" isn't one."""
    head = " ".join(re.findall(r"(?is)<(?:title|h1)[^>]*>(.*?)</(?:title|h1)>", html))
    if re.search(r"(?i)\b(?:logs?|dashboard|tracker|report|viewer|planner|monitor)\b", head) and not re.search(r"(?i)\bgame\b", head):
        return False
    signs = {"game": r"\bgames?\b", "over": r"game\s*-?over", "score": r"\b(?:high\s*-?)?scores?\b", "player": r"\bplayer\b", "lives": r"\blives\b", "kind": r"\b(?:snake|tetris|pong|breakout|invaders)\b"}
    return bool(re.search(r"(?i)\b(?:game|snake|tetris|pong|breakout|invaders)\b", head)) or sum(bool(re.search(p, html, re.I)) for p in signs.values()) >= 2


def steps(html):
    """The tests for this page. A game gets played; any other page gets every button pressed and its forms filled in."""
    keys = bool(re.search(r"key(down|up|press)", html))
    game = is_game(html) and (keys or "<canvas" in html.lower())
    ready = {"name": "get ready", "js": SEE + ";return true"}
    out = [ready,
           {"name": "the page shows something", "js": "await wait(1200);const w=$words().trim(),c=[...document.querySelectorAll('canvas')].some(c=>{const x=c.getContext('2d');if(!x||!c.width)return !!c.width;"
            "const d=x.getImageData(0,0,c.width,c.height).data;for(let i=4;i<d.length;i+=4)if(Math.abs(d[i]-d[0])+Math.abs(d[i+1]-d[1])+Math.abs(d[i+2]-d[2])>24)return true;return false});"
            "if(!w&&!c&&!document.querySelector('img,svg,video,input'))throw Error('the page is blank');return w.slice(0,160)||'a picture, no words'"},
           {"name": "links, pictures and placeholders", "js": LINKS}]
    if game:
        out += [{"name": "the game isn't over before anyone plays", "js": f"await wait(1500);if({OVER}.test($words()))throw Error('after 3 seconds with nobody touching it, it already says: '+$words().slice(0,120));return true"},
                {"name": "Start and the controls do something",
                 "js": "const a=$see(),b=$start();if(b){b.click();}else{$press('Enter');$press(' ')}await wait(350);const c=$see();let moved=c!==a;"
                 "for(const k of ['ArrowRight','ArrowUp','ArrowLeft','d','w']){const q=$see();$press(k);await wait(160);if($see()!==q)moved=true}"
                 "if(!moved)throw Error('pressing '+(b?'\"'+b.innerText.trim()+'\"':'Enter')+' and the arrow keys changes nothing on the screen');return (b?'pressed \"'+b.innerText.trim()+'\", ':'')+'the screen reacts'"},
                {"name": "a round lasts longer than a moment", "js": "const over=()=>" + OVER + ".test($words());if(!over())await wait(700);if(over()){const b=$start();if(b)b.click();else{$press('Enter');$press(' ')}await wait(700)}"
                 f"if({OVER}.test($words()))throw Error('it is over within a second of starting');return true"},
                {"name": "what the screen says while playing", "js": "return $words().slice(0,200)||'(no words)'"},
                {"name": "losing and playing again", "js": "let t=0,still=0,was=$pix()+$words();while(t<14000&&!" + OVER + ".test($words())){await wait(250);t+=250;if(t%1000==0)$press(['ArrowRight','ArrowDown','ArrowLeft','ArrowUp'][t/1000%4]);const n=$pix()+$words();still=n===was?still+250:0;was=n;"
                 "if(still>=5000)throw Error('the game freezes: for 5 seconds nothing moves, the arrow keys do nothing, and nothing says that it is over or how to go on')}"
                 "if(!" + OVER + ".test($words()))return 'WARN nobody lost in 14 seconds, so the ending was not seen';const end=$words().slice(0,90),b=$start();await wait(300);if(b)b.click();else{$press('Enter');$press(' ');$press('r')}await wait(500);"
                 "if(" + OVER + ".test($words()))throw Error('after losing it cannot be played again; the screen still says: '+$words().slice(0,90));return 'it ends with \"'+end+'\" and starts again'"},
                {"name": "playing it on a phone", "js": "return " + ("'touch works'" if re.search(r"touch(start|end|move)|pointer(down|up|move)|onclick|addEventListener\(\s*['\"]click", html) else "'WARN it can only be played with a keyboard'")},
                {"name": "quick presses", "js": "for(let i=0;i<40;i++){$press(['ArrowLeft','ArrowUp','ArrowRight','ArrowDown',' ','p'][i%6]);if(i%10==0){const b=$start();b&&b.click()}await wait(15)}await wait(300);if(/\\bNaN\\b|undefined/.test($words()))throw Error('it shows '+$words().match(/.{0,20}(NaN|undefined).{0,10}/)[0]);return 'it survives'"}]
    else:
        out += [{"name": "every button", "js": PRESS}, {"name": "forms", "reload": True, "js": SEE + ";" + FORMS}, {"name": "odd text and quick double presses", "reload": True, "js": SEE + ";" + ROUGH}]
    return out + [{"name": "opening it again", "reload": True, "js": SEE + ";await wait(500);if(!$words().trim()&&!document.querySelector('canvas,img,svg,input'))throw Error('after a reload the page is blank');return 'still fine'"}]


def browser():
    pf = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    known = [f"{x}/{y}" for x in pf if x for y in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    return next((x for x in known if os.path.isfile(x)), None) or shutil.which("google-chrome") or shutil.which("chromium")


def page(path, extra=(), timeout=115, own=()):
    """(report, [what is broken]). An empty report means it couldn't be tested here. own: [{name, js}], the critic's own tests for
    this job. They are reported apart, because a test can be wrong too."""
    node, chrome = shutil.which("node"), browser()
    if not node or not chrome:
        return "", []
    html = Path(path).read_text(encoding="utf-8", errors="replace")
    todo = steps(html)
    game = any("game" in x["name"] for x in todo)
    todo[-1:-1] = [{"name": f"critic's test: {x['name'][:90]}", "reload": True, "js": SEE + ";" + x["js"]} for x in own]
    with tempfile.TemporaryDirectory(prefix="aris-prove-", ignore_cleanup_errors=True) as d:
        job = Path(d) / f"{uuid.uuid4().hex[:6]}.json"
        job.write_text(json.dumps({"url": Path(path).resolve().as_uri(), "steps": todo, "browser": chrome, "args": list(extra), "game": game,
                                   "wide": str(Path(d) / "wide.png"), "phone": str(Path(d) / "phone.png")}), "utf-8")
        try:
            r = subprocess.run([node, str(ROOT / "page.js"), str(job)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, creationflags=NOWIN)
        except (subprocess.TimeoutExpired, OSError):
            return "", []
    code = re.sub(r"//[^\n]*|/\*.*?\*/|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", " ", "\n".join(re.findall(r"(?is)<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html)), flags=re.S)
    lost = [f for f in ("max", "min", "floor", "ceil", "round", "abs", "random", "sqrt", "pow", "sin", "cos") if re.search(rf"(?<![\w.$]){f}\(", code)
            and not re.search(rf"function\s+{f}\b|\b(?:const|let|var)\b[^;]*\b{f}\b|\b{f}\s*(?:=[^=]|:)|\b{f}\(\w*\)\s*\{{", code)]  # crashes only when that line is reached
    lines = [x for x in r.stdout.decode("utf-8", "replace").splitlines() if x.strip() and "get ready" not in x and not x.startswith("Screenshots:")]
    if any("did not start" in x or "took over 1" in x for x in lines):
        return "", []  # the test itself failed, which says nothing about the page
    bad = [re.sub(r"^FAIL\s+", "", x) for x in lines if x.startswith("FAIL") and not re.search(r"(Wide screen|Phone width) layout|critic's test:", x)]
    if lost:
        bad.append("the code calls " + ", ".join(f"{f}(...)" for f in lost) + ", which doesn't exist: it must be Math." + ", Math.".join(lost) + ". The page crashes when it gets there")
        lines.append("FAIL  " + bad[-1])
    return "\n".join(lines), bad


def code(path):
    """Can this code run at all? Checked without running it."""
    text = path.read_text(encoding="utf-8", errors="replace")
    try:
        if path.suffix == ".py":
            compile(text, path.name, "exec")
        elif path.suffix == ".json":
            json.loads(text)
        elif path.suffix in (".js", ".mjs") and shutil.which("node"):
            r = subprocess.run([shutil.which("node"), "--check", str(path)], capture_output=True, text=True, timeout=20, creationflags=NOWIN)
            if r.returncode:
                return next((x for x in r.stderr.splitlines() if "Error" in x), "it has a syntax error")
    except (SyntaxError, ValueError) as e:
        return f"{type(e).__name__}: {e}"
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


RISKY = {"subprocess", "socket", "shutil", "ctypes", "winreg", "requests", "urllib", "http", "ftplib", "smtplib", "webbrowser", "pyautogui", "pynput", "multiprocessing", "asyncio", "tkinter", "pygame", "signal"}
CALLS = {"system", "popen", "remove", "unlink", "rmdir", "rmtree", "rename", "replace_file", "startfile", "kill", "exec", "eval", "__import__", "compile", "write_text", "write_bytes", "mkdir", "makedirs", "chmod"}


def functions(path):
    """["split_bill(total_cents, people)", ...]: what can be called in a Python file, or [] when running it isn't safe or useful."""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
    except (SyntaxError, ValueError, OSError):
        return []
    for n in ast.walk(tree):
        names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) else []
        if any(x.split(".")[0] in RISKY for x in names):
            return []
        if isinstance(n, ast.Call):
            f = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if f in CALLS or f == "input" or f == "open" and any(isinstance(x, ast.Constant) and re.fullmatch(r"[rbt]*[wax+][wrabxt+]*", str(x.value)) for x in n.args[1:] + [k.value for k in n.keywords]):
                return []
    return [f"{n.name}({ast.unparse(n.args)})" for n in tree.body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]


RUN = r"""import json,sys,math,types
job=json.load(open(sys.argv[1],encoding='utf-8'));m=types.ModuleType('made');out=[]
def same(a,b):
    if isinstance(a,float) or isinstance(b,float):
        try: return math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-9)
        except TypeError: return False
    if type(a) in (list,tuple) and type(b) in (list,tuple): return type(a)==type(b) and len(a)==len(b) and all(map(same,a,b))
    return a==b
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()):
    exec(compile(job['code'],'made.py','exec'),m.__dict__)
    for t in job['tests']:
        want=str(t['expect']).strip()
        try: got=eval(t['call'],m.__dict__); r=repr(got); ok=False
        except Exception as e: got=e; r=type(e).__name__+': '+str(e); ok=want.startswith('raises') and (want[6:].strip() in ('',type(e).__name__) or any(c.__name__==want[6:].strip() for c in type(e).__mro__))
        else:
            if want.startswith('raises'): ok=False
            else:
                try: ok=same(got,eval(want,m.__dict__))
                except Exception: ok=r==want
        out.append([bool(ok),r[:200]])
print(json.dumps(out))"""


def run_python(path, tests):
    """Runs calls such as split_bill(1000, 3) against a worker's file, in a separate process and an empty folder.
    tests: [{call, expect}], expect being Python or "raises ValueError". Returns (lines, how many failed)."""
    tests = [t for t in tests if t.get("call") and len(t["call"]) < 600 and not re.search(r"__|\b(open|exec|eval|import|globals|getattr)\b", t["call"] + str(t.get("expect", "")))][:12]
    if not tests or not functions(path):
        return [], 0
    with tempfile.TemporaryDirectory(prefix="aris-prove-", ignore_cleanup_errors=True) as d:
        job = Path(d) / "job.json"
        job.write_text(json.dumps({"code": Path(path).read_text(encoding="utf-8", errors="replace"), "tests": tests}), "utf-8")
        (Path(d) / "run.py").write_text(RUN, "utf-8")
        try:
            r = subprocess.run([sys.executable, "-I", "-X", "utf8", str(Path(d) / "run.py"), str(job)], cwd=d, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", timeout=15, creationflags=NOWIN)
        except subprocess.TimeoutExpired:
            return ["FAIL  it was still running after 15 seconds"], 1
        except OSError:
            return [], 0
    try:
        got = json.loads(r.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return ["FAIL  the file stops as soon as it is loaded: " + ((r.stderr.strip().splitlines() or ["no reason given"])[-1])[:300]], 1
    return [f"{'PASS' if ok else 'FAIL'}  {t['call']} gave {seen}" + ("" if ok else f", expected {t['expect']}") + (f"  ({t['name']})" if t.get("name") else "") for t, (ok, seen) in zip(tests, got)], sum(not ok for ok, _ in got)


def _num(x):
    return x.replace(",", "").rstrip(".").lstrip("0") or "0"


def words(task, result, known=""):
    """What can be measured in a written result, so the critic doesn't have to guess: length, numbers and links that nobody gave it,
    placeholders, and the times in a schedule."""
    text, src = str(result), f"{task}\n{known}"
    plain = re.sub(r"```.*?```", " ", text, flags=re.S)
    out = [f"{len(plain.split())} words, {len(plain)} characters, {len([x for x in plain.splitlines() if x.strip()])} lines"]
    num = r"(?<![\w.])\d[\d,]*(?:\.\d+)?"
    given = {_num(x) for x in re.findall(num, src)}
    new = [x for x in dict.fromkeys(re.findall(num + "%?", re.sub(r"\d{1,2}[:.]\d\d|(?m:^\s*\d+[.)])|\[\d+\]", " ", plain))) if _num(x.rstrip("%")) not in given and len(_num(x.rstrip("%"))) > 0]
    if new:
        out.append("numbers that are not in the task (worked out correctly, or invented?): " + ", ".join(new[:14]))
    links = [x for x in dict.fromkeys(re.findall(r"https?://[^\s)\"'>]+", plain)) if x.rstrip(".,") not in src]
    if links:
        out.append("links that are not in the task: " + ", ".join(links[:6]))
    if re.search(r"\[(?:your|insert|name|company|date|link|phone)[^\]]*\]|lorem ipsum|\bTODO\b|\bTBD\b", plain, re.I):
        out.append("it has a placeholder: " + re.search(r"\[(?:your|insert|name|company|date|link|phone)[^\]]*\]|lorem ipsum|\bTODO\b|\bTBD\b", plain, re.I)[0])
    if len(re.findall(r"(?:^|\s)#\w+", plain)):
        out.append(f"{len(re.findall(r'(?:^|\s)#[A-Za-z]\w*', plain))} hashtags")
    slots = [(int(a) * 60 + int(b), int(c) * 60 + int(d)) for a, b, c, d in re.findall(r"(\d{1,2})[:.](\d\d)\s*(?:am|pm)?\s*(?:to|until|till|-|–|—)\s*(\d{1,2})[:.](\d\d)", plain)]
    if len(slots) > 1:
        t = lambda m: f"{m // 60}:{m % 60:02d}"
        clash = [f"{t(a[0])}-{t(a[1])} and {t(b[0])}-{t(b[1])}" for i, a in enumerate(slots) for b in slots[i + 1:] if a[0] < b[1] and b[0] < a[1]]
        out.append("times: " + ", ".join(f"{t(a)}-{t(b)} ({(b - a) % 1440} min)" for a, b in slots[:14]) + (". These OVERLAP: " + "; ".join(clash[:4]) if clash else ""))
    return "- " + "\n- ".join(out)


def files(paths, room=16000, args=(), own=None):
    """What is in the files a worker made, and what is broken in them. own(path) gives the critic's own tests for a file."""
    out, broken, each = [], [], max(1500, room // max(1, len(paths)))
    for p in paths:
        if not p.is_file():
            broken.append(f"{p.name} doesn't exist")
            continue
        ext, size = p.suffix.lower(), p.stat().st_size
        if not size:
            broken.append(f"{p.name} is empty")
            continue
        if ext in (".html", ".htm"):
            report, bad = page(p, args, own=own(p) if own else ())
            out.append(f"BROWSER TEST OF {p.name} (ARIS opened it, used it like a person and tried to break it):\n{report or 'could not be run on this PC'}")
            broken += [f"{p.name}: {x}" for x in bad]
        elif ext in (".py", ".js", ".mjs", ".json"):
            bad = code(p)
            if bad:
                broken.append(f"{p.name}: {bad}")
            elif ext == ".py" and own:
                lines, _ = run_python(p, own(p))
                if lines:
                    out.append(f"THE CRITIC'S OWN TESTS OF {p.name} (really run; an expected value can be wrong, so check it by hand):\n" + "\n".join(lines))
        if ext in (".html", ".htm", ".py", ".js", ".mjs", ".css", ".json", ".md", ".txt", ".csv", ".svg", ".xml", ".srt"):
            text = p.read_text(encoding="utf-8", errors="replace")
            if re.search(r"(?i)\b(your code here|rest of (the )?code|code goes here|implement (this|me) later)\b", text):
                broken.append(f"{p.name} still has a placeholder instead of the real thing")
            out.append(f"CONTENT OF {p.name} ({size} bytes):\n" + (text if len(text) <= each else text[:each * 2 // 3] + "\n...[middle left out]...\n" + text[-each // 3:]))
    return "\n\n".join(out), broken


if __name__ == "__main__":
    for f in sys.argv[1:]:
        report, bad = page(f)
        print(f"{f}\n{report}\n-> {'BROKEN: ' + '; '.join(bad) if bad else 'works'}\n")
