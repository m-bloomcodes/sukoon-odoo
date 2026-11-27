/* Sukoon guest front end – plain JavaScript
   It talks to the Odoo application layer through /sukoon/api/* (JSON).
   To run it from another server set window.SUKOON_API = 'http://localhost:8069' before this script. */
const API = window.SUKOON_API || '';
const app = document.getElementById('app');
let map = null, timer = null;
let cfg = { types: [], today: new Date().toISOString().slice(0, 10) };

/* ---------- helpers ---------- */
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = (n, cur) => `${esc(cur)} ${Number(n).toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
const qs = o => Object.entries(o).filter(([, v]) => v !== '' && v != null).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&');
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const iso = d => d.toISOString().slice(0, 10);
const parse = s => new Date(s + 'T00:00:00Z');
const addDays = (s, n) => { const d = parse(s); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
const diff = (a, b) => Math.round((parse(b) - parse(a)) / 864e5);
const short = s => parse(s).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
const range = (a, b) => { const x = short(a).split(' '), y = short(b).split(' '); return x[0] === y[0] ? `${x[0]} ${x[1]}–${y[1]}` : `${short(a)}–${short(b)}`; };
const photo = p => `${API}${p.image}`;
const alertBox = (t, m) => `<div class="alert ${t}" role="alert">${esc(m)}</div>`;
const showError = (box, e) => { box.innerHTML = alertBox('err', e.message || e); box.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); };
const steps = n => `<div class="crumbs">${['1 · Property', '2 · Choose dates', '3 · Sign & pay', '4 · Confirmed'].map((t, i) => `<span class="${i + 1 < n ? 'done' : i + 1 === n ? 'on' : ''}">${t}</span>`).join('')}</div>`;

async function api(path, body) {
  const opt = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  let r;
  try { r = await fetch(API + '/sukoon/api' + path, opt); } catch (e) { throw new Error('Cannot reach the server. Is Odoo running?'); }
  const data = await r.json().catch(() => ({ ok: false, error: 'Unexpected server response.' }));
  if (!data.ok) throw new Error(data.error || 'Something went wrong.');
  if (data.booking) whenVisitor(() => rememberBooking(data.booking));
  if (data.reservation) whenVisitor(() => rememberReservation(data.reservation));
  return data;
}
/* This browser remembers only trips booked WITHOUT an account, so a visitor can find them again under My trips.
   Trips booked while signed in are never kept on the device: they show only when signed in (from the account),
   so the next person on a shared computer never sees them. */
const whenVisitor = fn => meReady.then(() => { if (ME.role === 'visitor') fn(); });
function rememberBooking(b) {
  try {
    const k = 'sk_trips', l = JSON.parse(localStorage.getItem(k) || '[]').filter(x => x.id !== b.id);
    l.unshift({ id: b.id, token: b.token, name: b.name, property: b.property, property_id: b.property_id, check_in: b.check_in, check_out: b.check_out, total: b.total, currency: b.currency, state: b.state, state_label: b.state_label, refund_amount: b.refund_amount });
    localStorage.setItem(k, JSON.stringify(l.slice(0, 20)));
  } catch (e) { /* storage unavailable – fine */ }
}
/* reservations made on this device are kept too: held ones can be paid later, cancelled/expired ones show under Cancelled */
function rememberReservation(r) {
  try {
    const k = 'sk_holds', l = JSON.parse(localStorage.getItem(k) || '[]').filter(x => x.id !== r.id);
    if (r.state !== 'confirmed') l.unshift({ kind: 'reservation', id: r.id, token: r.token, name: r.name, property: r.property, property_id: r.property_id, check_in: r.check_in, check_out: r.check_out, total: r.total, currency: r.currency, state: r.state, live: r.live, hold_expiry: r.hold_expiry });
    localStorage.setItem(k, JSON.stringify(l.slice(0, 20)));
  } catch (e) { /* storage unavailable – fine */ }
}

/* search state, kept for the session */
const defaults = () => ({ destination: '', check_in: addDays(cfg.today, 14), nights: 3, guests: 2, types: [], amen: [], only: false, sort: 'rec' });
let S = (() => { try { return { ...defaults(), ...JSON.parse(sessionStorage.getItem('sk_state') || '{}') }; } catch (e) { return defaults(); } })();
const saveState = () => { try { sessionStorage.setItem('sk_state', JSON.stringify(S)); } catch (e) { /* ignore */ } };
const checkOut = () => addDays(S.check_in, S.nights);

/* ---------- splash ---------- */
(function splash() {
  const el = $('#splash'); let seen = false;
  try { seen = sessionStorage.getItem('sk_splash'); sessionStorage.setItem('sk_splash', '1'); } catch (e) { /* ignore */ }
  if (seen) { el.remove(); return; }
  setTimeout(() => { el.classList.add('gone'); setTimeout(() => el.remove(), 700); }, 1500);
})();

/* ---------- header: show the signed-in name and a Sign out link (stays "Sign in" if nobody is logged in) ---------- */
let ME = { role: 'visitor' };                       // who is signed in (filled by authLink below)
/* a report needs a signed-in guest: for visitors the link goes to the sign-in page, then on to the report form */
const signInFirst = el => { if (el) el.href = '/web/login?redirect=' + encodeURIComponent(el.getAttribute('href')); };
const loginUrl = () => '/web/login?redirect=' + encodeURIComponent(location.pathname + location.search + location.hash);
/* once: older versions also kept trips booked while signed in on the device, so clear what they saved */
function forgetOldDeviceTrips() {
  try {
    if (localStorage.getItem('sk_trips_v') === '2') return;
    localStorage.removeItem('sk_trips'); localStorage.removeItem('sk_holds'); localStorage.setItem('sk_trips_v', '2');
  } catch (e) { /* storage unavailable – fine */ }
}
const meReady = (async function authLink() {
  // who is signed in decides which tabs show: owners also see "List your property" and "My properties"
  // (the server answers from /sukoon/api/me). Everyone sees "Report an issue"; visitors sign in first.
  const a = $('#auth');
  const showTabs = role => $$('.top nav [data-for]').forEach(x => { x.hidden = !x.dataset.for.split(' ').includes(role); });
  try {
    const me = await (await fetch(API + '/sukoon/api/me', { credentials: 'same-origin' })).json();
    ME = me && me.role ? me : ME;
    forgetOldDeviceTrips();
    showTabs(ME.role);
    if (ME.role === 'visitor') signInFirst($('#reportlink'));
    if (a && ME.role === 'visitor') { a.href = loginUrl(); a.addEventListener('click', () => { a.href = loginUrl(); }); }
    if (!a || ME.role === 'visitor') return;
    const who = document.createElement('span');
    who.textContent = me.name || 'Signed in';
    who.style.cssText = 'margin-right:12px;font-weight:600;color:var(--plum-900)';
    a.before(who);
    a.textContent = 'Sign out';
    a.href = '/web/session/logout?redirect=' + encodeURIComponent(location.pathname);
  } catch (e) { forgetOldDeviceTrips(); showTabs('visitor'); signInFirst($('#reportlink')); /* not signed in or unreachable: keep the Sign in button */ }
})();
window.SukoonWho = meReady.then(() => ME.role);       // hero.js: staff opening Stays skip the guests' walk animation

/* ---------- router ---------- */
async function route() {
  clearInterval(timer);
  if (window.SukoonHero) SukoonHero.unmount();
  if (map) { map.remove(); map = null; }
  const [, page, a, b] = location.hash.split('/');
  $$('.top nav a').forEach(x => x.classList.toggle('on', (x.dataset.nav === 'stays' && (!page || page === 'property')) || (x.dataset.nav === 'trips' && page === 'trips')));
  window.scrollTo(0, 0);
  if (!page) { app.innerHTML = ''; showHeroShell(); } else app.innerHTML = '<div class="loading">Preparing your stay…</div>';
  try {
    if (!cfg.loaded) { cfg = { ...(await api('/config')), loaded: true }; if (!sessionStorage.getItem('sk_state')) S = defaults(); }
    if (!page) return await viewStays();
    if (page === 'property') return await viewProperty(+a);
    if (page === 'reservation') return await viewReservation(+a, b);
    if (page === 'booking') return await viewBooking(+a, b);
    if (page === 'trips') return await viewTrips();
    app.innerHTML = '<div class="wrap empty">Page not found.</div>';
  } catch (e) { app.innerHTML = `<div class="wrap center">${alertBox('err', e.message)}<a class="btn ghost" href="#/">Back to stays</a></div>`; }
}
window.addEventListener('hashchange', route);

/* ---------- Stays: search + results ---------- */
/* The Stays hero is drawn straight away, before the server answers, so the arch walk hand-off never waits on Odoo.
   The search filters and results fill in underneath once /config has loaded. */
const HERO_HTML = `
  <section class="hero" id="hero" aria-label="Welcome to Sukoon">
    <div class="hero-scene" aria-hidden="true"></div>
    <div class="hero-content">
      <p class="px">Holiday homes in Dubai</p>
      <h1>Stay Where the Petals Fall</h1>
      <p class="hero-sub">Calm, beautifully kept homes across Dubai, booked in minutes.</p>
      <button class="btn hero-cta" type="button" data-hero-cta>Find your stay</button>
    </div>
  </section>
