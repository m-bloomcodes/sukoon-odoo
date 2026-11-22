/* Sukoon Home page (/sukoon/welcome).  Plain JS, no libraries.
   1. The garden behind the doors is the walk video held on its first frame (the same frame the Guest site starts from).
   2. Clicking a door: its leaves swing open, then
      "I'm a guest": the doorway (showing that same first frame) grows to full screen and the walk plays right here; at its
      last frame the Guest site opens on that same frame and settles into the hero (startWalkMode in hero.js). Nothing
      jumps: same video, same crop, same zoom (.walk-frame in hero.css).
      "I own a property": the doorway (a cream hallway) grows to full screen and melts into plain cream, then the owner
      page opens; it fades in on that same cream (sukoon_core/views/website_header.xml), after sign-in if needed.
      The full version plays once per visit; after that the doors open faster. A second click or Esc skips it.
   3. The numbers strip reads live counts from /sukoon/api/home_stats. */
(function () {
  'use strict';
  const root = document.querySelector('.sk-welcome');
  if (!root) return;
  const frame = root.querySelector('.walk-frame');
  const video = frame && frame.querySelector('video');
  let leaving = false;
  const still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // hold the video on its very first frame until "I'm a guest" is clicked
  if (video) {
    const hold = () => { try { if (!leaving) { video.pause(); if (video.currentTime) video.currentTime = 0; } } catch (e) { /* ignore */ } };
    video.addEventListener('loadeddata', hold); hold();
  }
  // Smooth playback: load the WHOLE walk video into memory before it is needed, so it never has to wait for the
  // network while playing (that waiting is what makes a video slow down at random moments). Then, quietly, fetch
  // the Guest site's files too, so nothing else competes with the walk once it starts.
  const GUEST_FILES = ['index.html?v=19', 'css/style.css?v=7', 'css/hero.css?v=16', 'js/hero.js?v=17', 'js/app.js?v=13',
                       'img/hero_end.jpg?v=10', 'img/hero_last.webp?v=10'];               // ?v= must match index.html
  window.addEventListener('load', () => {
    const prefetchGuest = () => GUEST_FILES.forEach(f => {
      const l = document.createElement('link'); l.rel = 'prefetch'; l.href = '/sukoon_booking/static/frontend/' + f; document.head.appendChild(l);
    });
    if (!video || !window.fetch || !window.URL || !URL.createObjectURL) { prefetchGuest(); return; }
    fetch(video.currentSrc || video.src).then(r => { if (!r.ok) throw new Error('video'); return r.blob(); }).then(b => {
      if (leaving) return;                                       // already walking from the network copy: leave it alone
      video.src = URL.createObjectURL(b); video.load();          // same video, now played straight from memory
    }).catch(() => { /* keep the normal copy */ }).then(prefetchGuest);
  });

  /* ---------- clicking a door ---------- */
  const SEEN = 'sk_doors_seen';
  let current = null;                                               // the door being walked through, and where it leads
  const seenBefore = () => { try { return sessionStorage.getItem(SEEN) === '1'; } catch (e) { return false; } };
  const markSeen = () => { try { sessionStorage.setItem(SEEN, '1'); } catch (e) { /* ignore */ } };
  // the owner page fades in on the same cream the doorway melted into (see website_header.xml)
  const toCream = (href) => {
    document.documentElement.classList.add('sk-cream');
    try { sessionStorage.setItem('sk_door_in', String(Date.now())); } catch (e) { /* plain open */ }
    location.href = href;
  };
  // skip: go straight to where the door leads
  const finish = () => {
    if (!current) return;
    const c = current; current = null;
    if (c.guest) { try { sessionStorage.setItem('sk_splash', '1'); } catch (e) { /* ignore */ } location.href = c.href; }
    else toCream(c.href);
  };
  root.querySelectorAll('.sk-door').forEach(a => {
    // the owner page (or the sign-in page before it) starts loading as soon as someone reaches for the door
    if (!a.hasAttribute('data-walk')) {
      const warm = () => {
        if (a.dataset.warm) return; a.dataset.warm = '1';
        const l = document.createElement('link'); l.rel = 'prefetch'; l.href = a.href; document.head.appendChild(l);
      };
      a.addEventListener('pointerenter', warm); a.addEventListener('focus', warm);
    }
    a.addEventListener('click', e => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button) return;          // new tab: plain link
      if (leaving) { e.preventDefault(); finish(); return; }                          // clicked again: skip
      if (still) return;                                                             // reduced motion: plain link, no effects
      e.preventDefault(); leaving = true;
      const href = a.href, guest = a.hasAttribute('data-walk');
      current = { href: href, guest: guest };
      const quick = seenBefore(); markSeen();
      if (quick) root.classList.add('quick');
      a.classList.add('open');                                                         // the leaves swing open
      const opening = a.querySelector('.sk-door-opening');
      setTimeout(() => {
        if (!current) return;                                                          // already skipped
        try {
          if (guest && frame && video && opening) walkIn(href, opening);
          else if (!guest && opening) ownerIn(href, opening, quick);
          else finish();
        } catch (err) { finish(); }                                                    // never leave anyone on this page
      }, guest ? (quick ? 320 : 480) : (quick ? 140 : 260));   // guest: the doors open all the way first; owner: grow while they swing
    });
  });
  document.addEventListener('keydown', e => { if (leaving && e.key === 'Escape') finish(); });

  /* ---------- stepping through: the garden, the doors and the text push forward around the doorway as it grows ---------- */
  const GROW = { duration: 760, easing: 'cubic-bezier(.6,0,.2,1)' };             // slow start, then a smooth rush forward
  const GUEST_GROW = { duration: 620, easing: 'cubic-bezier(.5,0,.15,1)' };       // the guest door is already wide open: go quickly
  const QUICK_GROW = { duration: 520, easing: 'cubic-bezier(.6,0,.2,1)' };
  function pushForward(r, opts) {
    const arch = root.querySelector('.sk-arch');
    if (!arch || !arch.animate) return;
    const a = arch.getBoundingClientRect();
    arch.style.transformOrigin = (r.left + r.width / 2 - a.left) + 'px ' + (r.top + r.height / 2 - a.top) + 'px';
    arch.animate([{ transform: 'none', filter: 'blur(0px)' }, { transform: 'scale(1.22)', filter: 'blur(3px)' }],
      { duration: opts.duration, easing: opts.easing, fill: 'forwards' });
  }
  // the arched doorway keeps its arch as it grows, until the curve sweeps past the screen's top corners:
  // returns how far above the screen the arch's top must reach, for an arch of width w centred on the screen
  const archTopFor = (w, W) => { const R = w / 2; return Math.max(0, R - Math.sqrt(Math.max(0, R * R - (W / 2) * (W / 2)))) + 40; };
  // The guest doorway: an arch-shaped opening that grows (k times) while gliding from the door to the middle of the
  // screen, until the whole screen is inside it. Behind it the walk picture always covers the whole screen: it starts
  // gently zoomed in (z) with the gate in the middle of the doorway, and moves with the doorway, so the gate stays in the
  // middle of the arch the whole way, like stepping towards the door and through it.
  function doorGeom(r) {
    const W = window.innerWidth, H = window.innerHeight, cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const inside = (k, x, y) => {                                   // the grown arch, centred on the screen
      const w = r.width * k, h = r.height * k, left = W / 2 - w / 2, top = H / 2 - h / 2, ar = w / 2;
      if (x < left || x > left + w || y > top + h) return false;
      return y >= top + ar || Math.hypot(x - W / 2, y - (top + ar)) <= ar;
    };
    let k = 1; while (k < 60 && ![[0, 0], [W, 0], [0, H], [W, H]].every(([x, y]) => inside(k, x, y))) k *= 1.04;
    const sc = Math.max(W / 1920, H / 1080), Wc = 1920 * sc, Hc = 1080 * sc;   // the walk picture covering the screen
    const tx = cx - W / 2, ty = cy - H / 2;
    const z = Math.max(1, (W / 2 + Math.abs(tx)) / (Wc / 2), (H / 2 + Math.abs(ty)) / (Hc / 2)) * 1.02;
    return { k: k, z: z, tx: tx, ty: ty, Wc: Wc, Hc: Hc, cx: cx, cy: cy, W: W, H: H };
  }
  // the picture inside the guest door shows exactly the first moment of that camera move, so opening it never jumps
  const placeDoorPicture = () => {
    const opening = root.querySelector('.sk-door-guest .sk-door-opening'), img = opening && opening.querySelector('.sk-behind img');
    if (!img || leaving) return;
    const r = opening.getBoundingClientRect(); if (!r.width) return;
    const g = doorGeom(r), w = g.Wc * g.z, h = g.Hc * g.z;
    Object.assign(img.style, { inset: 'auto', maxWidth: 'none', objectFit: 'fill', width: w + 'px', height: h + 'px',
      left: (g.cx - w / 2 - r.left) + 'px', top: (g.cy - h / 2 - r.top) + 'px' });
  };
  // hide the page's scrollbar only once the doorway covers everything, so nothing on the page shifts sideways
  const fullAfter = (ms) => setTimeout(() => document.documentElement.classList.add('sk-full'), ms);

  /* ---------- I own a property: the hallway behind the doors grows to full screen, melts into cream, then the owner page opens ---------- */
  function ownerIn(href, opening, quick) {
    const hall = opening.querySelector('.sk-hall');
    const r = opening.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight;
    // The hallway is drawn at its full-screen size and starts shrunk onto the doorway, so it stays sharp as it grows
    // (a small picture scaled up would go blurry). Its details are measured in em, 1em = 1/100 of its width.
    const s = Math.max(W / r.width, H / r.height) * 1.02;
    const pw = r.width * s, ph = r.height * s;
    const dx = (r.left + r.width / 2) - W / 2, dy = (r.top + r.height / 2) - H / 2;
    const portal = document.createElement('div');
    portal.className = 'sk-portal';
    // it keeps its arch (corners rounded to half its width) and grows a little past full screen, until the arch's
    // curve has swept beyond the screen's top corners
    let k = 1; while (k < 3 && (H / 2 - ph * k / 2) + archTopFor(pw * k, W) - 40 > 0) k += .05;
    const arch = (pw / 2) + 'px ' + (pw / 2) + 'px 0px 0px';
    Object.assign(portal.style, { left: (W - pw) / 2 + 'px', top: (H - ph) / 2 + 'px', width: pw + 'px', height: ph + 'px',
      fontSize: pw / 100 + 'px', transform: 'translate(' + dx + 'px,' + dy + 'px) scale(' + 1 / s + ')', borderRadius: arch });
    if (hall) portal.appendChild(hall.cloneNode(true));
    const melt = document.createElement('div'); melt.className = 'sk-melt'; portal.appendChild(melt);
    document.body.appendChild(portal);                                // above Odoo's header and everything else
    root.classList.add('leaving');                                    // welcome text, doors and platform fade
    if (!portal.animate) { toCream(href); return; }
    // only transform, filter and opacity animate, which the graphics card does smoothly; the hallway keeps its proportions
    const g = quick ? QUICK_GROW : GROW, grow = g.duration, fade = quick ? 260 : 380;
    pushForward(r, g); fullAfter(grow);
    portal.animate([
      { transform: 'translate(' + dx + 'px,' + dy + 'px) scale(' + 1 / s + ')' },
      { transform: 'scale(' + k + ')' }
    ], { duration: grow, easing: g.easing, fill: 'forwards' });
    const m = melt.animate([{ opacity: 0 }, { opacity: 1 }], { duration: fade, delay: Math.round(grow * .6), easing: 'ease-in', fill: 'forwards' });
    m.onfinish = () => { if (current) { current = null; toCream(href); } };
    setTimeout(() => { if (current) { current = null; toCream(href); } }, grow + fade + 1200);   // never stalls
  }

  /* ---------- I'm a guest: everything fades, the doorway fills the screen and the walk plays right here,
     then the Guest site opens on the walk's last frame and it settles into its hero (hero.js, startWalkMode) ---------- */
  function walkIn(href, opening) {
    const handOff = (at) => {
      if (!current) return;                                          // skipped: already on its way
      current = null;
      try { sessionStorage.setItem('sk_walk', JSON.stringify({ t: Date.now(), at: at })); sessionStorage.setItem('sk_splash', '1'); } catch (err) { /* plain open */ }
      location.href = href;
    };
    root.classList.add('leaving');                                   // welcome text, shade, platform and doors fade out
    // Grow the doorway to full screen without re-laying out the page every frame (that is what made it stutter):
    // the frame becomes full screen at once, masked to the open doorway (its arch shape), and its pictures are placed
    // to look exactly like the picture behind the doors; then only the mask and transforms animate, which the graphics
    // card does smoothly.
    const r = opening.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight;
    Object.assign(frame.style, { position: 'fixed', left: '0px', top: '0px', width: '100vw', height: '100vh', zIndex: 99990, margin: 0 });
    document.body.appendChild(frame);                                // above Odoo's header and everything else
    frame.classList.add('go');                                       // the walk video may show now (under the garden)
    const g = root.classList.contains('quick') ? QUICK_GROW : GUEST_GROW;
    fullAfter(g.duration);                                           // hide scrollbars once the walk covers the page
    pushForward(r, g);
    // the doorway is an arch-shaped mask the exact size of the open doorway; it and the walk picture grow together
    const geo = doorGeom(r), vbH = 100 * r.height / r.width;
    const archSvg = "url(\"data:image/svg+xml," + encodeURIComponent(
      `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 ${vbH}' preserveAspectRatio='none'><path d='M0 ${vbH}V50A50 50 0 0 1 100 50V${vbH}Z'/></svg>`) + "\")";
    // the arch at the door (k = 1, centred on the door) and at the end (k, centred on the screen)
    const maskAt = (k, x, y) => ({ maskSize: (r.width * k) + 'px ' + (r.height * k) + 'px',
                                   maskPosition: (x - r.width * k / 2) + 'px ' + (y - r.height * k / 2) + 'px' });
    Object.assign(frame.style, { maskImage: archSvg, webkitMaskImage: archSvg, maskRepeat: 'no-repeat', webkitMaskRepeat: 'no-repeat' },
      maskAt(1, geo.cx, geo.cy));
    const from = `translate(${geo.tx}px,${geo.ty}px) scale(${geo.z})`;
    const grow = { duration: g.duration, easing: g.easing, fill: 'both' };
    if (frame.animate) {
      const ma = frame.animate([maskAt(1, geo.cx, geo.cy), maskAt(geo.k, W / 2, H / 2)], grow);
      ma.onfinish = () => { ma.cancel(); frame.style.maskImage = 'none'; frame.style.webkitMaskImage = 'none'; };
      frame.querySelectorAll('video, img').forEach(el => {
        el.style.willChange = 'transform';
        el.animate([{ transform: from }, { transform: 'none' }], grow);
      });
    }

    let gone = false;
    const done = () => { if (!gone) { gone = true; frame.classList.add('at-end'); requestAnimationFrame(() => requestAnimationFrame(() => handOff('end'))); } };   // swap to the still, then leave
    const fallback = () => { if (!gone) { gone = true; handOff('start'); } };   // could not play here: the Guest site plays it instead
    video.addEventListener('ended', done);
    video.addEventListener('timeupdate', () => { if (video.duration && video.currentTime >= video.duration - .06) done(); });
    video.addEventListener('error', fallback);
    // The walk-in: the garden you see IS the walk video's first frame (same picture, same crop), so the video simply
    // starts walking from it. The still is hidden the moment the video shows its first moving frame: no jump, no fade.
    const garden = frame.querySelector('.sk-garden');
    if (garden) {
      const hide = () => { garden.style.visibility = 'hidden'; };
      if (video.requestVideoFrameCallback) video.requestVideoFrameCallback(hide);
      else video.addEventListener('playing', hide, { once: true });
    }
    setTimeout(() => {
      video.muted = true;
      const p = video.play(); if (p && p.catch) p.catch(fallback);
    }, Math.round(g.duration * .45));                                 // we start walking while the doorway grows to full screen
    setTimeout(() => { if (!video.currentTime) fallback(); }, 6500);  // never stalls
    setTimeout(done, 14000);
  }
  // coming back with the browser's Back button: show the page again
  window.addEventListener('pageshow', ev => { if (ev.persisted) location.reload(); });

  /* ---------- the doors fit the first screen: the garden fills it, and the doors take the height left under the welcome
     text (measured, so it works with any header height, zoom or screen; phones use their own sizes in CSS) ---------- */
  const fitDoors = () => {
    const arch = root.querySelector('.sk-arch'), top = root.querySelector('.sk-arch-top'), doors = root.querySelector('.sk-doors');
    const platform = root.querySelector('.sk-platform'), door = doors && doors.querySelector('.sk-door');
    if (!arch || !top || !doors || !door || leaving) return;
    if (window.innerWidth < 720) { arch.style.minHeight = ''; doors.style.removeProperty('--dw'); if (platform) platform.style.height = ''; return; }
    const archTop = arch.getBoundingClientRect().top + window.scrollY;
    const H = Math.max(520, window.innerHeight - archTop);
    arch.style.minHeight = H + 'px';
    const body = door.querySelector('.sk-door-body');
    const cs = getComputedStyle(doors);
    const padT = parseFloat(cs.paddingTop) || 0, padB = parseFloat(cs.paddingBottom) || 0;
    const labels = door.offsetHeight - body.offsetHeight;             // the name and "Enter" under a door
    const room = H - top.offsetHeight - labels - padT - padB - 28;      // 28: the medallion above the arch and a little air
    const wide = window.innerWidth * (window.innerWidth <= 1000 ? .26 : .19);
    const dw = Math.max(120, Math.min(270, room / 1.52, wide));
    doors.style.setProperty('--dw', dw.toFixed(1) + 'px');
    // the platform reaches a little above the foot of the doors, so they always stand on it
    if (platform) platform.style.height = Math.round((door.offsetHeight - body.offsetHeight) + padB + Math.max(34, dw * .2)) + 'px';
  };
  const layout = () => { fitDoors(); placeDoorPicture(); };
  layout();
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(layout);
  window.addEventListener('resize', layout);
  window.addEventListener('scroll', placeDoorPicture, { passive: true });

  /* ---------- live numbers ---------- */
  const strip = root.querySelector('.sk-stats');
  if (strip) {
    fetch('/sukoon/api/home_stats').then(r => r.json()).then(d => {
      if (!d || !d.ok) throw new Error('no stats');
      let shown = 0;
      strip.querySelectorAll('[data-stat]').forEach(el => {
        const v = d[el.dataset.stat];
        if (v === undefined || v === null) { el.closest('.stat').remove(); return; }
        el.textContent = v; shown++;
      });
      if (shown) strip.hidden = false;
    }).catch(() => { /* no numbers: the strip stays hidden */ });
  }
})();
