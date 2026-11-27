/* Sukoon hero – a walk along a blossom path beside the sea.
   Plain JavaScript + one <canvas>, no libraries.  app.js calls  SukoonHero.mount(heroElement)  /  SukoonHero.unmount().

   The idea: we imagine a camera walking forward along a path.  Every object (flower bush, lantern, tree,
   overhead branch, petal on the ground) has a distance Z from the camera.  Each frame Z gets smaller, so things grow
   and slide past, and when one is behind us it is moved back to the far end (a loop that never ends).
   A point in the world (X sideways, Z forward) is drawn on screen with simple perspective:
        scale  s = FOCAL / Z        x = vx + X * s        y = horizon + CAMERA_HEIGHT * s
   Layers, back to front:  sky + hills + sea (cached)  ->  sea waves  ->  land: grass, path, sand (cached)
                           ->  ground petals  ->  bushes / trees / lanterns / overhead branches (sorted far to near)
                           ->  branches framing the top corners  ->  falling petals.
   Wind: one number that changes smoothly over time; blossoms and twigs lean with it.
   Everything pauses when the hero is off-screen or the tab is hidden, and shows one still frame for users who
   prefer reduced motion.  If anything throws, the CSS gradient behind the canvas is still there. */
(function () {
  'use strict';

  const HC = 1.6;            // camera height above the ground (metres)
  const ZN = 2.2;            // objects closer than this are moved to the far end
  const CYC = 32;            // length of the loop (metres)
  const SPEED = 0.9;         // walking speed (metres per second)
  const SEA_X = 2.5;         // the shoreline is this far to the right of the path centre
  const HALF_PATH = 1.3;     // half the width of the path (metres)
  // folder of the front end, worked out from where this script was loaded (so img/ files are found from any page)
  const BASE = (() => { try { const s = document.currentScript && document.currentScript.src; return s ? s.replace(/js\/hero\.js.*$/, '') : ''; } catch (e) { return ''; } })();
  let cur = null;
  // true once the gate-reveal video has played in this browser tab (kept in sessionStorage, so coming back to Stays
  // from another page, e.g. Report an issue, shows the sea view straight away instead of replaying the walk)
  let revealPlayed = false;
  try { revealPlayed = sessionStorage.getItem('sk_reveal_seen') === '1'; } catch (e) { /* private mode: play it */ }
  const markRevealPlayed = () => { revealPlayed = true; try { sessionStorage.setItem('sk_reveal_seen', '1'); } catch (e) { /* ignore */ } };

  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const rng = seed => () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296;   // same scene every visit
  const pick = (r, a) => a[Math.floor(r() * a.length)];

  /* ---------- soft round sprites (drawn once, stamped many times) ---------- */
  let SP = null;
  function sprites() {
    if (SP) return SP;
    const mk = (stops) => {
      const c = document.createElement('canvas'); c.width = c.height = 128;
      const g = c.getContext('2d');
      const gr = g.createRadialGradient(54, 50, 6, 64, 64, 64);
      stops.forEach(([o, col]) => gr.addColorStop(o, col));
      g.fillStyle = gr; g.beginPath(); g.arc(64, 64, 64, 0, 6.2832); g.fill();
      return c;
    };
    SP = {
      pink: [mk([[0, '#fff3f7'], [.5, '#fad0df'], [1, 'rgba(247,170,200,0)']]),
             mk([[0, '#ffe6ef'], [.5, '#f6b3cb'], [1, 'rgba(240,140,180,0)']]),
             mk([[0, '#ffd6e4'], [.5, '#ee93b7'], [1, 'rgba(232,120,165,0)']]),
             mk([[0, '#fffafc'], [.5, '#fce2ec'], [1, 'rgba(250,200,220,0)']])],
      green: [mk([[0, '#bcd3ac'], [.6, '#8eae84'], [1, 'rgba(120,150,110,0)']]),
              mk([[0, '#a9c29a'], [.6, '#7f9f78'], [1, 'rgba(110,140,100,0)']])],
      rose: mk([[0, '#cf6591'], [.22, '#e98bb0'], [.55, '#f7bdd1'], [1, 'rgba(247,189,209,0)']]),
      glow: mk([[0, 'rgba(255,214,150,.95)'], [1, 'rgba(255,214,150,0)']])
    };
    return SP;
  }

  /* ---------- the world: made once, with a seeded random generator ---------- */
  function makeWorld() {
    const r = rng(11), S = sprites();
    const world = { bushes: [], trees: [], lanterns: [], arches: [], dust: [] };

    const lanes = [[-1.7, 16], [-2.4, 16], [-3.2, 16], [-4.2, 16], [1.62, 16], [2.12, 16]];   // sideways position, how many per loop
    lanes.forEach(([X, n]) => {
      for (let i = 0; i < n; i++) {
        const size = .55 + r() * .3, puffs = [];
        for (let k = 0; k < 4; k++) puffs.push({ u: (r() - .5) * size * 1.4, v: .12 + r() * .25, sz: .32 + r() * .18, sp: pick(r, S.green), ph: r() * 6.3 });
        for (let k = 0; k < 7; k++) puffs.push({ u: (r() - .5) * size * 1.5, v: .35 + r() * .5, sz: .25 + r() * .2, sp: pick(r, S.pink), ph: r() * 6.3 });
        for (let k = 0; k < 3; k++) puffs.push({ u: (r() - .5) * size * 1.3, v: .3 + r() * .5, sz: .14 + r() * .08, sp: S.rose, ph: r() * 6.3 });
        world.bushes.push({ X: X + (r() - .5) * .5, Z: i * CYC / n + r() * .8, size, puffs });
      }
    });

    [[-6, 4], [-9.5, 4]].forEach(([X, n], lane) => {                                 // big blossom trees on the left
      for (let i = 0; i < n; i++) {
        const puffs = [];
        for (let k = 0; k < 11; k++) puffs.push({ u: (r() - .5) * 3.4, v: 2.7 + r() * 1.8, sz: .9 + r() * .7, sp: pick(r, S.pink), ph: r() * 6.3 });
        world.trees.push({ X: X + (r() - .5) * 1.2, Z: i * CYC / n + lane * 3.5 + r() * 2, puffs });
      }
    });

    [[-1.45, 0], [1.45, 4]].forEach(([X, off]) => {
      for (let i = 0; i < 4; i++) world.lanterns.push({ X, Z: i * CYC / 4 + off });
    });

    for (let i = 0; i < 3; i++) {                                                    // branches arching over the path
      const pts = [];
      for (let u = -8.5; u <= 4.5; u += .7) {
        const t = (u + 8.5) / 13;
        pts.push({ u, sag: .25 * Math.sin(Math.PI * t) + (r() - .5) * .18,
                   puffs: [0, 1].map(() => ({ du: (r() - .5) * .7, dv: (r() - .3) * .5, sz: .5 + r() * .45, sp: pick(r, S.pink), ph: r() * 6.3 })),
                   twig: r() < .55 ? { len: .5 + r() * .7, ph: r() * 6.3, sp: pick(r, S.pink), sz: .22 + r() * .18 } : null });
      }
      world.arches.push({ Z: i * CYC / 3 + 1, Hb: 3.5 + (r() - .5) * .4, pts });
    }

    for (let i = 0; i < 70; i++) world.dust.push({ X: (r() - .5) * 2 * (HALF_PATH - .1), Z: r() * CYC, a: r() * 3, c: pick(r, ['#fbd5e2', '#f7bcd0', '#fde8ef', '#f2a6c1']) });
    world.glints = [];
    for (let i = 0; i < 34; i++) world.glints.push({ a: r(), b: r(), ph: r() * 6.3, sp: .8 + r() * 1.6 });
    return world;
  }

  /* ---------- cached background pictures (rebuilt when the size changes) ---------- */
  function buildCaches(st) {
    const { w, h, dpr } = st, hy = h * .46, vx = w * .56, k = (h - hy) / HC;
    st.hy = hy; st.vx = vx; st.k = k; st.F = k * 2.8;                    // focal length: ground reaches the bottom edge at Z = 2.8
    const mkc = () => { const c = document.createElement('canvas'); c.width = Math.ceil(w * dpr); c.height = Math.ceil(h * dpr); const g = c.getContext('2d'); g.scale(dpr, dpr); return [c, g]; };

    /* sky, sun glow, hills, sea */
    const [bg, g] = mkc();
    let gr = g.createLinearGradient(0, 0, 0, hy);
    gr.addColorStop(0, '#c4aed0'); gr.addColorStop(.45, '#f1cfd8'); gr.addColorStop(.8, '#fbe3d0'); gr.addColorStop(1, '#fde9cf');
    g.fillStyle = gr; g.fillRect(0, 0, w, hy + 1);
    gr = g.createRadialGradient(vx + (w - vx) * .45, hy, 0, vx + (w - vx) * .45, hy, w * .5);
    gr.addColorStop(0, 'rgba(255,236,200,.95)'); gr.addColorStop(1, 'rgba(255,236,200,0)');
    g.fillStyle = gr; g.fillRect(0, 0, w, hy + 1);
    const hill = (pts, color) => {
      g.fillStyle = color; g.beginPath(); g.moveTo(w * pts[0][0], hy);
      pts.forEach(([x, y], i) => { const [nx, ny] = pts[i + 1] || [x + .05, 0]; g.quadraticCurveTo(w * x, hy - h * y, w * (x + nx) / 2, hy - h * (y + ny) / 2); });
      g.lineTo(w * 1.05, hy); g.closePath(); g.fill();
    };
    hill([[.3, .02], [.5, .1], [.72, .05], [.9, .075], [1.05, .02]], 'rgba(184,163,196,.72)');
    hill([[.35, .015], [.58, .05], [.8, .035], [1, .05]], 'rgba(214,196,214,.8)');
    gr = g.createLinearGradient(0, hy, 0, h);
    gr.addColorStop(0, '#dcf1ee'); gr.addColorStop(.25, '#a9ddd8'); gr.addColorStop(.6, '#7ccac9'); gr.addColorStop(1, '#5fb7bd');
    g.fillStyle = gr; g.fillRect(0, hy, w, h - hy);
    st.bg = bg;

    /* land: grass on the left, path in the middle, sand and shoreline on the right */
    const [land, L] = mkc();
    const pl = vx - HALF_PATH * k, pr = vx + HALF_PATH * k, sb = vx + SEA_X * k;
    gr = L.createLinearGradient(0, hy, 0, h); gr.addColorStop(0, '#d9c9c4'); gr.addColorStop(1, '#c4aab0');
    L.fillStyle = gr; L.beginPath(); L.moveTo(0, hy); L.lineTo(vx, hy); L.lineTo(pl, h); L.lineTo(0, h); L.closePath(); L.fill();
    gr = L.createLinearGradient(0, hy, 0, h); gr.addColorStop(0, '#f7eadb'); gr.addColorStop(1, '#ecd7c3');
    L.fillStyle = gr; L.beginPath(); L.moveTo(vx, hy); L.lineTo(sb, h); L.lineTo(pr, h); L.closePath(); L.fill();
    gr = L.createLinearGradient(0, hy, 0, h); gr.addColorStop(0, '#fae9e1'); gr.addColorStop(1, '#f1d2cd');
    L.fillStyle = gr; L.beginPath(); L.moveTo(vx, hy); L.lineTo(pr, h); L.lineTo(pl, h); L.closePath(); L.fill();
    gr = L.createLinearGradient(0, hy - h * .08, 0, hy + h * .1);                          // haze along the horizon
    gr.addColorStop(0, 'rgba(255,240,228,0)'); gr.addColorStop(.5, 'rgba(255,240,228,.55)'); gr.addColorStop(1, 'rgba(255,240,228,0)');
    L.fillStyle = gr; L.fillRect(0, hy - h * .08, w, h * .18);
    st.land = land;
  }

  /* ---------- the animation frame ---------- */
  function draw(st, t) {
    const { ctx, w, h, hy, vx, k, F, world } = st, S = sprites();
    const camZ = t * SPEED;
    const wind = windAt(t);
    const sw = (ph, amp) => (wind * amp + Math.sin(t * 1.5 + ph) * .45 * amp);        // a gentle lean for one blossom
    const zOf = Z => ((Z - camZ - ZN) % CYC + CYC) % CYC + ZN;                      // distance now, looping
    const fade = z => clamp((z - ZN) / 1.2, 0, 1) * clamp((CYC + ZN - z) / 5, 0, 1);
    const stamp = (img, x, y, r, a) => { if (r < .8) return; ctx.globalAlpha = a; ctx.drawImage(img, x - r, y - r, r * 2, r * 2); };

    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(st.bg, 0, 0, w, h);

    /* sea: rows of waves that roll toward us, glints, foam on the shore */
    ctx.save();
    ctx.lineCap = 'round';
    for (let j = 0; j < 16; j++) {
      const z = ((j * 2.6 - t * .5 - camZ) % 41 + 41) % 41 + 3.2;
      const s = F / z, y = hy + HC * s;
      if (y > h + 6) continue;
      const amp = Math.min(.05 * s, 7), a = clamp(.12 + s / (h * .4), 0, .5);
      ctx.strokeStyle = 'rgba(255,255,255,' + a.toFixed(2) + ')';
      ctx.lineWidth = clamp(.035 * s, .8, 5);
      ctx.beginPath();
      for (let x = vx - 40; x <= w + 12; x += 10) {
        const yy = y + Math.sin(x * (.018 + .5 / (z + 6)) + t * 1.4 + j * 1.7) * amp;
        x === vx - 40 ? ctx.moveTo(x, yy) : ctx.lineTo(x, yy);
      }
      ctx.stroke();
    }
    world.glints.forEach(gl => {
      const y = hy + 4 + gl.b * (h - hy) * .75, edge = vx + SEA_X * (y - hy) / HC;
      if (edge > w - 20) return;
      const x = edge + 16 + gl.a * (w - edge - 16);
      const a = Math.max(0, Math.sin(t * gl.sp + gl.ph)) * .8;
      ctx.globalAlpha = a; ctx.fillStyle = '#fff';
      ctx.beginPath(); ctx.ellipse(x, y, 2 + (y - hy) * .012, .9 + (y - hy) * .004, 0, 0, 6.3); ctx.fill();
    });
    ctx.globalAlpha = 1;
    ctx.restore();

    ctx.drawImage(st.land, 0, 0, w, h);

    /* foam where the water meets the sand */
    ctx.save();
    ctx.strokeStyle = 'rgba(255,255,255,' + (.55 + .25 * Math.sin(t * 1.1)).toFixed(2) + ')';
    ctx.lineWidth = 2 + 1.5 * Math.sin(t * 1.1 + 1);
    ctx.setLineDash([22, 16]); ctx.lineDashOffset = -t * 14;
    ctx.beginPath(); ctx.moveTo(vx, hy); ctx.lineTo(vx + SEA_X * k, h); ctx.stroke();
    ctx.restore();

    /* petals lying on the path (they slide toward us as we walk) */
    world.dust.forEach(d => {
      const z = zOf(d.Z), s = F / z, x = vx + d.X * s, y = hy + HC * s;
      if (y > h + 10) return;
      ctx.globalAlpha = fade(z) * .85; ctx.fillStyle = d.c;
      ctx.beginPath(); ctx.ellipse(x, y, .05 * s + .5, .022 * s + .3, d.a, 0, 6.3); ctx.fill();
    });

    /* everything standing up, drawn far to near so near things cover far things */
    const list = [];
    world.bushes.forEach(o => list.push([zOf(o.Z), 0, o]));
    world.trees.forEach(o => list.push([zOf(o.Z), 1, o]));
    world.lanterns.forEach(o => list.push([zOf(o.Z), 2, o]));
    world.arches.forEach(o => list.push([zOf(o.Z), 3, o]));
    list.sort((a, b) => b[0] - a[0]);

    list.forEach(([z, type, o]) => {
      const s = F / z;
      if (type === 0) {                                                             // flower bush
        const a = fade(z) * clamp((z - 3.6) / 1.4, 0, 1), x = vx + o.X * s, y = hy + HC * s;
        if (a <= 0 || x < -o.size * 3 * s || x > w + o.size * 3 * s) return;
        o.puffs.forEach(p => stamp(p.sp, x + (p.u + sw(p.ph, .035)) * s, y - p.v * s, p.sz * s, a));
      } else if (type === 1) {                                                      // tree
        const a = fade(z) * clamp((z - 3) / 1.5, 0, 1), x = vx + o.X * s, y = hy + HC * s;
        if (a <= 0 || x < -4 * s || x > w + 4 * s) return;
        ctx.globalAlpha = a; ctx.strokeStyle = '#6b4a4c'; ctx.lineCap = 'round';
        ctx.lineWidth = Math.max(1, .24 * s); ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + sw(0, .06) * s, y - 3 * s); ctx.stroke();
        ctx.lineWidth = Math.max(1, .1 * s);
        [[-1.1, 3.9], [1, 4.1]].forEach(([du, dv]) => { ctx.beginPath(); ctx.moveTo(x, y - 2.4 * s); ctx.lineTo(x + du * s, y - dv * s); ctx.stroke(); });
        o.puffs.forEach(p => stamp(p.sp, x + (p.u + sw(p.ph, .16)) * s, y - p.v * s, p.sz * s, a * .95));
      } else if (type === 2) {                                                      // lantern
        const a = fade(z) * clamp((z - 2.6) / 1, 0, 1), x = vx + o.X * s, y = hy + HC * s;
        if (a <= 0) return;
        ctx.globalAlpha = a; ctx.strokeStyle = '#4a3638'; ctx.lineWidth = Math.max(1, .05 * s);
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x, y - 1 * s); ctx.stroke();
        stamp(S.glow, x, y - 1.2 * s, .5 * s, a * .55);
        ctx.globalAlpha = a; ctx.fillStyle = '#5a4144'; ctx.fillRect(x - .12 * s, y - 1.34 * s, .24 * s, .34 * s);
        ctx.fillStyle = '#ffdca6'; ctx.fillRect(x - .08 * s, y - 1.3 * s, .16 * s, .26 * s);
        ctx.fillStyle = '#4a3638'; ctx.beginPath(); ctx.moveTo(x - .16 * s, y - 1.34 * s); ctx.lineTo(x, y - 1.5 * s); ctx.lineTo(x + .16 * s, y - 1.34 * s); ctx.closePath(); ctx.fill();
      } else {                                                                      // branch arching overhead
        const a = fade(z) * clamp((z - 2.4) / 1, 0, 1);
        if (a <= 0) return;
        const top = hy - (o.Hb - HC) * s;
        if (top > h) return;
        const P = o.pts.map(p => [vx + p.u * s, hy - (o.Hb - HC + p.sag) * s]);
        ctx.globalAlpha = a; ctx.strokeStyle = '#6b4a4c'; ctx.lineCap = 'round'; ctx.lineWidth = Math.max(1, .15 * s);
        ctx.beginPath(); ctx.moveTo(P[0][0], P[0][1]);
        for (let i = 1; i < P.length - 1; i++) ctx.quadraticCurveTo(P[i][0], P[i][1], (P[i][0] + P[i + 1][0]) / 2, (P[i][1] + P[i + 1][1]) / 2);
        ctx.stroke();
        ctx.lineWidth = Math.max(1, .035 * s);
        o.pts.forEach((p, i) => {
          const [px, py] = P[i];
          if (p.twig) {                                                              // a twig hanging down and swinging in the breeze
            const ang = wind * .22 + Math.sin(t * 1.3 + p.twig.ph) * .12, tx = px + Math.sin(ang) * p.twig.len * s, ty = py + Math.cos(ang) * p.twig.len * s;
            ctx.globalAlpha = a; ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(tx, ty); ctx.stroke();
            stamp(p.twig.sp, tx, ty, p.twig.sz * s, a);
          }
          p.puffs.forEach(q => stamp(q.sp, px + (q.du + sw(q.ph, .12)) * s, py + q.dv * s, q.sz * s, a * .95));
        });
      }
    });

    /* branches framing the top corners, always there, moving in the breeze */
    const u = h / 700;
    const frame = (x0, y0, x1, y1, n, seed) => {
      const r = rng(seed);
      ctx.globalAlpha = 1; ctx.strokeStyle = '#6b4a4c'; ctx.lineCap = 'round'; ctx.lineWidth = 11 * u;
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.quadraticCurveTo((x0 + x1) / 2, y0 - 30 * u, x1, y1); ctx.stroke();
      for (let i = 0; i < n; i++) {
        const q = i / (n - 1), bx = x0 + (x1 - x0) * q, by = (1 - q) * (1 - q) * y0 + 2 * q * (1 - q) * (y0 - 30 * u) + q * q * y1;
        const ph = r() * 6.3, len = (28 + r() * 70) * u, ang = wind * .25 + Math.sin(t * 1.4 + ph) * .12;
        const tx = bx + Math.sin(ang) * len, ty = by + Math.cos(ang) * len;
        ctx.lineWidth = 2.2 * u; ctx.beginPath(); ctx.moveTo(bx, by); ctx.lineTo(tx, ty); ctx.stroke();
        stamp(pick(r, S.pink), tx, ty, (24 + r() * 20) * u, .95);
        stamp(pick(r, S.pink), bx + sw(ph, 8) * u, by, (26 + r() * 22) * u, .95);
      }
    };
    frame(-30 * u, 90 * u, w * .46, -10 * u, 13, 5);
    frame(w * 1.03, -10 * u, w * .66, 24 * u, 9, 9);

    petalPass(st, ctx, wind);
  }

  /* falling petals, blown a little by the same wind.  Used by both the coded scene and the photo scene. */
  function petalPass(st, ctx, wind) {
    const { w, h, dt } = st;
    const k = Math.min(1.5, Math.max(.8, w / 1440));                                // petals scale with the screen
    st.petals.forEach((p, i) => {
      if (st.moving) {
        p.phase += dt * p.flut;
        p.x += (p.vx + Math.sin(p.phase * .6) * p.drift + wind * 60) * dt * k;      // blown along, swaying
        p.y += (p.vy + Math.cos(p.phase) * 18) * dt * k; p.rot += p.spin * dt;
        if (p.y > h + 30 || p.x > w + 40) st.petals[i] = newPetal(st, false);
      }
      const q = p.size * k, flip = Math.cos(p.phase * 1.3 + p.rot);                  // petal turns over as it falls
      ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(p.rot); ctx.scale(.45 + .55 * Math.abs(flip), 1);
      const g = ctx.createLinearGradient(0, -q, 0, q);
      g.addColorStop(0, p.hi); g.addColorStop(.55, p.color); g.addColorStop(1, p.lo);
      ctx.globalAlpha = p.alpha; ctx.fillStyle = g;
      ctx.beginPath(); ctx.moveTo(0, -q);                                            // teardrop petal, tip at the bottom, soft notch at the top
      ctx.bezierCurveTo(q * .75, -q * 1.05, q * 1.0, q * .25, q * .08, q);
      ctx.lineTo(-q * .08, q);
      ctx.bezierCurveTo(-q * 1.0, q * .25, -q * .75, -q * 1.05, 0, -q);
      ctx.fill();
      ctx.restore();
    });
    ctx.globalAlpha = 1;
  }

  /* sunlight glitter on the sea: small warm glints that flash and fade, strongest toward the sun (left), finer near the horizon.
     Positions live in the picture's own coordinates (0–1), so they stay on the water at any screen size. */
  function sparkOK(u, v) {                                                         // the open sea below the horizon (v .52), above the surf
    if (v < .536 || v > .84 || u < .005 || u > .995) return false;
    if (u > .70 && u < .97 && v < .548) return false;                              // Burj Al Arab's island
    return true;
  }
  function newSpark(st, anywhere) {
    let u, v, n = 0;
    do {
      u = Math.min(.99, -Math.log(1 - Math.random() * .93) * .42);               // more glints on the sun side (left)
      if (Math.random() < .22) u = Math.random() * .99;                           // plus some everywhere
      const k = Math.pow(Math.random(), 1.35);                                    // more near the horizon
      v = .538 + k * .3;
    } while (!sparkOK(u, v) && ++n < 12);
    const depth = (v - .538) / .3;                                                // 0 far … 1 near
    const life = .5 + Math.random() * 1.1;
    return { u, v, life, age: anywhere ? Math.random() * life : 0, size: 1.6 + depth * 2.8 + Math.random() * 1.2,
             star: depth > .3 && Math.random() < .32, hue: Math.random(), rate: 9 + Math.random() * 10, ph: Math.random() * 6.28, rot: Math.random() < .5 ? 0 : Math.PI / 4 };
  }
  function sparkPass(st, ctx) {
    const { w, h, dt } = st;
    if (!w || !h) return;
    const on = st.moving ? (st.sea ? 1 : 0) : 1;
    st.seaA += (on - st.seaA) * Math.min(1, dt * 1.4 || 1);
    if (st.seaA < .01) return;
    const sc = Math.max(w / 1920, h / 1080), dw = 1920 * sc, dh = 1080 * sc;
    const ox = (w - dw) * st.px, oy = (h - dh) * .5;
    if (!st.sparks.length) for (let i = 0; i < (st.moving ? 150 : 90); i++) st.sparks.push(newSpark(st, true));
    ctx.save(); ctx.globalCompositeOperation = 'lighter';
    st.sparks.forEach((s, i) => {
      if (st.moving) { s.age += dt; if (s.age >= s.life) { st.sparks[i] = newSpark(st, false); return; } }
      const k = s.age / s.life, env = Math.pow(Math.sin(Math.PI * k), 2);
      const tw = .55 + .45 * Math.sin(s.age * s.rate + s.ph);                      // quick shimmer inside each flash
      const a = env * tw * st.seaA;
      if (a < .03) return;
      const x = ox + s.u * dw, y = oy + s.v * dh, r = s.size * Math.max(.8, sc * 1.1);
      const rgb = s.hue < .7 ? '255,248,232' : '255,236,205';
      const g = ctx.createRadialGradient(x, y, 0, x, y, r * 3);                   // soft round glow
      g.addColorStop(0, 'rgba(' + rgb + ',' + (.95 * a).toFixed(3) + ')'); g.addColorStop(.25, 'rgba(' + rgb + ',' + (.35 * a).toFixed(3) + ')'); g.addColorStop(1, 'rgba(' + rgb + ',0)');
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r * 3, 0, 6.2832); ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,' + Math.min(1, 1.1 * a).toFixed(3) + ')';   // tiny hot core
      ctx.beginPath(); ctx.arc(x, y, Math.max(.7, r * .38), 0, 6.2832); ctx.fill();
      if (s.star) {                                                                 // bigger ones get soft tapered rays, like a camera glint
        const L = r * 7 * (.5 + .5 * env), rot = s.rot;
        for (let j = 0; j < 4; j++) {
          const ang = rot + j * Math.PI / 2, len = j % 2 ? L * .6 : L;
          const ex = x + Math.cos(ang) * len, ey = y + Math.sin(ang) * len;
          const lg = ctx.createLinearGradient(x, y, ex, ey);
          lg.addColorStop(0, 'rgba(' + rgb + ',' + (.8 * a).toFixed(3) + ')'); lg.addColorStop(1, 'rgba(' + rgb + ',0)');
          ctx.strokeStyle = lg; ctx.lineWidth = Math.max(.7, r * .2); ctx.lineCap = 'round';
          ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(ex, ey); ctx.stroke();
        }
      }
    });
    ctx.restore();
  }
  const windAt = t => .6 * Math.sin(t * .8) + .4 * Math.sin(t * 2.1 + 1.3);      // -1 … 1, changes smoothly

  const PETAL_COLORS = ['#fdb0d6', '#fecbe4', '#ffe3f1', '#f8a0cb'];
  const PETAL_SETS = [['#ffe6f2', '#fdb0d6', '#f08fc0'], ['#fff0f7', '#fecbe4', '#f4a6cd'], ['#ffd9ec', '#f8a0cb', '#e883b5'], ['#fff6fa', '#ffe3f1', '#f6bad8']];
  function newPetal(st, anywhere) {
    const z = .3 + Math.random() * .7, c = PETAL_SETS[Math.floor(Math.random() * 4)];  // z = how close (0.3 far … 1 near)
    return { x: Math.random() * st.w, y: anywhere === 'top' ? -20 - Math.random() * 520 : anywhere ? Math.random() * st.h : -30 - Math.random() * 120, size: 5 + z * z * 17,
             vy: 70 + z * 150, vx: 20 + z * 45, drift: 20 + Math.random() * 30, phase: Math.random() * 6.3, flut: 1.8 + Math.random() * 2.2, spin: (Math.random() - .5) * 4,
             rot: Math.random() * 6.3, hi: c[0], color: c[1], lo: c[2], alpha: .55 + z * .4 };
  }


  /* ---------- photo mode: a still picture brought to life with a small WebGL shader ---------- */
  const HERO_IMAGE = 'img/hero.jpg';            // 1920 px wide; relative to index.html
  const FOCUS = { x: .636, y: .547 };            // where the path vanishes (fractions of the picture): we "walk" toward it
  const VERT = 'attribute vec2 p; varying vec2 s; void main(){ s = vec2(p.x*.5+.5, .5-p.y*.5); gl_Position = vec4(p,0.,1.); }';
  const FRAG = `
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
varying vec2 s;                       // screen position, 0..1, y pointing down
uniform sampler2D tex;
uniform float t, aspect, imgAsp, wind, zoomA, zoomB, mixW;
uniform vec2 focus;

// which part of the picture is visible (like CSS object-fit: cover, centred on the path)
vec2 cover(vec2 sc) {
  vec2 vis = aspect > imgAsp ? vec2(1., imgAsp / aspect) : vec2(aspect / imgAsp, 1.);
  vec2 c = clamp(focus, vis * .5, 1. - vis * .5);
  return c - vis * .5 + sc * vis;
}
float seaMask(vec2 q) {               // 1 over the water (left of the shoreline), 0 elsewhere
  float edge = .632 * (.986 - q.y) / .435;
  return (1. - smoothstep(edge - .03, edge, q.x)) * smoothstep(.545, .565, q.y);
}
vec2 warp(vec2 q) {                   // tiny movements: blossom branches in the breeze, water ripples
  float canopy = smoothstep(.16, .34, q.x) * (1. - smoothstep(.36, .52, q.y));
  float bushes = smoothstep(.64, .78, q.x) * smoothstep(.56, .7, q.y);
  float sway = wind * .0032 + sin(t * 1.3 + q.x * 9. + q.y * 6.) * .0016 + sin(t * .7 + q.y * 4.) * .0009;
  q.x += canopy * sway + bushes * sway * .5;
  q.y += canopy * sin(t * 1.1 + q.x * 8.) * .0009;
  float sea = seaMask(q) * (.35 + (q.y - .55) * 2.);
  q += sea * vec2(sin(q.y * 240. + t * 1.6 + sin(q.x * 30.)) * .0011, cos(q.x * 150. + t * 1.2) * .0007);
  return q;
}
vec3 sample(vec2 sc, float z) {
  vec2 q = cover(sc);
  q = focus + (q - focus) / z;        // zoom toward the end of the path
  return texture2D(tex, clamp(warp(q), .001, .999)).rgb;
}
void main() {
  vec3 col = mixW < 0. ? sample(s, zoomA) : mix(sample(s, zoomB), sample(s, zoomA), mixW);
  vec2 q = cover(s);
  float sea = seaMask(q);
  float glow = exp(-pow((q.x - .3) / .34, 2.));                       // the sun is over the left side
  float glint = pow(max(0., sin(q.x * 520. + t * 2.1) * sin(q.y * 330. - t * 1.7 + sin(q.x * 40.))), 26.);
  col += vec3(1., .95, .82) * glint * sea * glow * .9;               // sparkles on the water
  col *= 1. + .03 * sin(t * .5);                                       // the light slowly breathes
  col *= 1. - .22 * pow(length(s - .5) * 1.15, 2.);                    // soft vignette
  gl_FragColor = vec4(col, 1.);
}`;

  function startPhoto(st, img) {
    const cv = document.createElement('canvas'); cv.setAttribute('aria-hidden', 'true');
    const gl = cv.getContext('webgl', { antialias: false, alpha: false });
    if (!gl) return false;
    const sh = (type, src) => { const o = gl.createShader(type); gl.shaderSource(o, src); gl.compileShader(o); if (!gl.getShaderParameter(o, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(o)); return o; };
    const prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    const buf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    const loc = gl.getAttribLocation(prog, 'p'); gl.enableVertexAttribArray(loc); gl.vertexAttribPointer(loc, 2, gl.FLOAT, false, 0, 0);
    const tex = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL, false);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, img);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    const U = n => gl.getUniformLocation(prog, n);
    const u = { t: U('t'), aspect: U('aspect'), imgAsp: U('imgAsp'), wind: U('wind'), zoomA: U('zoomA'), zoomB: U('zoomB'), mixW: U('mixW'), focus: U('focus') };
    gl.uniform1f(u.imgAsp, img.naturalWidth / img.naturalHeight); gl.uniform2f(u.focus, FOCUS.x, FOCUS.y);
    st.scene.appendChild(cv);
    st.photoGl = { cv, gl };
    st.resizePhoto = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      cv.width = Math.ceil(st.w * dpr); cv.height = Math.ceil(st.h * dpr);
      gl.viewport(0, 0, cv.width, cv.height); gl.uniform1f(u.aspect, st.w / st.h);
    };
    st.drawPhoto = t => {
      const loopLen = 26, p = (t % loopLen) / loopLen;
      // a slow push-in toward the end of the path and back out, with a tiny footstep rhythm
      const z = 1.05 + .07 * (.5 - .5 * Math.cos(p * 6.2832)) + .002 * Math.sin(t * 5.2);
      gl.uniform1f(u.t, t % 1000); gl.uniform1f(u.wind, windAt(t));
      gl.uniform1f(u.zoomA, z); gl.uniform1f(u.zoomB, z); gl.uniform1f(u.mixW, -1);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };
    return true;
  }

  /* ---------- public API ---------- */
  function loadImage(src) {
    return new Promise((ok, bad) => { const im = new Image(); im.onload = () => ok(im); im.onerror = bad; im.src = src; });
  }

  function mount(hero) {
    unmount();
    const scene = hero && hero.querySelector('.hero-scene');
    if (!scene) return;
    const moving = !(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    const st = { hero, scene, moving, running: false, raf: 0, t: 6, dt: 0, last: 0, w: 0, h: 0, dpr: 1, petals: [], sparks: [], seaA: 0, sea: false, px: .5, cleanups: [], mode: '' };
    cur = st;
    const cta = hero.querySelector('[data-hero-cta]');
    if (cta) cta.addEventListener('click', () => { const t = document.querySelector('.stays'); if (t) t.scrollIntoView({ behavior: moving ? 'smooth' : 'auto', block: 'start' }); });

    // Wide screens, first visit this session: play the gate-reveal video once, then hold on the sea view.
    // Everyone else (phones, reduced motion, repeat visits): show the sea view straight away.
    const wide = window.matchMedia && window.matchMedia('(min-width: 721px)').matches;
    // The reveal plays once per browser tab: coming back to Stays later (from Report an issue, a refresh, ...) skips
    // straight to the sea view. A new tab or window plays it again.
    // Arriving from the Home page's "I'm a guest" card always finishes the walk the guest just started there.
    const walk = document.getElementById('walk');
    if (walk && document.documentElement.classList.contains('walking')) { startWalkMode(st, walk); return; }
    if (!(moving && wide && !revealPlayed)) { showEnd(st); return; }
    // The walk is for guests: signed-in staff (reception, compliance, admin ...) opening Stays go straight to the sea
    // view. app.js tells us who is signed in (window.SukoonWho); we wait at most 1.2 s for it, then play as before.
    hero.classList.add('intro');                                                // text waits, so it does not flash
    const who = window.SukoonWho;
    if (!who || !who.then) { startRevealMode(st); return; }
    Promise.race([who, new Promise(ok => setTimeout(ok, 1200))]).then(role => {
      if (cur !== st) return;                                                   // the guest already left the page
      if (role === 'staff') { markRevealPlayed(); showEnd(st); } else startRevealMode(st);
    });
  }

  /* ---------- walk mode: full-screen arch walk (same frame the Home page was showing), then it shrinks into the hero ---------- */
  const SETTLE = 0.9;                           // seconds: the full-screen video glides into the hero box during the last 0.9 s
  function startWalkMode(st, box) {
    const { hero, scene } = st;
    markRevealPlayed();
    hero.classList.add('intro');                                                // text waits for the end
    scene.classList.add('has-end'); st.px = .5;                                 // under the video: the final sea picture, ready
    const html = document.documentElement, ended = html.classList.contains('walk-end');
    const v = box.querySelector('video'), media = ended ? box.querySelector('.walk-last') : v;   // what glides into the hero
    let settling = false, done = false;
    const finish = () => {                                                      // the video now sits exactly on the hero picture: swap
      if (done) return; done = true;
      box.style.display = 'none'; html.classList.remove('walking', 'walk-end');
      reveal(st); st.sea = true; startPetals(st, 36, true);                    // petals fall as the walk ends: the surprise
    };
    const settle = () => {
      if (settling) return; settling = true;
      html.classList.remove('walking');                                         // scrollbar back first, so the hero is measured at its real size
      box.style.display = 'block';
      const r = scene.getBoundingClientRect();
      const ease = ' ' + SETTLE + 's cubic-bezier(.4,0,.2,1)';
      box.style.transition = ['left', 'top', 'width', 'height'].map(p => p + ease).join(',');
      media.style.transition = 'transform' + ease + ',object-position' + ease;
      box.style.left = r.left + 'px'; box.style.top = r.top + 'px'; box.style.width = r.width + 'px'; box.style.height = r.height + 'px';
      media.style.transform = 'none'; media.style.objectPosition = '50% 50%'; // same crop as hero_end.jpg in the hero
      setTimeout(finish, SETTLE * 1000 + 60);
    };
    const onTime = () => { if (v.duration && v.currentTime >= v.duration - SETTLE) settle(); };
    const fail = () => { settle(); };
    if (ended) {                                                               // the walk already played on the Home page
      html.classList.add('walking');                                           // keep the scrollbar hidden until the glide starts
      const go = setTimeout(settle, 60);
      st.cleanups.push(() => { clearTimeout(go); finish(); });
      return;
    }
    v.addEventListener('timeupdate', onTime);
    v.addEventListener('ended', settle);
    v.addEventListener('error', fail);
    const stall = setTimeout(() => { if (!v.currentTime) fail(); }, 5000);    // could not start: glide straight into the hero
    const safety = setTimeout(finish, 12000);
    st.cleanups.push(() => { clearTimeout(stall); clearTimeout(safety); v.removeEventListener('timeupdate', onTime); finish(); });
    v.src = HERO_VIDEO; v.muted = true;
    const pr = v.play(); if (pr && pr.catch) pr.catch(fail);
  }

  /* ---------- reveal mode: walk through the arches, the gate opens onto the sea, then we stay there ---------- */
  const HERO_VIDEO = BASE + 'img/hero_reveal.mp4?v=10'; // the walk down the rose colonnade, through the gates to the sea, about 6.2 s, plays once
  const HERO_END = 'img/hero_end.jpg';          // the last frame of the video
  const REVEAL_AT = 4.5;                        // seconds into the video when the gates are open: the text fades in then
  const PETAL_AT = 3.9;                         // petals start to fall as the gates begin to open: a surprise near the end
  const SEA_AT = 4.6;                           // we step out to the sea: it starts to sparkle

  function reveal(st) { st.hero.classList.add('revealed'); }

  // the final sea view, with a few petals drifting down from the arch we just walked through
  function showEnd(st) {
    st.scene.classList.add('has-end');
    st.px = .5; st.sea = true;                                                  // end image is centred
    reveal(st);
    startPetals(st, 14);
  }

  function startRevealMode(st) {
    const { hero, scene } = st;
    hero.classList.add('intro');                                                // text hidden until the gate opens
    markRevealPlayed();
    const v = document.createElement('video');
    v.className = 'hero-video'; v.src = HERO_VIDEO;
    v.muted = true; v.loop = false; v.playsInline = true; v.autoplay = true; v.preload = 'auto';
    v.setAttribute('aria-hidden', 'true'); v.setAttribute('muted', ''); v.setAttribute('playsinline', '');
    let started = false, finished = false;
    const fail = () => {                                                        // could not play: just show the sea view
      if (started || cur !== st) return; started = finished = true;
      v.remove(); hero.classList.remove('intro'); showEnd(st);
    };
    const onTime = () => { const c = v.currentTime; if (c >= PETAL_AT) startPetals(st, 36, true); if (c >= REVEAL_AT) reveal(st); if (c >= SEA_AT) st.sea = true; };
    const onEnd = () => {
      if (finished) return; finished = true;
      reveal(st); st.sea = true; startPetals(st, 36, true);
                                                                               // the video stays on its last frame; the petals are already falling
    };
    v.addEventListener('error', fail);
    v.addEventListener('playing', () => { started = true; v.classList.add('on'); st.mode = 'reveal'; });
    v.addEventListener('timeupdate', onTime);
    v.addEventListener('ended', onEnd);
    const timer = setTimeout(() => { if (!started) fail(); }, 5000);           // too slow or blocked
    const safety = setTimeout(() => { reveal(st); startPetals(st, 36, true); }, 9000);                          // never leave the text hidden
    st.cleanups.push(() => { clearTimeout(timer); clearTimeout(safety); started = finished = true; v.pause(); v.removeAttribute('src'); v.load(); v.remove(); });
    scene.appendChild(v);
    const pr = v.play(); if (pr && pr.catch) pr.catch(fail);
  }

  // falling petals on their own canvas (used over the final sea view)
  function startPetals(st, count, fromTop) {
    if (st.petalCv) return;
    const pc = document.createElement('canvas'); pc.setAttribute('aria-hidden', 'true'); st.scene.appendChild(pc);
    pc.style.opacity = '0'; pc.style.transition = 'opacity 1.2s ease'; requestAnimationFrame(() => { pc.style.opacity = '1'; });   // fade the petals in gently
    const pctx = pc.getContext('2d'); st.petalCv = pc;
    const resize = () => {
      st.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      st.w = st.scene.clientWidth; st.h = st.scene.clientHeight;
      if (!st.w || !st.h) return;
      pc.width = Math.ceil(st.w * st.dpr); pc.height = Math.ceil(st.h * st.dpr); pctx.setTransform(st.dpr, 0, 0, st.dpr, 0, 0);
      if (!st.petals.length) for (let i = 0; i < count; i++) st.petals.push(newPetal(st, fromTop ? 'top' : true));   // 'top': they stream in from above
      if (!st.moving || !st.running) { pctx.clearRect(0, 0, st.w, st.h); sparkPass(st, pctx); petalPass(st, pctx, 0); }
    };
    resize();
    window.addEventListener('resize', resize);
    st.cleanups.push(() => window.removeEventListener('resize', resize));
    if (!st.moving) return;
    runLoop(st, t => { pctx.clearRect(0, 0, st.w, st.h); sparkPass(st, pctx); petalPass(st, pctx, windAt(t) * .6); });
  }

  /* the loop shared by both modes: runs only while the hero is visible and the tab is active */
  function runLoop(st, step) {
    const frame = now => {
      st.raf = 0;
      if (!st.running) return;
      st.dt = Math.min((now - st.last) / 1000, .05); st.last = now; st.t += st.dt;
      try { step(st.t); } catch (e) { st.running = false; console.warn('Hero animation stopped:', e); return; }
      st.raf = requestAnimationFrame(frame);
    };
    const setRunning = on => {
      if (on === st.running) return;
      st.running = on;
      if (on) { st.last = performance.now(); if (!st.raf) st.raf = requestAnimationFrame(frame); }
    };
    const io = new IntersectionObserver(es => setRunning(es[0].isIntersecting && !document.hidden), { threshold: 0 });
    io.observe(st.hero);
    const onVis = () => setRunning(!document.hidden);
    document.addEventListener('visibilitychange', onVis);
    st.cleanups.push(() => { io.disconnect(); document.removeEventListener('visibilitychange', onVis); });
    setRunning(true);
  }

  function startPhotoMode(st, img) {
    const { scene } = st;
    scene.classList.add('has-photo');                                         // shows the photo as the CSS background too
    let ok = false;
    try { ok = startPhoto(st, img); } catch (e) { console.warn('Photo animation skipped:', e); }
    const pc = document.createElement('canvas'); pc.setAttribute('aria-hidden', 'true'); scene.appendChild(pc);   // petals on top
    const pctx = pc.getContext('2d');
    st.mode = ok ? 'photo' : 'photo-static';
    const resize = () => {
      st.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      st.w = scene.clientWidth; st.h = scene.clientHeight;
      if (!st.w || !st.h) return;
      pc.width = Math.ceil(st.w * st.dpr); pc.height = Math.ceil(st.h * st.dpr); pctx.setTransform(st.dpr, 0, 0, st.dpr, 0, 0);
      if (ok) st.resizePhoto();
      if (!st.petals.length) for (let i = 0; i < 26; i++) st.petals.push(newPetal(st, true));
      if (!st.moving || !st.running) { if (ok) st.drawPhoto(st.t); pctx.clearRect(0, 0, st.w, st.h); petalPass(st, pctx, 0); }
    };
    resize();
    window.addEventListener('resize', resize);
    st.cleanups.push(() => window.removeEventListener('resize', resize));
    if (!st.moving) return;
    runLoop(st, t => { if (ok) st.drawPhoto(t); pctx.clearRect(0, 0, st.w, st.h); petalPass(st, pctx, windAt(t)); });
  }

  function startCodedMode(st) {
    const cv = document.createElement('canvas'); cv.setAttribute('aria-hidden', 'true');
    st.scene.appendChild(cv); st.cv = cv; st.ctx = cv.getContext('2d'); st.mode = 'coded';
    try {
      st.world = makeWorld();
      const resize = () => {
        st.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
        st.w = st.scene.clientWidth; st.h = st.scene.clientHeight;
        if (!st.w || !st.h) return;
        cv.width = Math.ceil(st.w * st.dpr); cv.height = Math.ceil(st.h * st.dpr);
        st.ctx.setTransform(st.dpr, 0, 0, st.dpr, 0, 0);
        buildCaches(st);
        if (!st.petals.length) for (let i = 0; i < 30; i++) st.petals.push(newPetal(st, true));
        if (!st.moving || !st.running) draw(st, st.t);                                // keep one picture on screen
      };
      resize();
      window.addEventListener('resize', resize);
      st.cleanups.push(() => window.removeEventListener('resize', resize));
    } catch (e) { cv.remove(); console.warn('Hero animation skipped:', e); return; }   // the CSS gradient remains
    if (!st.moving) return;
    runLoop(st, t => draw(st, t));
  }

  function unmount() {
    if (!cur) return;
    cur.running = false;
    if (cur.raf) cancelAnimationFrame(cur.raf);
    cur.cleanups.forEach(fn => fn());
    cur = null;
  }

  window.SukoonHero = { mount, unmount };
})();