`;
function showHeroShell() {
  if ($('#hero')) return;
  app.innerHTML = HERO_HTML + '<div id="stays-rest"><div class="loading">Preparing your stay…</div></div>';
  if (window.SukoonHero) SukoonHero.mount($('#hero'));
}

async function viewStays() {
  showHeroShell();                                                    // the hero may already be on screen (see route)
  $('#stays-rest').innerHTML = `
  <div class="wrap"><div class="stays">
    <aside class="filters" aria-label="Filters">
      <div><label for="dest">Destination or stay</label><input id="dest" placeholder="City, region or hotel" value="${esc(S.destination)}"></div>
      <div><span class="lbl">Dates</span><div class="stack">
        <div class="stepper"><span class="name">Check-in</span><div class="ctl"><button data-s="ci-" aria-label="Earlier">−</button><input class="val" type="date" id="ci" min="${cfg.today}" value="${S.check_in}" aria-label="Check-in date"><button data-s="ci+" aria-label="Later">+</button></div></div>
        <div class="stepper"><span class="name">Nights</span><div class="ctl"><button data-s="n-" aria-label="Fewer nights">−</button><span class="val" id="nv">${S.nights}</span><button data-s="n+" aria-label="More nights">+</button></div></div>
      </div></div>
      <div><span class="lbl">Guests</span><div class="stepper"><span></span><div class="ctl"><button data-s="g-" aria-label="Fewer guests">−</button><span class="val" id="gv">${S.guests} guest${S.guests > 1 ? 's' : ''}</span><button data-s="g+" aria-label="More guests">+</button></div></div></div>
      <div><span class="lbl">Property type</span><div class="chips" id="types">${cfg.types.map(([v, l]) => `<button class="chip-btn ${S.types.includes(v) ? 'on' : ''}" data-t="${v}">${esc(l)}s</button>`).join('')}</div></div>
      ${(cfg.amenities || []).length ? `<div><span class="lbl">Amenities</span><div class="chips" id="amen">${cfg.amenities.map(([v, l]) => `<button class="chip-btn ${S.amen.includes(v) ? 'on' : ''}" data-a="${v}">${esc(l)}</button>`).join('')}</div></div>` : ''}
      <label class="check"><input type="checkbox" id="only" ${S.only ? 'checked' : ''}> Available for my dates only</label>
      <button class="linkbtn" id="clear">Clear filters</button>
    </aside>
    <section>
      <div class="results-head">
        <div><p class="px">Search results</p><h1 id="count">…</h1></div>
        <div class="sort"><button class="btn ghost sm" id="maptoggle">Show map</button><label for="sort" style="margin:0">Sort by</label>
          <select id="sort">${[['rec', 'Recommended'], ['pl', 'Price: low to high'], ['ph', 'Price: high to low'], ['rt', 'Guest rating']].map(([v, l]) => `<option value="${v}" ${S.sort === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      </div>
      <div id="msg"></div><div id="mapbox" hidden></div><div id="results" class="grid"></div>
    </section></div></div>`;

  const rerun = () => { saveState(); load(); };
  $('#dest').addEventListener('input', debounce(() => { S.destination = $('#dest').value; rerun(); }, 350));
  $('#ci').addEventListener('change', e => { if (e.target.value) { S.check_in = e.target.value < cfg.today ? cfg.today : e.target.value; sync(); rerun(); } });
  $$('.filters [data-s]').forEach(b => b.addEventListener('click', () => {
    const k = b.dataset.s;
    if (k === 'ci-') S.check_in = addDays(S.check_in, -1) < cfg.today ? cfg.today : addDays(S.check_in, -1);
    if (k === 'ci+') S.check_in = addDays(S.check_in, 1);
    if (k === 'n-') S.nights = Math.max(1, S.nights - 1);
    if (k === 'n+') S.nights = Math.min(30, S.nights + 1);
    if (k === 'g-') S.guests = Math.max(1, S.guests - 1);
    if (k === 'g+') S.guests = Math.min(20, S.guests + 1);
    sync(); rerun();
  }));
  $$('#types .chip-btn').forEach(b => b.addEventListener('click', () => {
    const t = b.dataset.t; S.types = S.types.includes(t) ? S.types.filter(x => x !== t) : [...S.types, t]; b.classList.toggle('on'); rerun();
  }));
  $$('#amen .chip-btn').forEach(b => b.addEventListener('click', () => {      // a stay must have every amenity picked
    const a = +b.dataset.a; S.amen = S.amen.includes(a) ? S.amen.filter(x => x !== a) : [...S.amen, a]; b.classList.toggle('on'); rerun();
  }));
  $('#only').addEventListener('change', e => { S.only = e.target.checked; rerun(); });
  $('#sort').addEventListener('change', e => { S.sort = e.target.value; rerun(); });
  $('#clear').addEventListener('click', () => { S = defaults(); saveState(); viewStays(); });
  $('#maptoggle').addEventListener('click', () => {
    const box = $('#mapbox'); box.hidden = !box.hidden; $('#maptoggle').textContent = box.hidden ? 'Show map' : 'Hide map';
    if (!box.hidden) drawMap(lastList); else if (map) { map.remove(); map = null; }
  });
  function sync() { $('#ci').value = S.check_in; $('#nv').textContent = S.nights; $('#gv').textContent = `${S.guests} guest${S.guests > 1 ? 's' : ''}`; }
  await load();
}
let lastList = [];
async function load() {
  const box = $('#results'); if (!box) return;
  try {
    const { properties } = await api('/properties?' + qs({ destination: S.destination, check_in: S.check_in, check_out: checkOut(), guests: S.guests, include_unavailable: 1 }));
    let list = properties;
    if (S.types.length) list = list.filter(p => S.types.includes(p.type));
    if (S.amen.length) list = list.filter(p => S.amen.every(a => (p.amenities || []).some(x => x.id === a)));
    if (S.only) list = list.filter(p => p.available !== false);
    const cmp = { rec: (a, b) => (b.available === true) - (a.available === true) || b.rating - a.rating, pl: (a, b) => a.price - b.price, ph: (a, b) => b.price - a.price, rt: (a, b) => b.rating - a.rating }[S.sort];
    list = [...list].sort(cmp); lastList = list;
    $('#count').textContent = `${list.length} stay${list.length === 1 ? '' : 's'} found`;
    $('#msg').innerHTML = '';
    box.innerHTML = list.length ? list.map(p => card(p)).join('') : '<div class="empty" style="grid-column:1/-1">No stays match yet. Try other dates or clear a filter.</div>';
    $$('.pcard', box).forEach(c => { const go = () => { location.hash = `#/property/${c.dataset.id}`; }; c.addEventListener('click', go); c.addEventListener('keydown', e => e.key === 'Enter' && go()); });
    if (!$('#mapbox').hidden) drawMap(list);
  } catch (e) { showError($('#msg'), e); }
}
function card(p) {
  const av = p.available === true ? `<div class="avail yes">Available ${range(S.check_in, checkOut())}</div>`
    : p.available === false ? '<div class="avail no">Unavailable for your dates</div>' : '<div class="avail"></div>';
  return `<article class="pcard ${p.available === false ? 'dim' : ''}" data-id="${p.id}" tabindex="0" aria-label="${esc(p.name)}">
    <div class="ph"><img src="${photo(p)}" alt="${esc(p.name)}" loading="lazy"></div>
    <p class="px tag">${esc(p.type_label)}s · ${esc(p.area)}</p>
    <h3>${esc(p.name)}</h3>
    <div class="meta">★ ${p.rating ? p.rating.toFixed(1) : 'New'} · ${p.bedrooms} bedroom${p.bedrooms > 1 ? 's' : ''} · sleeps ${p.max_guests}</div>
    ${av}
    <div class="foot2"><span class="price"><b>${money(p.price, p.currency)}</b> / night</span><span class="btn sm">View</span></div></article>`;
}
function drawMap(list) {
  const box = $('#mapbox'); if (!box) return;
  if (typeof L === 'undefined') { box.innerHTML = '<div class="empty">Map unavailable offline.</div>'; return; }
  if (map) { map.remove(); map = null; }
  map = L.map('mapbox').setView([25.1972, 55.2744], 10);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { attribution: '© OpenStreetMap contributors', maxZoom: 19 }).addTo(map);
  const pts = [];
  list.filter(p => p.lat && p.lng).forEach(p => {
    L.marker([p.lat, p.lng]).addTo(map).bindPopup(`<b>${esc(p.name)}</b><br>${money(p.price, p.currency)} / night<br><a href="#/property/${p.id}">View stay</a>`);
    pts.push([p.lat, p.lng]);
  });
  if (pts.length) map.fitBounds(pts, { padding: [40, 40], maxZoom: 12 });
}
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }

