/* Sukoon montage: clips crossfade one after another.  Plain JS, no libraries.
   Each .slide has data-clip="file.mp4" (a file in img/clips/).  If the file is missing the slide stays a pink card with its caption.
   Runs only while on screen; pauses on hover; one still slide for people who prefer reduced motion. */
(function () {
  'use strict';
  const stage = document.getElementById('stage');
  if (!stage) return;
  const BASE = (() => { try { const s = document.currentScript && document.currentScript.src; return s ? s.replace(/js\/montage\.js.*$/, '') : '/sukoon_booking/static/frontend/'; } catch (e) { return '/sukoon_booking/static/frontend/'; } })();
  const DUR = 5500;                                              // milliseconds each slide stays
  const slides = [...stage.querySelectorAll('.slide')];
  const dotsBox = document.getElementById('dots');
  const still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let i = 0, timer = 0, paused = false, visible = false;

  // build the clips (only the ones that exist will show)
  slides.forEach(s => {
    const f = s.dataset.clip; if (!f) return;
    const v = document.createElement('video');
    v.muted = true; v.loop = true; v.playsInline = true; v.preload = 'none'; v.setAttribute('aria-hidden', 'true');
    v.setAttribute('muted', ''); v.setAttribute('playsinline', '');
    v.addEventListener('error', () => v.remove());
    v.dataset.src = BASE + 'img/clips/' + f;
    s.prepend(v);
  });
  const dots = slides.map((_, k) => {
    const b = document.createElement('button'); b.type = 'button'; b.setAttribute('aria-label', 'Show clip ' + (k + 1));
    b.addEventListener('click', () => { go(k); restart(); });
    dotsBox.appendChild(b); return b;
  });
  stage.style.setProperty('--dur', DUR + 'ms');

  function play(s) {
    const v = s.querySelector('video'); if (!v) return;
    if (!v.src && v.dataset.src) v.src = v.dataset.src;
    v.currentTime = 0; const p = v.play(); if (p && p.catch) p.catch(() => {});
  }
  function go(k) {
    i = (k + slides.length) % slides.length;
    slides.forEach((s, n) => {
      s.classList.toggle('on', n === i);
      const v = s.querySelector('video'); if (v && n !== i) v.pause();
    });
    dots.forEach((d, n) => { d.classList.remove('on'); d.classList.toggle('done', n < i); });
    void dots[i].offsetWidth; dots[i].classList.add('on');          // restart the little progress bar
    play(slides[i]);
  }
  function restart() { clearTimeout(timer); if (!still && visible && !paused) timer = setTimeout(() => { go(i + 1); restart(); }, DUR); }

  stage.addEventListener('mouseenter', () => { paused = true; clearTimeout(timer); });
  stage.addEventListener('mouseleave', () => { paused = false; go(i); restart(); });
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) { go(i); restart(); } else { clearTimeout(timer); const v = slides[i].querySelector('video'); if (v) v.pause(); } }, { threshold: .25 }).observe(stage);
  } else { visible = true; go(0); restart(); }
  go(0);
})();
