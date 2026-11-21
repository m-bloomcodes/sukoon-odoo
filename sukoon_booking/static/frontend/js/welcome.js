/* Sukoon Home page (/sukoon/welcome).  Plain JS, no libraries.
   1. The arch picture is the walk video held on its first frame (the same frame the Guest site starts from).
   2. Clicking a card: petals burst out of it, then its page opens.
      "I'm a guest": the welcome text and cards fade, the arch fills the screen and the walk plays right here; at its last
      frame the Guest site opens on that same frame and it settles into the hero (startWalkMode in hero.js). Nothing jumps:
      same video, same crop, same zoom (.walk-frame in hero.css).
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

  /* ---------- petal burst: little blossoms and petals fly out of the card that was clicked ---------- */
  const burst = (card) => {
    const r = card.querySelector('.paper').getBoundingClientRect();
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    for (let i = 0; i < 36; i++) {
      const el = document.createElement('span');
      el.className = 'sk-burst ' + (i % 3 === 0 ? 'bloom' : (i % 2 ? 'petal p1' : 'petal p2'));
      el.style.left = x + 'px'; el.style.top = y + 'px';
      document.body.appendChild(el);
      const ang = Math.random() * Math.PI * 2, dist = 120 + Math.random() * 220;
      const dx = Math.cos(ang) * dist, dy = Math.sin(ang) * dist * .8 - 40;
      const rot = (Math.random() * 2 - 1) * 320, sc = .7 + Math.random() * .6;
      const an = el.animate([
        { transform: 'translate(-50%,-50%) translate(0,0) rotate(0deg) scale(.3)', opacity: 0 },
        { transform: `translate(-50%,-50%) translate(${dx * .25}px,${dy * .25}px) rotate(${rot * .2}deg) scale(${sc})`, opacity: 1, offset: .12 },
        { transform: `translate(-50%,-50%) translate(${dx}px,${dy}px) rotate(${rot * .7}deg) scale(${sc})`, opacity: 1, offset: .55 },
        { transform: `translate(-50%,-50%) translate(${dx * 1.15}px,${dy + 140}px) rotate(${rot}deg) scale(${sc * .9})`, opacity: 0 }
      ], { duration: 1300 + Math.random() * 600, easing: 'cubic-bezier(.2,.65,.35,1)', fill: 'forwards' });
      an.onfinish = () => el.remove();
    }
  };

  /* ---------- clicking a card ---------- */
  root.querySelectorAll('.hang').forEach(a => a.addEventListener('click', e => {
    if (leaving || e.ctrlKey || e.metaKey || e.shiftKey || e.button) return;            // new tab: plain link
    if (still) return;                                                                 // reduced motion: plain link, no effects
    e.preventDefault(); leaving = true;
    const href = a.href;
    burst(a);
    if (a.hasAttribute('data-walk') && frame && video) walkIn(href);
    else {                                                                             // "I own a property": same goodbye as the guest card
      root.classList.add('leaving');                                                   // the welcome text and cards fade away
      setTimeout(() => { location.href = href; }, 650);                                // let the petals fly, then open the page (sign-in first if needed)
    }
  }));

  /* ---------- I'm a guest: everything fades, the arch fills the screen and the walk plays right here,
     then the Guest site opens on the walk's last frame and it settles into its hero (hero.js, startWalkMode) ---------- */
  function walkIn(href) {
    const handOff = (at) => {
      try { sessionStorage.setItem('sk_walk', JSON.stringify({ t: Date.now(), at: at })); sessionStorage.setItem('sk_splash', '1'); } catch (err) { /* plain open */ }
      location.href = href;
    };
    root.classList.add('leaving');                                   // welcome text, shade, garland and cards fade out (.35 s)
    // Grow the arch to full screen without re-laying out the page every frame (that is what made it stutter):
    // the frame becomes full screen at once, clipped to where the arch was, and its pictures are scaled to look exactly
    // as they did; then only clip-path and transform animate, which the graphics card does smoothly.
    const r = frame.getBoundingClientRect(), W = window.innerWidth, H = window.innerHeight;
    Object.assign(frame.style, { position: 'fixed', left: '0px', top: '0px', width: '100vw', height: '100vh', zIndex: 99990, margin: 0 });
    document.body.appendChild(frame);                                // above Odoo's header and everything else
    frame.classList.add('go');                                       // the walk video may show now (under the garden)
    document.documentElement.classList.add('sk-full');               // hide scrollbars, like the Guest site does during the walk
    const s0 = Math.max(r.width / 1920, r.height / 1080), s1 = Math.max(W / 1920, H / 1080);
    const dx = r.left + r.width / 2 - W / 2, dy = r.top + r.height / 2 - H / 2;
    const from = `translate(${dx}px,${dy}px) scale(${s0 / s1})`;
    const clip = `inset(${Math.max(0, r.top)}px ${Math.max(0, W - r.right)}px ${Math.max(0, H - r.bottom)}px ${Math.max(0, r.left)}px)`;
    const grow = { duration: 900, delay: 120, easing: 'cubic-bezier(.4,0,.2,1)', fill: 'both' };
    if (frame.animate) {
      frame.animate([{ clipPath: clip }, { clipPath: 'inset(0px 0px 0px 0px)' }], grow);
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
    }, 350);                                                          // we start walking while the arch grows to full screen
    setTimeout(() => { if (!video.currentTime) fallback(); }, 6500);  // never stalls
    setTimeout(done, 14000);
  }
  // coming back with the browser's Back button: show the page again
  window.addEventListener('pageshow', ev => { if (ev.persisted) location.reload(); });

  /* ---------- hanging cards (over the arch): scale the 1180 px stage to fit the screen (phones use the stacked layout in CSS) ---------- */
  const wrap = root.querySelector('.sk-stage-wrap'), stage = root.querySelector('.sk-stage');
  const fit = () => {
    if (!wrap || !stage) return;
    if (window.innerWidth < 720) { stage.style.transform = ''; wrap.style.height = ''; return; }
    const cs = getComputedStyle(wrap);
    const avail = wrap.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    // fit the width, and the height left on the arch under the welcome text, so it all fits on one screen
    const arch = root.querySelector('.sk-arch'), top = root.querySelector('.sk-arch-top');
    const room = Math.max(760, window.innerHeight - 80) - (top ? top.offsetHeight : 0) - 44 + 22 - 30;
    const k = Math.max(0.55, Math.min(1, avail / 1180, room / 430));
    stage.style.transform = 'translateX(' + Math.max(0, (avail - 1180 * k) / 2) + 'px) scale(' + k + ')';
    wrap.style.height = Math.ceil(430 * k) + 'px';
  };
  fit(); window.addEventListener('resize', fit);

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