/* ---------- Property: details, availability calendar, reserve ---------- */
/* ---------- deposit card: checked here in the browser; only the brand and last 4 digits are sent to Odoo ---------- */
const cardDigits = v => (v || '').replace(/\D/g, '');
const cardBrand = d => /^4/.test(d) ? 'Visa' : /^(5[1-5]|2[2-7])/.test(d) ? 'Mastercard' : /^3[47]/.test(d) ? 'Amex' : 'Card';
const luhnOk = d => { let s = 0; for (let i = 0; i < d.length; i++) { let n = +d[d.length - 1 - i]; if (i % 2) { n *= 2; if (n > 9) n -= 9; } s += n; } return s % 10 === 0; };
function cardCheck() {
  const d = cardDigits($('#cn').value), [mm, yy] = ($('#cx').value || '').split('/').map(x => +x), cvc = cardDigits($('#cv').value);
  if (d.length < 13 || d.length > 19 || !luhnOk(d)) return { error: 'Please enter a valid card number for the deposit.' };
  const now = new Date(), endOfMonth = new Date(2000 + yy, mm, 1);           // valid until the end of the expiry month
  if (!(mm >= 1 && mm <= 12) || !yy || endOfMonth <= now) return { error: 'Please enter a valid card expiry date (MM/YY).' };
  if (cvc.length < 3 || cvc.length > 4) return { error: 'Please enter the 3 or 4 digit CVC.' };
  return { brand: cardBrand(d), last4: d.slice(-4) };
}
function cardInputs() {
  $('#cn').addEventListener('input', e => { const d = cardDigits(e.target.value).slice(0, 19); e.target.value = d.replace(/(.{4})/g, '$1 ').trim(); });
  $('#cx').addEventListener('input', e => { const d = cardDigits(e.target.value).slice(0, 4); e.target.value = d.length > 2 ? d.slice(0, 2) + '/' + d.slice(2) : d; });
  $('#cv').addEventListener('input', e => { e.target.value = cardDigits(e.target.value).slice(0, 4); });
}

