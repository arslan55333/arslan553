(() => {
  const $ = (s, r = document) => [...r.querySelectorAll(s)], one = (s, r = document) => r.querySelector(s);
  const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
  const local = tz => { const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', {timeZone: tz || undefined, weekday: 'long', hour: 'numeric', minute: 'numeric', hourCycle: 'h23'}).formatToParts(new Date()).map(x => [x.type, x.value])); return {day: DAYS.indexOf(p.weekday), min: +p.hour * 60 + +p.minute}; };
  const uk = /^en-GB/.test(document.documentElement.lang);
  const say = x => { x %= 1440; const h = Math.floor(x / 60), q = x % 60; return uk ? String(h).padStart(2, '0') + ':' + String(q).padStart(2, '0') : (h % 12 || 12) + (q ? ':' + String(q).padStart(2, '0') : '') + (h < 12 ? '\u00a0AM' : '\u00a0PM'); };
  const safe = f => { try { f(); } catch (e) { /* the page works without it */ } };

  // open now, in the business's own time zone
  for (const el of $('.opennow')) safe(() => {
    const week = JSON.parse(el.dataset.week), {day: di, min: now} = local(el.dataset.tz);
    if (week.every(d => d.length === 1 && d[0][0] === 0 && d[0][1] === 1440)) { el.textContent = 'Open now, day and night'; el.classList.add('is-open'); return; }
    const late = week[(di + 6) % 7].find(r => r[1] > 1440 && now < r[1] - 1440), cur = week[di].find(r => now >= r[0] && now < r[1]) || late;
    if (cur) { el.textContent = 'Open now until ' + say(cur[1]); el.classList.add('is-open'); return; }
    for (let i = 0; i < 8; i++) { const r = week[(di + i) % 7].find(r => i > 0 || r[0] > now); if (r) { el.textContent = 'Opens ' + (i === 0 ? 'today' : i === 1 ? 'tomorrow' : DAYS[(di + i) % 7]) + ' at ' + say(r[0]); break; } }
  });
  // the time where they work
  for (const el of $('[data-clock]')) safe(() => { const b = one('b', el), tick = () => { b.textContent = say(local(el.dataset.tz).min); one('span', el).textContent = `in ${el.dataset.city}, and we're open`; }; tick(); setInterval(tick, 15000); });

  // pick a day and a time
  for (const f of $('[data-book]')) safe(() => {
    const days = one('.days', f), times = one('.times', f), b1 = one('.b1', f), b2 = one('.b2', f), week = JSON.parse(f.dataset.week), {day: di, min: now} = local(f.dataset.tz), t0 = new Date();
    const open = i => week.length ? week[(di + i) % 7] : ((di + i) % 7 === 6 ? [] : [[480, 1080]]), pick = {day: '', time: ''};
    const slots = i => { const out = []; for (const [a, z] of open(i)) for (let s = Math.max(Math.ceil(a / 120) * 120, 360); s + 120 <= Math.min(z, 1320); s += 120) if (i > 0 || s >= now + 60) out.push([s, s + 120]); return out; };
    const chip = (box, label, name, on) => { const l = document.createElement('label'), r = document.createElement('input'); r.type = 'radio'; r.name = f.id + name; r.value = label; l.append(r, Object.assign(document.createElement('span'), {textContent: label})); r.addEventListener('change', on); box.append(l); return r; };
    const show = i => { times.textContent = ''; slots(i).slice(0, 6).forEach(([a, z], k) => { const r = chip(times, `${say(a).replace(/\u00a0[AP]M/, '')} to ${say(z)}`, 't', () => { pick.time = r.value; }); if (!k) { r.checked = true; pick.time = r.value; } }); };
    let n = 0; for (let i = 0; i < 10 && n < 4; i++) { if (!slots(i).length) continue; const d = new Date(t0.getTime() + i * 864e5), label = i === 0 ? 'Today' : i === 1 ? 'Tomorrow' : DAYS[(di + i) % 7].slice(0, 3) + ' ' + d.getDate(); const r = chip(days, label, 'd', () => { pick.day = label; show(i); }); if (!n++) { r.checked = true; pick.day = label; show(i); } }
    if (!n) { $('fieldset', f).forEach(x => x.hidden = true); }
    one('.next', f).addEventListener('click', () => { one('.picked', f).textContent = n ? `${pick.day}, ${pick.time}` : 'Your details'; b1.hidden = true; b2.hidden = false; one('input', b2).focus({preventScroll: true}); });
    one('.back', f).addEventListener('click', () => { b2.hidden = true; b1.hidden = false; });
    f.dataset.ready = '1';
  });
  for (const f of $('form[data-demo]')) f.addEventListener('submit', e => { e.preventDefault(); const s = one('.sent', f); if (s) { s.hidden = false; s.scrollIntoView({block: 'nearest'}); } });

  // what's going on?
  for (const b of $('[data-pick]')) b.addEventListener('click', () => { const box = b.closest('[data-picker]'); $('[data-pick]', box).forEach(x => x.setAttribute('aria-pressed', x === b)); $('[data-answer]', box).forEach(x => x.hidden = x.dataset.answer !== b.dataset.pick); });
  // the picture follows the service you point at
  for (const a of $('[data-swap]')) for (const ev of ['mouseenter', 'focus']) a.addEventListener(ev, () => { const f = $('[data-show]'), hit = f.find(x => x.dataset.show === a.dataset.swap); if (hit) f.forEach(x => x.hidden = x !== hit); });
  // a price row -> the booking form knows the job
  for (const b of $('[data-job]')) b.addEventListener('click', () => { $('[data-job]').forEach(x => x.classList.toggle('on', x === b)); const s = one('.book select'); if (s) s.value = b.dataset.job; const go = one('[data-bookjob]'); if (go) go.textContent = 'Pick a time for it'; });

  // reviews: show where people mention it
  for (const b of $('[data-topic]')) b.addEventListener('click', () => { const on = b.getAttribute('aria-pressed') !== 'true'; $('[data-topic]').forEach(x => x.setAttribute('aria-pressed', on && x === b));
    for (const q of $('.reviews blockquote')) { q.dataset.t ??= q.textContent; q.textContent = q.dataset.t; const fig = q.closest('.rev'); if (!on) { fig.classList.remove('off'); continue; } const re = new RegExp(b.dataset.topic, 'gi'), t = q.dataset.t; let last = 0, m, hit = false; const out = [];
      while ((m = re.exec(t)) && m[0]) { hit = true; out.push(t.slice(last, m.index), Object.assign(document.createElement('mark'), {textContent: m[0]})); last = m.index + m[0].length; } if (hit) q.replaceChildren(...out, t.slice(last)); fig.classList.toggle('off', !hit); } });

  // do you come to me?
  for (const f of $('[data-check]')) { const codes = JSON.parse(f.dataset.codes), {unit, city, phone} = f.dataset, reach = +f.dataset.reach, box = one('.answer', f), words = s => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
    f.addEventListener('submit', e => { e.preventDefault(); const v = one('input', f).value.trim(); if (!v) return; const up = v.toUpperCase(), code = codes[up] ? up : codes[up.split(/\s/)[0]] ? up.split(/\s/)[0] : Object.keys(codes).find(c => words(codes[c][0]) === words(v));
      const [town, d] = code ? codes[code] : []; f.dataset.state = code && d <= reach ? 'yes' : 'ask';
      box.textContent = !code ? `We don't know that one. Call ${phone || 'us'} and ask, it takes a minute.` : d > reach ? `${town} is about ${d} ${unit} away. Call ${phone || 'us'}, we'll tell you honestly if it makes sense.` : d < 2 ? `Yes. ${town} is where we are.` : `Yes, we come to ${town}. It's about ${d} ${unit} from ${city}.`; }); }

  // menus and notes
  for (const b of $('.drop > button')) { const m = document.getElementById(b.getAttribute('aria-controls')), set = v => { m.hidden = !v; b.setAttribute('aria-expanded', v); }; b.addEventListener('click', () => set(m.hidden)); document.addEventListener('click', e => { if (!b.parentElement.contains(e.target)) set(false); }); document.addEventListener('keydown', e => { if (e.key === 'Escape' && !m.hidden) { set(false); b.focus(); } }); }
  const o = one('.notes-open'), n = document.getElementById('notes'); if (o && n) { const set = v => { n.hidden = !v; o.setAttribute('aria-expanded', v); }; o.addEventListener('click', () => set(n.hidden)); one('.notes-x', n).addEventListener('click', () => { set(false); o.focus(); }); document.addEventListener('keydown', e => e.key === 'Escape' && set(false)); }
})();
