/* Liquid glass for any web page: Apple-style panes rendered on the GPU (WebGL 1, no libraries).
 *
 * One full-screen canvas sits BEHIND the page. It draws a backdrop picture and, for every
 * element marked [data-glass], a fine flat pane of glass in the same place: frosted right to
 * the edge, a 3-5 px chiselled rim that bends light from just outside, a faint rainbow just
 * inside the rim, a hairline of light on the light-facing edge, calmer colour than the
 * backdrop, and almost no shadow. The light leans slightly toward the pointer.
 *
 *   <div data-glass>                 a panel
 *   <button data-glass="accent">     a tinted glass button (the accent colour)
 *   <div data-glass="modal">         a sheet on top: everything drawn before it is dimmed
 *
 * The element itself stays transparent; the canvas paints the glass under it. Its CSS
 * border-radius becomes the pane's corner radius. Up to 24 visible panes.
 *
 *   <div data-glass data-glass-rainbow="3">   one pane with its own rainbow strength
 *
 *   LiquidGlass.init({ backdrop: "aurora" | "<image url>" | null, accent: "#A08CFF", rainbow: 1 })
 *     rainbow: 1 = the editor's faint rim rainbow (default); 3 = closer to the reference picture,
 *     used sparingly: a wider orange/blue band only where an edge crosses clear contrast, never
 *     on the top edge, mostly along the bottom. The rim stays 3-5 px at every strength. Range 0-4.
 *   LiquidGlass.setBackdrop(url)   LiquidGlass.setAccent(hex)   LiquidGlass.setRainbow(k)   LiquidGlass.setFrost(px)
 *   LiquidGlass.redraw()
 *
 * Without WebGL the page gets class "lg-no-gl" and liquid-glass.css falls back to CSS blur.
 * Tuned by eye against a real Apple reference (see the skill's references/design.md);
 * change the shader constants only with a side-by-side comparison.
 */