/* ---------- photo slideshow on the property page: the main photo, then the gallery (bedroom, kitchen, pool, ...) ---------- */
function galleryHtml(p) {
  const slides = [{ src: photo(p), label: '' }, ...(p.gallery || []).map(g => ({ src: API + g.src, label: g.label }))];
  if (slides.length === 1) return `<img class="hero" src="${slides[0].src}" alt="${esc(p.name)}">`;
  return `<div class="gal" id="gal" tabindex="0" role="region" aria-roledescription="carousel" aria-label="Photos of ${esc(p.name)}">
      <div class="gal-track">${slides.map((s, i) => `<figure class="gal-slide" aria-label="${i + 1} of ${slides.length}${s.label ? ': ' + esc(s.label) : ''}">
        <img src="${s.src}" alt="${esc(s.label || p.name)}" ${i > 1 ? 'loading="lazy"' : ''}>${s.label ? `<figcaption>${esc(s.label)}</figcaption>` : ''}</figure>`).join('')}</div>
      <button type="button" class="gal-nav prev" aria-label="Previous photo">‹</button>
      <button type="button" class="gal-nav next" aria-label="Next photo">›</button>
    </div>
    <div class="gal-dots" role="tablist">${slides.map((s, i) => `<button type="button" role="tab" aria-label="Photo ${i + 1}${s.label ? ': ' + esc(s.label) : ''}" data-i="${i}"></button>`).join('')}</div>`;
}
function startGallery() {
  const gal = $('#gal'); if (!gal) return;
  const track = $('.gal-track', gal), dots = $$('.gal-dots button'), n = dots.length;
  const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;   // no auto-slide for people who turn motion off
  let i = 0, timer = null, paused = false;
  const show = k => { i = (k + n) % n; track.style.transform = `translateX(-${i * 100}%)`;
    dots.forEach((d, j) => { d.classList.toggle('on', j === i); d.setAttribute('aria-selected', j === i); }); };
  const stop = () => { clearInterval(timer); timer = null; };
  const play = () => { stop(); if (!still && !paused) timer = setInterval(() => {
    if (!document.body.contains(gal)) return stop();                            // left the page
    show(i + 1); }, 4500); };
  const go = k => { show(k); play(); };                                         // a click restarts the 4.5 s wait
  $('.prev', gal).addEventListener('click', () => go(i - 1));
  $('.next', gal).addEventListener('click', () => go(i + 1));
  dots.forEach(d => d.addEventListener('click', () => go(+d.dataset.i)));
  gal.addEventListener('keydown', e => { if (e.key === 'ArrowLeft') go(i - 1); if (e.key === 'ArrowRight') go(i + 1); });
  gal.addEventListener('mouseenter', () => { paused = true; stop(); });        // pause while looking
  gal.addEventListener('mouseleave', () => { paused = false; play(); });
  let x0 = null;                                                                 // swipe on phones
  gal.addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
  gal.addEventListener('touchend', e => { if (x0 === null) return; const dx = e.changedTouches[0].clientX - x0; x0 = null;
    if (Math.abs(dx) > 40) go(dx < 0 ? i + 1 : i - 1); });
  show(0); play();
}

