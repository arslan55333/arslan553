/* The little window of the form filler: which client and which site are next comes from LeadEngine on this computer. */
const $ = id => document.getElementById(id);
let base = 'http://127.0.0.1:8765', now = null;
const say = (t, c) => { $('say').textContent = t; $('say').className = c || ''; };
const tab = async () => (await chrome.tabs.query({active: true, currentWindow: true}))[0];
const api = async (path, body) => { const r = await fetch(base + path, body ? {method: 'POST', credentials: 'include', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {credentials: 'include'}); if (!r.ok || !(r.headers.get('content-type') || '').includes('json')) throw new Error(r.status); return r.json(); };
function setup(why) { $('work').hidden = true; $('setup').hidden = false; $('why').textContent = why; $('client').textContent = ''; $('port').value = new URL(base).port; }
function show(d) {
  now = d; if (!d.client) return setup('No client is open. In LeadEngine go to Citations, choose a client and press “Open” on a site.');
  $('setup').hidden = true; $('work').hidden = false; $('client').textContent = d.client.name; $('site').textContent = d.task ? d.task.name : 'All done';
  $('note').textContent = d.task ? d.task.note || '' : ''; $('next').disabled = !d.next; $('next').textContent = d.next ? 'Next: ' + d.next.name.slice(0, 18) + ' ▶' : 'No more sites';
  $('list').replaceChildren(...d.sheet.map(([k, v]) => { const b = document.createElement('button'); b.className = 'row'; const a = document.createElement('span'), c = document.createElement('span'); a.textContent = k; c.textContent = v; b.append(a, c); b.title = 'Click to copy'; b.onclick = async () => { await navigator.clipboard.writeText(v); b.classList.add('done'); say(k + ' copied', 'ok'); }; return b; })); }
async function load() { const s = await chrome.storage.local.get('port'); if (s.port) base = 'http://127.0.0.1:' + s.port; try { show(await api('/api/filler')); } catch (e) { setup('LeadEngine is not running on this computer. Start it with start.bat, then open this window again.'); } }
$('fill').onclick = async () => {
  const t = await tab(); if (!/^https?:/.test(t.url || '')) return say('Open the form of the directory first.', 'warn'); say('Filling …');
  try {
    let got;
    try { await chrome.scripting.executeScript({target: {tabId: t.id, allFrames: true}, files: ['fill.js']}); got = await chrome.scripting.executeScript({target: {tabId: t.id, allFrames: true}, func: p => globalThis.__leFill ? globalThis.__leFill(p) : null, args: [now.data]}); }
    catch (e) { await chrome.scripting.executeScript({target: {tabId: t.id}, files: ['fill.js']}); got = await chrome.scripting.executeScript({target: {tabId: t.id}, func: p => globalThis.__leFill(p), args: [now.data]}); }
    const r = got.map(x => x.result).filter(Boolean), n = r.reduce((a, x) => a + x.filled.length, 0), open = [...new Set(r.flatMap(x => x.open))], cap = r.some(x => x.captcha), pw = r.some(x => x.password);
    if (!n) return say(r.some(x => x.boxes) ? 'I did not recognise these boxes. Use the copy list below.' : 'There is no form on this page yet. Go one step further, then press the button again.', 'warn');
    say(n + (n === 1 ? ' box' : ' boxes') + ' filled (green). ' + (open.length ? 'Please look at: ' + open.slice(0, 4).join(', ') + '. ' : '') + (pw ? 'Choose a password and let Chrome save it. ' : '') + (cap ? 'Do the “I am human” check yourself, ' : 'Check it, ') + 'then send the form.', open.length ? 'warn' : 'ok');
  } catch (e) { say('This page does not allow it. Use the copy list below.', 'bad'); } };
const status = async (s, withUrl) => { const t = await tab(); try { show(await api('/api/filler/status', {client: now.client.id, key: now.task.key, status: s, url: withUrl ? t.url : ''})); say(s === 'sent' ? 'Saved. The tool looks in a few days whether it is online.' : 'Saved as online.', 'ok'); } catch (e) { say('Could not save it. Is LeadEngine still running?', 'bad'); } };
$('sent').onclick = () => status('sent', false); $('live').onclick = () => status('live', true);
$('next').onclick = async () => { try { const d = await api('/api/filler/next', {client: now.client.id}); show(d); if (d.task) { const t = await tab(); await chrome.tabs.update(t.id, {url: d.task.add_url}); say(''); } } catch (e) { say('Could not load the next site.', 'bad'); } };
$('tool').onclick = () => chrome.tabs.create({url: base + '/citations/' + now.client.id});
$('save').onclick = async () => { const p = $('port').value.replace(/\D/g, ''); if (p) { await chrome.storage.local.set({port: p}); base = 'http://127.0.0.1:' + p; load(); } };
load();