(() => {
  const MAX = 24;
  const VERT = "attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}";
  const FRAG = `
precision highp float;
uniform sampler2D uSharp,uBlur;
uniform vec2 uRes; uniform float uDpr; uniform int uN;
uniform vec4 uR[${MAX}]; uniform vec4 uP[${MAX}]; uniform vec2 uL; uniform vec3 uAccent; uniform vec4 uTint;
float sdRR(vec2 p, vec2 b, float r){ vec2 q=abs(p)-b+r; return length(max(q,0.))+min(max(q.x,q.y),0.)-r; }
vec3 tap(sampler2D t, vec2 qr, vec2 qg, vec2 qb){ return vec3(texture2D(t,qr).r, texture2D(t,qg).g, texture2D(t,qb).b); }
void main(){
  vec2 res = uRes/uDpr;
  vec2 p = vec2(gl_FragCoord.x, uRes.y-gl_FragCoord.y)/uDpr;
  vec3 col = texture2D(uSharp, p/res).rgb;
  float sh = 0.;
  for(int i=0;i<${MAX};i++){ if(i>=uN) break;              // a barely-there soft shadow
    if(uP[i].y>1.5) continue;
    vec4 R=uR[i]; vec2 hs=R.zw*.5; vec2 c=R.xy+hs;
    float s=sdRR(p-c-vec2(0.,6.), hs, uP[i].x);
    sh=max(sh,(1.-smoothstep(-12.,26.,s))*(uP[i].y>.5?.04:.06)); }
  col *= 1.-sh;
  for(int i=0;i<${MAX};i++){ if(i>=uN) break;
    vec4 R=uR[i]; float r=uP[i].x; float kind=uP[i].y; float k=max(uP[i].z,0.);   // k: rainbow strength, 1 = the editor's
    bool accent = kind>.5 && kind<1.5;
    vec2 hs=R.zw*.5; vec2 c=R.xy+hs; vec2 lp=p-c;
    if(kind>1.5){                                          // a sheet on top: dim what is behind
      col *= .58;
      float so=sdRR(lp-vec2(0.,12.),hs,r); col *= 1.-(1.-smoothstep(-20.,50.,so))*.25;
    }
    float s=sdRR(lp,hs,r);
    if(s>1.5) continue;
    float cov=clamp(.5-s*uDpr,0.,1.);                      // anti-aliased at device pixels
    vec2 g=vec2(sdRR(lp+vec2(1.,0.),hs,r)-sdRR(lp-vec2(1.,0.),hs,r), sdRR(lp+vec2(0.,1.),hs,r)-sdRR(lp-vec2(0.,1.),hs,r));
    vec2 n=g/max(length(g),1e-4);
    float mh = min(hs.x,hs.y);
    float bez = accent ? min(mh*.3, 3.) : clamp(mh*.03, 3., 5.);   // the rim: 3-5 px, keep it fine
    float d=max(-s,0.); float u=1.-clamp(d/bez,0.,1.);
    float bend = u*u*u;                                    // cubic: the bend sits in the last pixels
    float zoom = accent ? 1. : 1.015;
    vec2 base = c + lp/zoom;
    vec2 refr = n*bend*bez*1.4;
    // A faint rainbow band just inside the rim: colour only, no bend (the editor's, k = 1).
    float rbEnd = accent ? 4. : bez*2.2;
    float rb = smoothstep(.3, rbEnd*.25, d)*(1.-smoothstep(rbEnd*.5, rbEnd, d));
    // A stronger rainbow (k > 1) shows only in places, as on the reference card: where the edge
    // crosses a clear light-against-dark line (its shoreline), never along the top edge, some
    // on the sides, most along the bottom. Everywhere else the edge stays as at k = 1, so it is
    // used sparingly and never reads as an outline.
    float kx = accent ? 0. : max(k-1.,0.);
    float gate = 0., rbS = 0., rbEndS = rbEnd;
    if(kx > 0.){
      rbEndS = min(rbEnd*(1.+.9*kx), max(mh*.4, rbEnd));  // wider, but capsule bars stay mostly clear
      vec3 W = vec3(.299,.587,.114);
      float con = abs(dot(texture2D(uBlur,(base+n*rbEndS)/res).rgb,W) - dot(texture2D(uBlur,(base-n*rbEndS)/res).rgb,W));
      float side = smoothstep(-.6, .6, n.y);               // top 0, sides half, bottom 1
      gate = smoothstep(.035, .11, con)*side;
      rbS = smoothstep(.3, rbEndS*.25, d)*(1.-smoothstep(rbEndS*.5, rbEndS, d));
      rb = mix(rb, rbS, gate);
    }
    vec2 sep = n*rb*(accent ? 1. : 3.)*(1. + kx*gate);
    vec2 qr=(base+refr+sep)/res, qg=(base+refr)/res, qb=(base+refr-sep)/res;
    vec3 sharp=tap(uSharp,qr,qg,qb), soft=tap(uBlur,qr,qg,qb);
    // Frosted to the edge, no ghost image; where the rainbow shows, a trace of the scene's
    // detail lets the split catch the contrast (more reads as a sharp ghost strip).
    float fm = accent ? .9 : 1. - min(.04*kx, .1)*rb*gate;
    vec3 gc = mix(sharp, soft, fm);
    if(gate > 0.){
      // The reference's spectrum: orange toward the edge, blue on the inner side of the band.
      float tb = clamp(d/max(rbEndS,1.), 0., 1.);
      vec3 spec = mix(vec3(1.3,.86,.55), vec3(.62,.86,1.38), smoothstep(.15,.75,tb));
      gc *= mix(vec3(1.), spec, clamp(rb*kx*gate*.5, 0., .7));
    }
    gc = gc*.96 + .035;                                    // a slight milky lift
    float l=dot(gc,vec3(.299,.587,.114)); gc=mix(vec3(l),gc,accent ? 1.1 : .86 + rb*.15*(1. + kx*gate));   // calmer colour
    if(accent) gc = mix(gc, uAccent, .78);
    else { float lb=dot(soft,vec3(.299,.587,.114)); gc *= 1.-.3*smoothstep(.45,.9,lb); }  // white text stays legible
    // Tinted panes (ARIS): colour the glass, keeping its own light and dark; strength 0 = clear.
    if(!accent) gc = mix(gc, uTint.rgb*(.1 + dot(gc,vec3(.299,.587,.114))*1.15), uTint.a);
    if(kind>1.5) gc *= .82;
    vec2 Ld = normalize(uL);
    float facing = max(dot(n, Ld), 0.), away = max(dot(n, -Ld), 0.);
    // A hairline of light on the light-facing edge, a fainter one opposite; no outline all round.
    float hair = (1.-smoothstep(0., 1.1, d))*(pow(facing, 4.)*.3 + pow(away, 4.)*.04);
    gc += vec3(hair);
    col = mix(col, gc, cov);
  }
  gl_FragColor = vec4(col,1.);
}`;

  const KIND = { accent: 1, modal: 2 };
  const LIGHT = [-0.55, -0.8];                    // up and to the left
  let canvas, gl, prog, texSharp, texBlur, img = null, mode = "aurora", accent = [0.627, 0.549, 1.0], tint = [1, 1, 1, 0];
  let frost = 9, rainbow = 1, light = LIGHT.slice(), pending = false, ready = false, loc = {};

  // Full device resolution, as in the editor: the owner asked for sharp picture quality, and a
  // lower resolution softens the fine rim. Capped at 3x only to spare very dense screens.
  const dprNow = () => Math.min(devicePixelRatio || 1, 3);
  const hex = (h) => {
    const m = String(h || "").replace("#", "").match(/^([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i);
    return m ? m.slice(1).map((x) => parseInt(x, 16) / 255) : null;
  };

  function shader(type, src) {
    const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }
  function texture(src) {
    const t = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, t);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, src);
    return t;
  }

  // The built-in backdrop when an app has no picture: vivid soft colour fields with a few crisp
  // shapes, because glass needs contrast and edges to bend (a flat dark page makes flat panes).
  function aurora(x, w, h) {
    const s = Math.max(w, h);
    const bg = x.createLinearGradient(0, 0, w, h);
    bg.addColorStop(0, "#2a1a5e"); bg.addColorStop(.5, "#3b1d4f"); bg.addColorStop(1, "#0f3a5c");
    x.fillStyle = bg; x.fillRect(0, 0, w, h);
    const blob = (cx, cy, r, c) => {
      const g = x.createRadialGradient(cx * w, cy * h, 0, cx * w, cy * h, r * s);
      g.addColorStop(0, c); g.addColorStop(.55, c.replace(/[\d.]+\)$/, "0.45)")); g.addColorStop(1, "rgba(0,0,0,0)");
      x.fillStyle = g; x.fillRect(0, 0, w, h);
    };
    blob(.15, .2, .45, "rgba(255,84,150,1)");
    blob(.82, .15, .4, "rgba(255,166,60,1)");
    blob(.65, .8, .5, "rgba(56,118,255,1)");
    blob(.1, .88, .36, "rgba(30,220,185,.95)");
    blob(.45, .42, .3, "rgba(170,110,255,.9)");
    blob(.95, .6, .3, "rgba(255,90,90,.8)");
    x.save(); x.globalCompositeOperation = "lighter";
    x.lineWidth = s * .007; x.strokeStyle = "rgba(255,255,255,.3)";
    for (let i = 0; i < 6; i++) {                   // thin light ribbons: edges for the rim to bend
      x.beginPath();
      const y0 = h * (.15 + i * .14);
      x.moveTo(-w * .1, y0);
      x.bezierCurveTo(w * .3, y0 - h * .25, w * .6, y0 + h * .3, w * 1.1, y0 - h * .05);
      x.stroke();
    }
    x.restore();
  }

  function backdrop(blurPx) {
    const dpr = dprNow(), w = canvas.width, h = canvas.height;
    const c = document.createElement("canvas"); c.width = w; c.height = h;
    const x = c.getContext("2d");
    x.fillStyle = "#121117"; x.fillRect(0, 0, w, h);
    const paint = () => {
      if (img) {
        x.imageSmoothingEnabled = true; x.imageSmoothingQuality = "high";
        // Cover-fit and centred. The frosted copy must line up exactly with the sharp one:
        // an enlarged blurred copy acts as a hidden magnification.
        const k = Math.max(w / img.width, h / img.height);
        const iw = img.width * k, ih = img.height * k;
        x.drawImage(img, (w - iw) / 2, (h - ih) / 2, iw, ih);
      } else if (mode === "aurora") aurora(x, w, h);
    };
    paint();
    if (blurPx && (img || mode === "aurora")) {
      // Blur a copy of the sharp picture drawn over itself, so the soft border at the window
      // edges blends into the picture instead of the dark fill.
      const sharp = document.createElement("canvas"); sharp.width = w; sharp.height = h;
      sharp.getContext("2d").drawImage(c, 0, 0);
      x.filter = `blur(${blurPx * dpr}px)`; x.drawImage(sharp, 0, 0); x.filter = "none";
    }
    return c;
  }

  function visible(el, b) {
    if (!b.width || !b.height) return false;
    if (b.bottom < -40 || b.top > innerHeight + 40 || b.right < -40 || b.left > innerWidth + 40) return false;
    if (el.checkVisibility) return el.checkVisibility({ visibilityProperty: true, opacityProperty: true });
    return el.offsetParent !== null || getComputedStyle(el).position === "fixed";
  }
  function rects() {
    const out = [];
    document.querySelectorAll("[data-glass]").forEach((el) => {
      if (out.length >= MAX) return;
      const b = el.getBoundingClientRect();
      if (!visible(el, b)) return;
      const r = Math.min(parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0, b.width / 2, b.height / 2);
      const own = parseFloat(el.dataset.glassRainbow);   // data-glass-rainbow="2" on one pane
      out.push({ b, r, kind: KIND[el.dataset.glass] || 0, rainbow: Number.isFinite(own) ? Math.max(0, Math.min(4, own)) : rainbow });
    });
    return out;
  }

  function setup() {
    const dpr = dprNow();
    canvas.width = Math.round(innerWidth * dpr); canvas.height = Math.round(innerHeight * dpr);
    gl.viewport(0, 0, canvas.width, canvas.height);
    if (texSharp) { gl.deleteTexture(texSharp); gl.deleteTexture(texBlur); }
    gl.activeTexture(gl.TEXTURE0); texSharp = texture(backdrop(0));
    gl.activeTexture(gl.TEXTURE1); texBlur = texture(backdrop(frost));
    ready = true;
    draw();
  }
  function draw() {
    pending = false;
    if (!ready) return;
    const list = rects();
    const R = new Float32Array(MAX * 4), P = new Float32Array(MAX * 4);
    list.forEach((o, i) => { R.set([o.b.left, o.b.top, o.b.width, o.b.height], i * 4); P.set([o.r, o.kind, o.rainbow, 0], i * 4); });
    gl.useProgram(prog);
    gl.uniform1i(loc.uSharp, 0); gl.uniform1i(loc.uBlur, 1);
    gl.uniform2f(loc.uRes, canvas.width, canvas.height);
    gl.uniform1f(loc.uDpr, dprNow());
    gl.uniform1i(loc.uN, list.length);
    gl.uniform4fv(loc.uR, R); gl.uniform4fv(loc.uP, P);
    gl.uniform2f(loc.uL, light[0], light[1]);
    gl.uniform3f(loc.uAccent, accent[0], accent[1], accent[2]);
    gl.uniform4f(loc.uTint, tint[0], tint[1], tint[2], tint[3]);
    gl.drawArrays(gl.TRIANGLES, 0, 6);
  }
  function redraw() { if (!pending) { pending = true; requestAnimationFrame(draw); } }

  function fallback(why, url) {
    console.warn("Liquid glass: using the CSS fallback (" + why + ")");
    document.documentElement.classList.add("lg-no-gl");
    if (url && url !== "aurora") document.body.style.backgroundImage = `url("${url}")`;
  }

  window.LiquidGlass = {
    /** opts: canvas (else one is created), backdrop ("aurora" default, an image url, or null
     *  for plain dark), accent (hex, default #A08CFF), frost (blur px, default 9),
     *  followPointer (default true; off when the user prefers reduced motion). */
    init(opts = {}) {
      if (gl || document.documentElement.classList.contains("lg-no-gl")) return this;
      canvas = opts.canvas;
      if (!canvas) {
        canvas = document.createElement("canvas");
        canvas.className = "lg-canvas"; canvas.setAttribute("aria-hidden", "true");
        document.body.prepend(canvas);
      }
      accent = hex(opts.accent) || accent;
      frost = opts.frost != null ? Math.max(0, Math.min(30, +opts.frost)) : frost;
      rainbow = opts.rainbow != null ? Math.max(0, Math.min(4, +opts.rainbow)) : rainbow;
      const url = opts.backdrop === undefined ? "aurora" : opts.backdrop;
      const build = () => {                 // compile the shader and the one full-screen quad
        prog = gl.createProgram();
        gl.attachShader(prog, shader(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, shader(gl.FRAGMENT_SHADER, FRAG));
        gl.linkProgram(prog);
        if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
        gl.useProgram(prog);
        ["uSharp", "uBlur", "uRes", "uDpr", "uN", "uR", "uP", "uL", "uAccent", "uTint"].forEach((n) => { loc[n] = gl.getUniformLocation(prog, n); });
        gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
        gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]), gl.STATIC_DRAW);
        const a = gl.getAttribLocation(prog, "a"); gl.enableVertexAttribArray(a); gl.vertexAttribPointer(a, 2, gl.FLOAT, false, 0, 0);
      };
      try {
        gl = canvas.getContext("webgl", { antialias: false, premultipliedAlpha: false });
        if (!gl) throw new Error("no WebGL");
        build();
      } catch (err) { gl = null; fallback(err.message, url); return this; }

      // The GPU can drop the context (driver reset, sleep): rebuild in place when it comes back.
      canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); ready = false; texSharp = null; });
      canvas.addEventListener("webglcontextrestored", () => { try { build(); setup(); } catch (err) { fallback(err.message, url); } });
      let t; const rebuild = () => { clearTimeout(t); t = setTimeout(setup, 120); };
      addEventListener("resize", rebuild);
      addEventListener("scroll", redraw, { passive: true, capture: true });   // also inner scrollers
      let last = "";                       // panes move without a resize: text wrap, new content, drawers
      setInterval(() => {
        const now = rects().map((o) => [o.b.left, o.b.top, o.b.width, o.b.height, o.kind].map(Math.round).join(",")).join(";");
        if (now !== last) { last = now; redraw(); }
      }, 120);
      if (document.fonts) document.fonts.ready.then(redraw);
      const calm = matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (opts.followPointer !== false && !calm) {
        let target = light.slice(), easing = false;
        const ease = () => {
          light[0] += (target[0] - light[0]) * .08; light[1] += (target[1] - light[1]) * .08;
          draw();
          if (Math.abs(target[0] - light[0]) + Math.abs(target[1] - light[1]) > .002) requestAnimationFrame(ease); else easing = false;
        };
        addEventListener("pointermove", (e) => {
          target = [LIGHT[0] + (e.clientX / innerWidth - .5) * .45, LIGHT[1] + (e.clientY / innerHeight - .5) * .35];
          if (!easing) { easing = true; requestAnimationFrame(ease); }
        });
      }
      setup();
      this.setBackdrop(url);
      return this;
    },
    /** "aurora", an image url (same origin or CORS-enabled), or null for plain dark. */
    setBackdrop(url) {
      if (!gl) { if (url && url !== "aurora") document.body.style.backgroundImage = `url("${url}")`; return; }
      if (!url || url === "aurora") { img = null; mode = url ? "aurora" : "dark"; setup(); return; }
      const next = new Image();
      next.crossOrigin = "anonymous";
      next.onload = () => { img = next; setup(); };
      next.onerror = () => { console.warn("Liquid glass: backdrop failed to load, using aurora"); img = null; mode = "aurora"; setup(); };
      next.src = url;
    },
    setAccent(h) { const c = hex(h); if (c) { accent = c; redraw(); } },
    /** Tint for every plain pane: a hex colour and a strength from 0 (clear) to 1. */
    setTint(h, k) { const c = hex(h); if (c) { tint = [...c, Math.max(0, Math.min(1, +k || 0))]; redraw(); } },
    /** Rainbow strength for every pane without its own data-glass-rainbow: 1 default, 3 stronger. */
    setRainbow(k) { if (Number.isFinite(+k)) { rainbow = Math.max(0, Math.min(4, +k)); redraw(); } },
    /** Frost blur in px (0 = clear glass, 9 = the default, 30 max). Rebuilds the frosted copy. */
    setFrost(px) { if (Number.isFinite(+px)) { frost = Math.max(0, Math.min(30, +px)); if (ready) setup(); } },
    redraw,
  };
})();