async function viewProperty(id) {
  let p = (await api(`/property/${id}?` + qs({ check_in: S.check_in, check_out: checkOut() }))).property;
  const booked = new Set(p.booked);
  let month = S.check_in.slice(0, 7) + '-01';
  app.innerHTML = `${steps(2)}<div class="wrap"><a class="back" href="#/">← Back to stays</a>
    <div class="prop">
      <div>
        ${galleryHtml(p)}
        <p class="px">${esc(p.type_label)} · ${esc(p.area)}</p>
        <h1>${esc(p.name)}</h1>
        <p class="sub">★ ${p.rating ? p.rating.toFixed(1) : 'New'} guest rating · ${p.bedrooms} bedroom${p.bedrooms > 1 ? 's' : ''} · sleeps ${p.max_guests}${p.size_sqm ? ' · ' + p.size_sqm + ' sqm' : ''}</p>
        <p>${esc(p.description)}</p>
        <div class="amen">${(p.amenities || []).map(a => `<span class="pill">${esc(a.name)}</span>`).join('')}<span class="pill">Free cancellation request up to ${p.cancellation_window} days before</span></div>
        <div class="cal"><div class="cal-head"><h2 id="mt"></h2><div class="nav"><button id="pm" aria-label="Previous month">‹</button><button id="nm" aria-label="Next month">›</button></div></div>
          <p class="meta" style="margin:0;color:var(--muted)">Pick your check-in day</p><div class="cal-grid" id="cg"></div>
          <div class="legend"><span><i style="background:var(--plum)"></i>Your stay</span><span><i style="background:#fff"></i>Available</span><span><i style="background:var(--pink)"></i>Booked</span></div></div>
      </div>
      <aside class="reserve"><form id="rf" class="stack" novalidate>
        <div class="big">${money(p.price, p.currency)} <small>/ night</small></div>
        <div class="two-col"><div><span class="lbl">Check-in</span><div class="v" id="vci"></div></div><div><span class="lbl">Check-out</span><div class="v" id="vco"></div></div></div>
        <div class="stepper"><b>Nights</b><div class="ctl"><button type="button" data-p="n-" aria-label="Fewer nights">−</button><span class="val" id="vn"></span><button type="button" data-p="n+" aria-label="More nights">+</button></div></div>
        <div class="stepper"><b>Guests</b><div class="ctl"><button type="button" data-p="g-" aria-label="Fewer guests">−</button><span class="val" id="vg"></span><button type="button" data-p="g+" aria-label="More guests">+</button></div></div>
        <hr class="sep"><div id="quote"></div><hr class="sep">
        <div><label for="fn">Full name</label><input id="fn" name="name" autocomplete="name"></div>
        <div><label for="fe">Email</label><input id="fe" name="email" type="email" autocomplete="email"></div>
        <div><label for="fp">Phone</label><input id="fp" name="phone" autocomplete="tel"></div>
        <hr class="sep"><span class="lbl">Card for the deposit</span>
        <div><label for="cn">Card number</label><input id="cn" inputmode="numeric" autocomplete="cc-number" placeholder="1234 5678 9012 3456"></div>
        <div class="two-col"><div><label for="cx">Expiry</label><input id="cx" inputmode="numeric" autocomplete="cc-exp" placeholder="MM/YY"></div>
          <div><label for="cv">CVC</label><input id="cv" inputmode="numeric" autocomplete="cc-csc" placeholder="123"></div></div>
        <p class="finep">${cfg.simulated_payments ? 'Demo payment mode: no real card is used. Try 4242 4242 4242 4242.' : 'Stripe test mode: use 4242 4242 4242 4242, any future date, any CVC.'}</p>
        <button class="btn block" id="rbtn">Reserve</button><div id="rmsg"></div>
        <p class="finep">A refundable deposit is held on your card – you are not charged until you confirm.</p>
        <p class="finep" id="whoami"></p>
      </form></aside>
    </div></div>`;

  // no account needed to book. Signed in: details are filled in and the trip is saved to the account.
  meReady.then(() => {
    const w = $('#whoami'); if (!w) return;
    if (ME.role === 'visitor') { w.innerHTML = `No account needed. <a href="${loginUrl()}">Sign in</a> to keep your trips on every device.`; return; }
    if (!$('#fn').value) $('#fn').value = ME.full_name || '';
    if (!$('#fe').value) $('#fe').value = ME.email || '';
    if (!$('#fp').value) $('#fp').value = ME.phone || '';
    w.textContent = `Booking as ${ME.full_name || ME.name}. This trip will be saved to your account.`;
  });
  const free = () => { for (let i = 0; i < S.nights; i++) if (booked.has(addDays(S.check_in, i))) return false; return true; };
  const guests = () => { S.guests = Math.min(Math.max(1, S.guests), p.max_guests); return S.guests; };
  function paint() {
    saveState(); guests();
    $('#vci').textContent = short(S.check_in); $('#vco').textContent = short(checkOut());
    $('#vn').textContent = S.nights; $('#vg').textContent = S.guests;
    const nights = S.nights, total = p.price * nights, dep = Math.round(total * 0.2 * 100) / 100, ok = free();
    $('#quote').innerHTML = ok ? `<div class="row"><span>${money(p.price, p.currency)} × ${nights} night${nights > 1 ? 's' : ''}</span><span>${money(total, p.currency)}</span></div>
      <div class="row total"><span>Total</span><span>${money(total, p.currency)}</span></div>
      <div class="row good"><span>Deposit held now (not charged)</span><span>${money(dep, p.currency)}</span></div>` : alertBox('err', 'Sorry, some of these nights are already booked.');
    $('#rbtn').disabled = !ok; calendar();
  }
  function calendar() {
    const d = parse(month), y = d.getUTCFullYear(), m = d.getUTCMonth();
    $('#mt').textContent = d.toLocaleDateString('en-US', { month: 'long', year: 'numeric', timeZone: 'UTC' });
    const first = (new Date(Date.UTC(y, m, 1)).getUTCDay() + 6) % 7, days = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
    let h = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map(x => `<div class="dow">${x}</div>`).join('') + '<span class="blank"></span>'.repeat(first);
    for (let i = 1; i <= days; i++) {
      const s = iso(new Date(Date.UTC(y, m, i))), sel = s >= S.check_in && s < checkOut(), past = s < cfg.today, bk = booked.has(s);
      h += `<button type="button" class="d ${sel ? 'sel' : bk ? 'bk' : past ? 'off' : ''}" data-d="${s}" ${past || bk ? 'disabled' : ''} aria-label="${s}${bk ? ' booked' : ''}">${i}</button>`;
    }
    $('#cg').innerHTML = h;
    $$('#cg .d').forEach(b => b.addEventListener('click', () => { S.check_in = b.dataset.d; paint(); }));
  }
  $('#pm').onclick = () => { const d = parse(month); d.setUTCMonth(d.getUTCMonth() - 1); if (iso(d) >= cfg.today.slice(0, 7) + '-01') { month = iso(d); calendar(); } };
  $('#nm').onclick = () => { const d = parse(month); d.setUTCMonth(d.getUTCMonth() + 1); month = iso(d); calendar(); };
  $$('[data-p]').forEach(b => b.addEventListener('click', () => {
    const k = b.dataset.p; if (k === 'n-') S.nights = Math.max(1, S.nights - 1); if (k === 'n+') S.nights = Math.min(30, S.nights + 1);
    if (k === 'g-') S.guests = Math.max(1, S.guests - 1); if (k === 'g+') S.guests = Math.min(p.max_guests, S.guests + 1); paint();
  }));
  $('#rf').addEventListener('submit', async e => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    if (!f.name.trim() || !/\S+@\S+/.test(f.email)) return showError($('#rmsg'), 'Please enter your name and a valid email.');
    const card = cardCheck(); if (card.error) return showError($('#rmsg'), card.error);
    $('#rbtn').disabled = true; $('#rbtn').textContent = 'Holding deposit…';
    try {
      // the card inputs have no "name", so the full number, expiry and CVC are never sent: only brand + last 4
      const { reservation: r } = await api('/reserve', { property_id: id, check_in: S.check_in, check_out: checkOut(), guests: S.guests, ...f,
                                                          card_brand: card.brand, card_last4: card.last4 });
      location.hash = `#/reservation/${r.id}/${r.token}`;
    } catch (err) { showError($('#rmsg'), err); $('#rbtn').disabled = false; $('#rbtn').textContent = 'Reserve'; }
  });
  cardInputs();
  startGallery();
  paint();
}

