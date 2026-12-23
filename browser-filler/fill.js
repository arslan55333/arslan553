/* LeadEngine form filler. Fills the business details into the form on this page and marks what it did.
   It never presses a button, never touches password boxes and never solves a check: you look it over and send it. */
globalThis.__leFill = function (P, opt) {
  opt = opt || {};
  const low = s => (s || '').replace(/[\s ]+/g, ' ').trim().toLowerCase();
  const seen = e => { const r = e.getBoundingClientRect(), c = getComputedStyle(e); return r.width > 8 && r.height > 8 && c.visibility !== 'hidden' && c.display !== 'none' && +c.opacity > 0.05; };
  const near = e => { // the words a person reads next to the box
    const out = []; if (e.labels) for (const l of e.labels) out.push(l.innerText);
    const by = e.getAttribute('aria-labelledby'); if (by) for (const id of by.split(/\s+/)) { const x = e.getRootNode().getElementById ? e.getRootNode().getElementById(id) : null; if (x) out.push(x.innerText); }
    out.push(e.getAttribute('aria-label'));
    if (!out.some(x => low(x).length > 1)) { // no label: the text right before the box, or in the cell before it
      const small = e.maxLength > 0 && e.maxLength <= 4, box = 'input:not([type=hidden]),select,textarea'; let b = e;
      look: for (let i = 0; i < 5 && b && b !== document.body; i++, b = b.parentElement) for (let q = b.previousSibling; q; q = q.previousSibling) {
        if (q.nodeType === 1 && (/^(SCRIPT|STYLE|NOSCRIPT|TEMPLATE)$/.test(q.tagName) || !(q.offsetWidth || q.offsetHeight))) continue;
        const t = low(q.nodeType === 3 ? q.textContent : q.nodeType === 1 ? q.innerText || '' : ''), has = q.nodeType === 1 && (q.matches(box) || q.querySelector(box));
        if (has && !small) break look; if (!has && t && /[a-zäöü]{2}/.test(t)) { if (t.length < 80) out.push(t); break look; } } }
    if (!out.some(x => low(x).length > 1)) out.push((e.title || '').replace(/<[^>]*>/g, ' ').slice(0, 80));
    out.push(e.placeholder);
    return low(out.filter(Boolean).join(' | ')); };
  const code = e => low([e.name, e.id, e.getAttribute('autocomplete'), e.getAttribute('data-testid'), e.getAttribute('formcontrolname')].filter(Boolean).join(' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[_\-.\[\]]+/g, ' '));
  // what kind of box is it? [kind, words next to it, technical name, boxes it is never]
  const RULES = [
    ['skip', /search|captcha|coupon|promo|verification code|security code|card number|cvv|routing|password|passwort|kennwort|how did you hear|referr/, /captcha|search|\bq\b|password|passwd|coupon|promo|otp|honeypot|\bhp\b|token|card|cvv/],
    ['email', /e-?mail/, /e ?mail/],
    ['areacode', /vorwahl|area code|\bstd code|dial(ling)? code/, /vorwahl|area ?code|dial ?code/],
    ['reg', /\babn\b|\bacn\b|company (registration )?(number|no)\b|registration (number|no)\b|companies house|handelsregister/, /\babn\b|\bacn\b|company ?(number|no)\b|handelsregister/, /name|vat|ust/],
    ['phone', /\b(tele)?phone|telefon|mobile|\btel\b|contact number|rufnummer/, /\b(tele)?phone|\btel\b|mobile|telefon/, /fax/],
    ['fax', /\bfax/, /\bfax/],
    ['website', /web ?site|web ?address|webseite|homepage|\burl\b|internetadresse/, /web ?site|\burl\b|homepage|webseite/, /facebook|twitter|instagram|linkedin|youtube|tiktok|video|logo|image/],
    ['facebook', /facebook/, /facebook/], ['instagram', /instagram/, /instagram/], ['linkedin', /linked ?in/, /linked ?in/], ['youtube', /youtube/, /youtube/],
    ['first', /first name|given name|vorname|forename/, /first ?name|\bfname\b|given name|vorname|\bfirst\b/],
    ['last', /last name|surname|family name|nachname/, /last ?name|\blname\b|family name|surname|nachname|\blast\b/],
    ['contact', /(contact|verification) (person|name)|your (full )?name|full name|owner'?s? name|ansprechpartner|authori[sz]ed (person|contact)/, /contact ?(person|name)|full ?name|owner ?name|your ?name|\bcname\b/],
    ['name', /(business|company|organi[sz]ation|listing|shop|store|garage|firm|trading|place|brand) ?('s )?(name|title)|name of (your |the )?(business|company|organi)|name (of|des|der) (your |the |ihres |ihrer )?(business|company|organi[sz]ation|unternehmens|firma)|business by name|firmenname|firma\b|unternehmensname|unternehmen\b|^(business|company)( \*)?$/, /(business|company|organi[sz]ation|firm|listing|place|biz|shop|store|firma|unternehmen) ?(name|title)?|\bcompany\b|\bbizname\b/, /type|category|address|phone|email|size|description|website|street|city|state|zip|hours|year|branche|kategorie|stichw|person|contact|number|abn/],
    ['houseno', /hausnummer|hausnr|house (number|no)\b|street (number|no)\b/, /hausnr|hausnummer|house ?(no|number)\b|street ?(no|number)\b/],
    ['address2', /(address|street)[^|]{0,12}\b(2|two|line 2)\b|suite|\bunit\b|apartment|\bapt\b|adresszusatz|\bfloor\b/, /address ?(line)? ?2|\bstreet ?2|suite|\bapt\b|addr2|zusatz/],
    ['zip', /\bzip|post ?code|postal|plz|postleitzahl/, /\bzip|post ?code|postal|\bplz\b/],
    ['city', /\bcity|\btown|suburb|locality|\bort\b|stadt|main suburb/, /\bcity|\btown|suburb|locality|\bort\b|stadt/, /capacity/],
    ['state', /\bstate\b|province|region|county|bundesland/, /\bstate\b|province|region|county|bundesland/, /statement|status/],
    ['country', /\bcountry|\bland\b/, /\bcountry/, /code/],
    ['address1', /street|address|straße|strasse|adresse|location/, /street|address|\baddr|adresse|strasse|location/, /e-?mail|web|ip address|url|hide|show/],
    ['since', /year (established|founded|opened|started)|established|founded|gegründet|since/, /year ?(est|found|open)|established|founded|since/],
    ['licence', /licen[cs]e (number|no|#)|licen[cs]e/, /licen[cs]e/],
    ['short', /short description|tagline|slogan|summary|in one sentence|kurzbeschreibung/, /short ?desc|tagline|slogan|summary/],
    ['text', /description|about (your|the|us)|tell (us|customers)|overview|beschreibung|über (uns|ihr)|\bbio\b/, /description|\bdesc\b|\babout\b|overview|beschreibung|\bbio\b/],
    ['hours', /(opening|business|operating|working) hours|öffnungszeiten/, /hours/],
    ['services', /services|products|specialt|leistungen/, /services|specialt|products/, /service area/],
    ['towns', /service areas?|areas? (you )?(served|covered)|cities (you )?serve/, /service ?area|areas? ?served/],
    ['categories', /keywords|tags|other categories|additional categor|schlagw|stichw/, /keywords|\btags\b/],
    ['category', /categor|industry|type of (business|service)|what (service|do you do)|(main|your) (trade|service)|business type|kategorie|branche|gewerk|trade\b/, /categor|industry|business ?type|\btrade\b|branche|kategorie|service ?type/],
    ['plainname', /^(name|title)( ?\*)?$|^name\b/, /^(name|title)$|\bname\b/]];
  const type = e => {
    const t = (e.type || '').toLowerCase(); if (t === 'email') return 'email'; if (t === 'tel' && !/fax/.test(near(e) + code(e))) return 'phone';
    const a = near(e), b = code(e);
    for (const [k, w, c, no] of RULES) { if (no && (no.test(a) || (!a && no.test(b)))) continue; if (a && w.test(a)) return k; }
    for (const [k, w, c, no] of RULES) { if (no && no.test(b)) continue; if (b && c.test(b)) return k; }
    if (t === 'url') return 'website';
    return ''; };
  const put = (e, v) => { const proto = e.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, d = Object.getOwnPropertyDescriptor(proto, 'value');
    e.focus({preventScroll: true}); d.set.call(e, v); e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new KeyboardEvent('keyup', {bubbles: true, key: 'a'})); e.dispatchEvent(new Event('change', {bubbles: true})); e.dispatchEvent(new Event('blur', {bubbles: true})); };
  const pick = (e, wants) => { const o = [...e.options].filter(x => x.value !== '' || low(x.text)); for (const w of wants.map(low).filter(Boolean)) { const hit = o.find(x => low(x.text) === w || low(x.value) === w) || (w.length > 3 && o.find(x => low(x.text).startsWith(w))) || (w.length > 4 && o.find(x => low(x.text).includes(w))); if (hit) { e.value = hit.value; e.dispatchEvent(new Event('input', {bubbles: true})); e.dispatchEvent(new Event('change', {bubbles: true})); return true; } } return false; };
  const whole = (t, max) => { let out = ''; for (const x of t.split(/(?<=[.!?])\s+/)) if ((out + ' ' + x).trim().length <= max) out = (out + ' ' + x).trim(); return out; };      // only whole sentences
  const mark = (e, ok) => { e.style.setProperty('outline', ok ? '3px solid #22c55e' : '3px solid #f59e0b', 'important'); e.style.setProperty('outline-offset', '1px', 'important'); };
  const boxes = root => { let out = [...root.querySelectorAll('input,select,textarea')]; for (const x of root.querySelectorAll('*')) if (x.shadowRoot) out = out.concat(boxes(x.shadowRoot)); return out; };
  const done = [], open = [], used = {}; let phones = 0;
  const fields = boxes(document).filter(e => !e.disabled && !e.readOnly && !/^(hidden|submit|button|image|reset|file|checkbox|radio|password|range|color|date|time)$/.test((e.type || '').toLowerCase()) && seen(e));
  const inHead = e => { const f = e.closest('header,nav,[role=search],[role=navigation]'); return f && fields.length > 3; };
  const SEEK = /^(search|find|go|suchen?|finden|search now|find now|zoeken)\b/, hits = new Map();
  const isSeek = e => { // the "what / where" boxes of a site search: few boxes and a search button
    let b = e.form || e.parentElement;
    for (let i = 0; i < 5 && b && b !== document.body; i++, b = b.parentElement) {
      if (hits.has(b)) return hits.get(b);
      const go = [...b.querySelectorAll('button,input[type=submit],input[type=image],a[role=button],[class*=btn],[class*=button]')]; if (!go.length) continue;
      const mine = fields.filter(x => b.contains(x)), r = mine.length <= 3 && !mine.some(x => /(business|company|firmen) ?(by )?name/.test(near(x)) && !/categor|keyword|service/.test(near(x))) && (go.some(x => SEEK.test(low(x.innerText || x.value || x.getAttribute('aria-label') || x.title || x.alt))) || (b.tagName === 'FORM' && /search|suche/.test(low([b.id, b.className, b.getAttribute('action'), b.getAttribute('name')].join(' ')))));
      hits.set(b, r); return r; }
    return false; };
  const kinds = new Map(fields.map(e => [e, inHead(e) || isSeek(e) ? 'skip' : type(e)])), has = k => [...kinds.values()].includes(k);
  for (const e of fields) {
    const k = kinds.get(e), words = near(e) || code(e); if (k === 'skip') continue;
    if (!k) { if (e.required || /\*/.test(words)) { mark(e, false); open.push(words.slice(0, 60)); } continue; }
    const max = e.maxLength > 0 ? e.maxLength : 0, area = e.tagName === 'TEXTAREA'; let v = '';
    if (k === 'phone') { // one box, or three small ones
      phones++; const small = max > 0 && max <= 4; if (small && P.phone_parts.length) v = P.phone_parts[Math.min(2, (used.part = (used.part || 0) + 1) - 1)]; else if (has('areacode') && P.phone_rest && !used.rest) { v = P.phone_rest; used.rest = 1; } else v = max && max < (P.phone || '').length ? P.phone_digits : P.phone; }
    else if (k === 'areacode') v = P.phone_area; else if (k === 'houseno') v = P.house; else if (k === 'address1' && has('houseno')) v = P.street || P.address1;
    else if (k === 'state') v = max && max <= 3 ? P.state : (P.state || P.state_name);
    else if (k === 'plainname') v = has('last') ? P.first : has('name') ? (P.contact || P.name) : P.name;             // "Name" next to "Last name", or next to a box for the business name
    else if (k === 'contact') v = P.contact; else if (k === 'text') v = area && (!max || max > 480) ? P.long : P.text;
    else if (k === 'services' && !area && P.services && max && P.services.length > max) v = P.category; else if (k === 'country') v = P.country_name; else v = P[k] || '';
    if (e.tagName === 'SELECT') { const w = k === 'state' ? [P.state, P.state_name] : k === 'country' ? [P.country_name, P.country, {US: 'usa', GB: 'uk'}[P.country]] : k === 'category' || k === 'categories' ? [P.category, ...(P.categories || '').split(','), (P.category || '').split(' ')[0]] : [v]; if (e.value && e.selectedIndex > 0 && !opt.again) { done.push(k); continue; } const ok = pick(e, w.filter(Boolean)); mark(e, ok); ok ? done.push(k) : open.push(words.slice(0, 60)); continue; }
    if (!v) { if (e.required || /\*/.test(words)) { mark(e, false); open.push(words.slice(0, 60)); } continue; }
    if (low(e.value) && !opt.again && k !== 'country') { mark(e, true); used[k] = 1; done.push(k); continue; }       // never overwrite what is there
    if (max && v.length > max) v = k === 'text' || k === 'short' ? whole(v, max) || whole(P.short, max) : v.slice(0, max);
    try { put(e, v); used[k] = 1; mark(e, true); done.push(k); } catch (x) { open.push(words.slice(0, 60)); }
  }
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  const guard = !!document.querySelector('iframe[src*="captcha"],iframe[src*="turnstile"],.g-recaptcha,.h-captcha,.cf-turnstile');
  return {filled: done, open: [...new Set(open)].slice(0, 12), boxes: fields.length, captcha: guard, password: !!boxes(document).find(e => e.type === 'password' && seen(e)), url: location.href, title: document.title.slice(0, 120), why: opt.why ? fields.map(e => [kinds.get(e), near(e), code(e)]) : undefined};
};