/* ---------- Reservation: sign agreement + pay ---------- */
async function viewReservation(id, token) {
  const { reservation: r } = await api(`/reservation/${id}?token=${encodeURIComponent(token)}`);
  const held = r.state === 'held' && r.live;
  app.innerHTML = `${steps(3)}<div class="wrap center"><p class="px">Reservation ${esc(r.name)}</p><h1>Sign &amp; Pay</h1>
    <div class="panel kv"><h3>${esc(r.property)}</h3>
      <div class="row"><span>Dates</span><b>${short(r.check_in)} → ${short(r.check_out)} (${r.nights} nights)</b></div>
      <div class="row"><span>Guests</span><b>${r.guests}</b></div>
      <div class="row"><span>Total</span><b>${money(r.total, r.currency)}</b></div>
      <div class="row"><span>Deposit on hold</span><b>${money(r.deposit, r.currency)}</b></div>
      <div class="row"><span>Status</span><span class="status ${held ? 'ok' : 'bad'}">${esc(r.state_label)}</span></div></div>
    <div id="msg"></div>
    ${held ? `<div class="panel"><span class="lbl">Your dates are held for</span><div class="timer" id="timer"></div></div>
    <form id="cf" class="panel stack"><h3>Rental Agreement</h3>
      <p style="color:var(--muted);margin:0">The guest agrees to respect the house rules, to leave the property in good condition, and to pay the full amount shown above. Cancellation requests are possible until the date shown on your booking.</p>
      <label class="check"><input type="checkbox" name="agree"> I have read and agree to the rental agreement</label>
      <div><label for="sg">Type your full name to sign</label><input id="sg" name="signature" autocomplete="name"></div>
      <h3 style="margin-top:22px">Payment</h3>
      ${r.simulated ? '<div class="alert info">Demo payment mode – no real card is used.</div>' : '<div class="alert info">Stripe test mode – use card 4242 4242 4242 4242, any future date, any CVC.</div>'}
      ${r.card_last4 ? `<div class="kv"><div class="row"><span>Card</span><b>${esc(r.card_brand || 'Card')} •••• ${esc(r.card_last4)}</b></div></div>
      <p class="finep">Your deposit is held on this card. Paying charges the total and releases the deposit.</p>`
      : '<div class="cardfake"><input value="4242 4242 4242 4242" aria-label="Card number"><input value="12/30" aria-label="Expiry"><input value="123" aria-label="CVC"></div>'}
      <button class="btn block" id="pay">Pay ${money(r.total, r.currency)} &amp; confirm</button>
      <button class="btn ghost block" type="button" id="cancel">Cancel reservation</button></form>` : `<div class="alert err">This reservation is ${esc(r.state_label).toLowerCase()}. <a href="#/">Start a new search</a>.</div>`}
  </div>`;
  if (!held) return;
  const end = new Date(r.hold_expiry.replace(' ', 'T') + 'Z');
  const tick = () => { const ms = end - Date.now(), t = $('#timer'); if (!t) return clearInterval(timer); if (ms <= 0) { t.textContent = 'expired'; return clearInterval(timer); }
    t.textContent = `${Math.floor(ms / 36e5)}h ${String(Math.floor(ms % 36e5 / 6e4)).padStart(2, '0')}m ${String(Math.floor(ms % 6e4 / 1e3)).padStart(2, '0')}s`; };
  tick(); timer = setInterval(tick, 1000);
  $('#cf').addEventListener('submit', async e => {
    e.preventDefault(); const f = Object.fromEntries(new FormData(e.target));
    if (!f.agree) return showError($('#msg'), 'Please tick the box to agree to the rental agreement.');
    if (!f.signature.trim()) return showError($('#msg'), 'Please type your full name to sign.');
    $('#pay').disabled = true; $('#pay').textContent = 'Processing…';
    try { const { booking } = await api(`/reservation/${id}/confirm`, { token, agree: true, signature: f.signature }); location.hash = `#/booking/${booking.id}/${booking.token}`; }
    catch (err) { showError($('#msg'), err); $('#pay').disabled = false; $('#pay').textContent = 'Pay & confirm'; }
  });
  $('#cancel').addEventListener('click', async () => {
    if (!confirm('Cancel this reservation and release your hold?')) return;
    try { await api(`/reservation/${id}/cancel`, { token }); viewReservation(id, token); } catch (err) { showError($('#msg'), err); }
  });
}

/* ---------- Booking: confirmed, modify, cancel, pay ---------- */
async function viewBooking(id, token, flash) {
  const { booking: b } = await api(`/booking/${id}?token=${encodeURIComponent(token)}`);
  const cls = { confirmed: 'ok', checked_in: 'ok', completed: 'mauve', cancelled: 'bad', payment_due: 'warn', modification_requested: 'warn' }[b.state] || 'mauve';
  app.innerHTML = `${steps(b.state === 'confirmed' ? 5 : 4)}<div class="wrap center"><p class="px">Booking ${esc(b.name)}</p><h1>${b.state === 'confirmed' ? 'You’re All Set.' : 'Your Booking'}</h1>
    <div id="msg">${flash ? alertBox('ok', flash) : ''}</div>
    <div class="panel kv"><h3>${esc(b.property)}</h3>
      <div class="row"><span>Dates</span><b>${short(b.check_in)} → ${short(b.check_out)}</b></div>
      <div class="row"><span>Guests</span><b>${b.guests}</b></div>
      <div class="row"><span>Total paid</span><b>${money(b.total, b.currency)}</b></div>
      <div class="row"><span>Payment reference</span><span>${esc(b.payment_ref)}</span></div>
      <div class="row"><span>Signed by</span><span>${esc(b.signed_by)}</span></div>
      <div class="row"><span>Status</span><span class="status ${cls}">${esc(b.state_label)}</span></div>
      ${b.cancellation_pending ? `<div class="alert info">Your cancellation request is with reception. Your booking stays confirmed until they decide.</div>` : ''}
      ${b.cancel_closed && b.state === 'confirmed' ? `<div class="alert info">This booking can no longer be cancelled (the cancellation window closed on ${short(b.last_cancellation_date)}).</div>` : ''}
      ${b.state === 'modification_requested' ? `<div class="alert info">Requested change: ${short(b.mod_check_in)} → ${short(b.mod_check_out)}. The receptionist is reviewing it.</div>` : ''}
      ${b.state === 'payment_due' ? `<div class="alert info">Your change was approved. Additional amount due: <b>${money(b.amount_due, b.currency)}</b></div><button class="btn" id="payextra">Pay additional amount</button>` : ''}
      ${b.refund_amount ? `<div class="alert ok">A refund of ${money(b.refund_amount, b.currency)} will be sent to you.</div>` : ''}</div>
    ${b.can_modify ? `<form id="mf" class="panel stack"><h3>Modify Booking</h3>
      <div class="cardfake" style="grid-template-columns:1fr 1fr 1fr"><div><label>Check-in</label><input type="date" name="check_in" value="${esc(b.check_in)}" min="${cfg.today}"></div>
        <div><label>Check-out</label><input type="date" name="check_out" value="${esc(b.check_out)}" min="${cfg.today}"></div>
        <div><label>Guests</label><input type="number" name="guests" value="${b.guests}" min="1"></div></div>
      <button class="btn">Request modification</button></form>` : ''}
    ${b.can_cancel ? `<form id="xf" class="panel stack"><h3>Request Cancellation</h3>
      <p style="color:var(--muted);margin:0">You can request a cancellation until ${short(b.last_cancellation_date)}.</p>
      <div><label for="rs">Reason</label><textarea id="rs" name="reason" rows="2"></textarea></div>
      <label class="check"><input type="checkbox" name="accept"> I accept the cancellation terms and conditions</label>
      <button class="btn danger">Submit request</button></form>` : ''}
    <p>${b.state !== 'cancelled' ? `<a class="btn" href="/sukoon/booking/${id}/confirmation.pdf?token=${encodeURIComponent(token)}">Download confirmation (PDF)</a> ` : ''}${b.state !== 'cancelled' && b.property_id ? `<a class="btn ghost" href="/sukoon/report?property=${b.property_id}">Report an issue with this stay</a> ` : ''}<a class="btn ghost" href="#/">Book another stay</a></p></div>`;
  const post = async (path, body) => { try { await api(`/booking/${id}/${path}`, { token, ...body }); await viewBooking(id, token, 'Done – your booking has been updated.'); } catch (e) { showError($('#msg'), e); } };
  $('#mf')?.addEventListener('submit', e => { e.preventDefault(); post('modify', Object.fromEntries(new FormData(e.target))); });
  $('#xf')?.addEventListener('submit', e => { e.preventDefault(); const f = Object.fromEntries(new FormData(e.target)); post('cancel', { reason: f.reason, accept: !!f.accept }); });
  $('#payextra')?.addEventListener('click', () => post('pay', {}));
  meReady.then(() => { if (ME.role === 'visitor') signInFirst($('a[href^="/sukoon/report"]', app)); });
}

/* ---------- My trips: awaiting payment, upcoming, past and cancelled, with a date filter ---------- */
const TF_KEY = 'sk_trip_filter', TF_LABELS = { all: 'All dates', d30: 'Next 30 days', month: 'This month', m3: 'Next 3 months', custom: 'Custom…' };
let TF = (() => { try { return { preset: 'all', from: '', to: '', ...JSON.parse(sessionStorage.getItem(TF_KEY) || '{}') }; } catch (e) { return { preset: 'all', from: '', to: '' }; } })();
const tripOpen = new Set();                         // which collapsed sections the guest opened (kept while filtering)
const addMonths = (s, n) => { const d = parse(s); d.setUTCMonth(d.getUTCMonth() + n); return iso(d); };
function tfRange() {
  const t = cfg.today;
  if (TF.preset === 'd30') return [t, addDays(t, 30)];
  if (TF.preset === 'month') { const first = t.slice(0, 8) + '01'; return [first, addDays(addMonths(first, 1), -1)]; }
  if (TF.preset === 'm3') return [t, addMonths(t, 3)];
  if (TF.preset === 'custom' && (TF.from || TF.to)) return [TF.from, TF.to];
  return null;
}
function tfLabel() {
  if (TF.preset !== 'custom') return TF_LABELS[TF.preset] || TF_LABELS.all;
  if (TF.from && TF.to) return `${short(TF.from)} – ${short(TF.to)}`;
  return TF.from ? `From ${short(TF.from)}` : TF.to ? `Until ${short(TF.to)}` : TF_LABELS.all;
}
// a stay matches if any night of it falls inside the range
const inRange = (t, r) => !r || ((!r[0] || t.check_out > r[0]) && (!r[1] || t.check_in <= r[1]));
const hoursLeft = t => { const ms = new Date(t.hold_expiry.replace(' ', 'T') + 'Z') - Date.now(); return ms > 0 ? `${Math.floor(ms / 36e5)}h ${Math.floor(ms % 36e5 / 6e4)}m left to pay` : 'expired'; };
function tripGroup(t) {
  if (t.kind === 'reservation') return t.state === 'held' && t.live ? 'awaiting' : 'cancelled';
  if (t.state === 'cancelled' || t.state_label === 'Cancelled') return 'cancelled';
  if (t.state === 'completed' || t.check_out <= cfg.today) return 'past';
  return 'upcoming';
}
function tripCard(t) {
  const res = t.kind === 'reservation', g = tripGroup(t);
  const href = res ? `#/reservation/${t.id}/${t.token}` : `#/booking/${t.id}/${t.token}`;
  const cls = g === 'awaiting' ? 'warn' : g === 'cancelled' ? 'bad' : g === 'past' ? 'mauve'
    : ({ confirmed: 'ok', checked_in: 'ok', payment_due: 'warn', modification_requested: 'warn' }[t.state] || 'ok');
  const label = g === 'awaiting' ? 'Awaiting payment' : res ? (t.state === 'cancelled' ? 'Reservation cancelled' : 'Hold expired') : t.state_label;
  const note = g === 'awaiting' ? hoursLeft(t)
    : res ? 'Deposit hold released – nothing was charged.'
    : g === 'cancelled' && t.refund_amount ? `Refund: ${money(t.refund_amount, t.currency)}` : '';
  return `<a class="panel trip" href="${href}">
      <img src="${API}/sukoon/img/${t.property_id}" alt=""><div><p class="px">${esc(t.name)}</p><h3 style="margin:0">${esc(t.property)}</h3>
      <div style="color:var(--muted)">${short(t.check_in)} → ${short(t.check_out)} · ${money(t.total, t.currency)}</div>
      ${note ? `<div class="tnote">${esc(note)}</div>` : ''}</div><span class="status ${cls}">${esc(label)}</span></a>`;
}

async function viewTrips() {
  await meReady;                                                      // who is signed in decides what this device shows
  const read = k => { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) { return []; } };
  // refresh what this device remembers, so a cancellation approved by reception or an expired hold shows correctly
  const fresh = async (list, path, key) => (await Promise.all(list.map(async t => {
    try { const d = await api(`/${path}/${t.id}?token=${encodeURIComponent(t.token)}`); return { ...t, ...d[key] }; }
    catch (e) { return e.message === 'Not found.' ? null : t; }       // offline: keep what we had
  }))).filter(t => t && !(t.kind === 'reservation' && t.state === 'confirmed'));
  const [res, bks] = await Promise.all([
    fresh(read('sk_holds'), 'reservation', 'reservation').then(l => l.map(t => ({ ...t, kind: 'reservation' }))),
    fresh(read('sk_trips'), 'booking', 'booking').then(l => l.map(t => ({ ...t, kind: 'booking' }))),
  ]);
  try { localStorage.setItem('sk_holds', JSON.stringify(res.map(({ kind, id, token, name, property, property_id, check_in, check_out, total, currency, state, live, hold_expiry }) => ({ kind, id, token, name, property, property_id, check_in, check_out, total, currency, state, live, hold_expiry })))); } catch (e) { /* ignore */ }
  const all = new Map([...res, ...bks].map(t => [t.kind + t.id, t]));
  await meReady;
  if (ME.role !== 'visitor') {
    try { (await api('/my_trips')).trips.forEach(t => { t.kind = t.kind || 'booking'; all.set(t.kind + t.id, { ...all.get(t.kind + t.id), ...t }); }); }
    catch (e) { /* show what we have */ }
  }
  renderTrips([...all.values()]);
}

function renderTrips(trips) {
  const r = tfRange(), groups = { awaiting: [], upcoming: [], past: [], cancelled: [] };
  trips.forEach(t => groups[tripGroup(t)].push(t));
  const others = groups.upcoming.length + groups.past.length + groups.cancelled.length;
  // awaiting payment is never hidden by the filter: those holds have a deadline
  ['upcoming', 'past', 'cancelled'].forEach(g => { groups[g] = groups[g].filter(t => inRange(t, r)); });
  groups.awaiting.sort((a, b) => a.hold_expiry.localeCompare(b.hold_expiry));
  groups.upcoming.sort((a, b) => a.check_in.localeCompare(b.check_in));
  groups.past.sort((a, b) => b.check_in.localeCompare(a.check_in));
  groups.cancelled.sort((a, b) => b.check_in.localeCompare(a.check_in));
  const shown = groups.upcoming.length + groups.past.length + groups.cancelled.length;
  const fold = (key, title) => groups[key].length ? `<details class="tgroup" data-g="${key}" ${tripOpen.has(key) ? 'open' : ''}>
      <summary>${title} (${groups[key].length})</summary>${groups[key].map(tripCard).join('')}</details>` : '';
  const filter = others ? `<div class="tbar"><details class="tfilter"><summary class="btn ghost sm" aria-label="Filter trips by date">${esc(tfLabel())} ▾</summary>
      <div class="tf-menu">${Object.entries(TF_LABELS).map(([k, v]) => `<button type="button" class="tf-opt ${TF.preset === k ? 'on' : ''}" data-tf="${k}">${v}</button>`).join('')}
        <form class="tf-custom ${TF.preset === 'custom' ? 'show' : ''}" id="tfc">
          <div><label for="tff">From</label><input type="date" id="tff" name="from" value="${esc(TF.from)}" ${TF.to ? `max="${esc(TF.to)}"` : ''}></div>
          <div><label for="tft">To</label><input type="date" id="tft" name="to" value="${esc(TF.to)}" ${TF.from ? `min="${esc(TF.from)}"` : ''}></div>
          <button class="btn sm block">Apply</button></form></div></details></div>` : '';
  const hint = ME.role === 'visitor'
    ? `<p class="finep" style="text-align:center">Booked on another device? <a href="${loginUrl()}">Sign in</a> to see all your trips.</p>` : '';
  const empty = !trips.length
    ? '<div class="empty">Your bookings appear here.<br><a class="btn" style="margin-top:18px" href="#/">Book a stay</a></div>' : '';
  // "Upcoming stays" always answers the guest's main question, even when the answer is "nothing yet"
  const clear = ' <a href="#" id="tfclear">Clear filter</a>';
  const noUpcoming = `<div class="tnote" style="text-align:left;font-size:.95rem;margin:10px 0 0">${
    r && !shown ? `No trips found for those dates.${clear}`
    : r ? `No upcoming stays for those dates.${clear}`
    : 'No upcoming stays. Your next getaway will show up here.<br><a class="btn sm" style="margin-top:14px" href="#/">Book a stay</a>'}</div>`;
  const upcoming = !trips.length ? '' : `<h2 class="tsec">Upcoming Stays</h2>${groups.upcoming.length ? groups.upcoming.map(tripCard).join('') : noUpcoming}`;
  app.innerHTML = `<div class="wrap center"><p class="px">${ME.role === 'visitor' ? 'Your trips' : 'Welcome back'}</p><h1>My Trips</h1>${filter}
    ${groups.awaiting.length ? `<h2 class="tsec">Awaiting Payment</h2>${groups.awaiting.map(tripCard).join('')}` : ''}
    ${upcoming}
    ${fold('past', 'Past Stays')}${fold('cancelled', 'Cancelled')}${empty}${hint}</div>`;

  const set = f => { TF = { ...TF, ...f }; try { sessionStorage.setItem(TF_KEY, JSON.stringify(TF)); } catch (e) { /* ignore */ } renderTrips(trips); };
  $$('.tgroup').forEach(d => d.addEventListener('toggle', () => { d.open ? tripOpen.add(d.dataset.g) : tripOpen.delete(d.dataset.g); }));
  $$('[data-tf]').forEach(b => b.addEventListener('click', () => {
    if (b.dataset.tf === 'custom') { $('#tfc').classList.add('show'); $$('.tf-opt').forEach(x => x.classList.toggle('on', x === b)); $('#tff').focus(); return; }
    set({ preset: b.dataset.tf, from: '', to: '' });
  }));
  $('#tfc')?.addEventListener('submit', e => {
    e.preventDefault(); const { from, to } = Object.fromEntries(new FormData(e.target));
    set(from || to ? { preset: 'custom', from, to } : { preset: 'all', from: '', to: '' });
  });
  // the calendars only offer valid dates: "To" cannot be before "From", and "From" cannot be after "To"
  const tff = $('#tff'), tft = $('#tft');
  tff?.addEventListener('change', () => { tft.min = tff.value; if (tft.value && tff.value && tft.value < tff.value) tft.value = ''; });
  tft?.addEventListener('change', () => { tff.max = tft.value; });
  $('#tfclear')?.addEventListener('click', e => { e.preventDefault(); set({ preset: 'all', from: '', to: '' }); });
}
route();
