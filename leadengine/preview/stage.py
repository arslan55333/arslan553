"""The screen that is filmed: one HTML page with a browser window drawn on it. ``__seek(t)`` puts everything where it
belongs at time ``t``; the pages inside are real screenshots, the small tools (Google result, page source, table, check
list, two phones loading) are filled with what the check measured."""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

W, H, BAR = 1280, 720, 64
CW, CH = 1280, 656                         # the page area under the browser bar


@dataclass
class Line:
    """One thing that is said, and what happens on the screen while it is said."""
    text: str
    win: str                               # which window is in front (see stage())
    scroll: float | None = None            # where the page (or the results list) scrolls to
    zoom: float = 1.0
    at: tuple[float, float] | str | None = None      # the point the zoom goes to, on the screen (or a CSS selector in this window)
    cursor: tuple[float, float] | str | None = None
    marks: list[dict[str, Any]] = field(default_factory=list)
    click: bool = False
    pause: float = 0.35
    flicks: int = 1                        # a long scroll is done in several finger movements
    show: list[tuple[str, float]] = field(default_factory=list)      # (element, seconds after the line starts) that appears
    found: str = ""                        # a problem: the counter goes up and shows these few words
    typed: str = ""                        # typed into the search box / the find box of this window
    prio: float = 1000                     # 1000 = always said; lower ones are dropped first when the video gets too long
    group: str = ""                        # lines that only make sense together
    alone: str = ""                        # said instead of ``text`` when it is the first line about this window
    least: float = 0                       # at least this many seconds (something on the screen needs the time)
    chapter: str = ""                      # a chapter on the page under the video starts here
    t0: float = 0
    t1: float = 0


def circle(b: dict[str, float] | str, seed: int = 3, pad: tuple[float, float] = (16, 11), at: float = 0.42, layer: str = "page") -> dict[str, Any]:
    return {"k": "o", "box": b, "seed": seed, "px": pad[0], "py": pad[1], "at": at, "layer": layer}


def underline(b: dict[str, float] | str, seed: int = 4, at: float = 0.4, layer: str = "page", dy: float = 5) -> dict[str, Any]:
    return {"k": "u", "box": b, "seed": seed, "px": 0, "py": dy, "at": at, "layer": layer}


CSS = """
*{box-sizing:border-box;margin:0;padding:0}html,body{width:1280px;height:720px;overflow:hidden;background:#fff;font-family:"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
#chrome{position:absolute;inset:0 0 auto 0;height:64px;background:#dfe4ea;z-index:6}
#tabs{display:flex;gap:4px;padding:6px 10px 0;height:32px}.tab{height:26px;padding:0 13px;font-size:12.5px;line-height:26px;border-radius:9px 9px 0 0;color:#46525e;max-width:176px;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;background:#cfd6de}.tab.on{background:#fff;color:#111c26}.tab[hidden]{display:none}
#addr{display:flex;align-items:center;gap:12px;background:#fff;height:32px;padding:0 14px;color:#5b6772;font-size:13.5px;border-bottom:1px solid #d6dce3}#addr i{font-style:normal;font-size:16px}#url{flex:1;background:#eef1f5;border-radius:14px;height:24px;line-height:24px;padding:0 14px;color:#24313d;white-space:nowrap;overflow:hidden}
#url .ns{color:#b3261e;font-weight:600}
#view{position:absolute;left:0;top:64px;width:1280px;height:656px;overflow:hidden;background:#fff}#cam{position:absolute;inset:0;transform-origin:0 0}
.win{position:absolute;inset:0;visibility:hidden;overflow:hidden;background:#fff}.win>.pg{position:absolute;left:0;top:0;width:1280px;transform-origin:0 0}.win img{display:block}
.win svg.ov,#scr{position:absolute;left:0;top:0;overflow:visible;pointer-events:none}.mk{fill:none;stroke:#e5261f;stroke-width:5;stroke-linecap:round;stroke-linejoin:round;opacity:.92}
#feed{position:absolute;overflow:hidden;background:#fff}#feed>div{position:absolute;left:0;top:0}#type{position:absolute;background:#fff;font-size:15px;line-height:24px;color:#1f1f1f;white-space:pre}
.dev{position:absolute;inset:0;background:#dfe3e8}.dev .tb{position:absolute;left:0;right:0;top:0;height:31px;background:#f4f6f8;border-bottom:1px solid #cdd4db;display:flex;align-items:center;justify-content:center;gap:22px;font-size:13px;color:#3a4651}.dev .tb i{font-style:normal;border:1px solid #cdd4db;border-radius:4px;background:#fff;padding:2px 12px}
.ph{position:absolute;left:487px;top:39px;width:306px;height:604px;border-radius:44px;background:#10181f;padding:12px;box-shadow:0 18px 44px rgba(10,22,34,.3)}.ph>div{position:relative;width:282px;height:580px;border-radius:33px;overflow:hidden;background:#fff}.ph img{position:absolute;left:0;top:0;width:282px}.ph .bar{top:auto;bottom:0}
#cnt{position:absolute;right:22px;bottom:20px;width:212px;background:#fffdf2;border-radius:9px;box-shadow:0 12px 34px rgba(10,22,34,.3);z-index:8;padding:10px 14px 11px;color:#1d2730;opacity:0}#cnt b{font-size:27px;line-height:1;margin-right:7px;color:#c4211b;font-variant-numeric:tabular-nums;display:inline-block;transform-origin:0 80%}#cnt span{font-size:15px}#cnt p{font-size:15.5px;line-height:1.3;margin-top:5px;border-top:1px solid #eadfae;padding-top:6px;min-height:46px}
#cur{position:absolute;width:27px;height:27px;z-index:9;filter:drop-shadow(0 2px 3px rgba(0,0,0,.4))}#rip{position:absolute;width:44px;height:44px;border-radius:50%;border:3px solid #2563eb;z-index:8;opacity:0}
#face{position:absolute;left:28px;bottom:26px;width:148px;height:148px;border-radius:50%;z-index:8;background:#fff}#face img{position:absolute;inset:5px;width:138px;height:138px;border-radius:50%;object-fit:cover}
#cap{position:absolute;left:50%;bottom:22px;transform:translateX(-50%);max-width:760px;background:rgba(12,20,28,.86);color:#fff;font-size:23px;line-height:1.35;padding:8px 18px;border-radius:7px;text-align:center;z-index:8}
#bye{background:#f3f6f9}#bye .shot{position:absolute;left:0;top:0;width:1280px;filter:blur(5px) brightness(.62)}#bye .card{position:absolute;left:50%;top:50%;transform:translate(-50%,-56%);background:#fff;border-radius:16px;padding:40px 54px;text-align:center;box-shadow:0 30px 80px rgba(0,0,0,.35);min-width:560px}#bye h2{font-size:42px;letter-spacing:-.02em;color:#12202b}#bye p{font-size:22px;color:#4c5a66;margin-top:10px}#bye .who{margin-top:22px;font-size:21px;color:#12202b;font-weight:600}
[data-a]{opacity:0}
/* how Google shows it */
.g{padding:44px 0 0 150px;font-family:Arial,sans-serif}.g h3{font:600 17px Arial;color:#5f6368;margin-bottom:22px}.r{width:900px;margin-bottom:34px}.r .s{display:flex;align-items:center;gap:13px;margin-bottom:9px}.r .ic{width:36px;height:36px;border-radius:50%;border:1px solid #dadce0;display:grid;place-items:center;background:#f1f3f4;font-size:17px;color:#5f6368;overflow:hidden}.r .n{font-size:18px;color:#202124}.r .u{font-size:15px;color:#4d5156}.r .t{font-size:31px;line-height:1.25;color:#1a0dab;display:inline-block;white-space:nowrap;max-width:900px;overflow:hidden;text-overflow:ellipsis}.r .d{font-size:19px;line-height:1.5;color:#4d5156;max-width:860px;margin-top:3px}.r .none{color:#9aa0a6;font-style:italic}
.r.better{border:2px solid #188038;border-radius:10px;padding:16px 20px;margin-left:-22px;width:944px;background:#f4fbf6}.r .tag{font-size:15px;color:#188038;font-weight:700;margin-bottom:8px}
/* page source */
.src{position:absolute;inset:0;background:#fff;padding:14px 0 0;font:16px/25px Consolas,"DejaVu Sans Mono",Menlo,monospace;color:#111;white-space:pre;overflow:hidden}.src p{padding-left:70px;position:relative;height:25px;overflow:hidden}.src p::before{content:attr(data-n);position:absolute;left:0;width:52px;text-align:right;color:#8a9199}.src .tg{color:#881280}.src .at{color:#994500}.src .vl{color:#1a1aa6}.src .cm{color:#236e25}.src mark{background:#ffe14d}
.find{position:absolute;right:26px;top:14px;width:480px;height:52px;background:#fff;border:1px solid #c6ccd2;border-radius:9px;box-shadow:0 8px 26px rgba(10,22,34,.22);display:flex;align-items:center;padding:0 16px;font:19px Arial,sans-serif;color:#202124}.find span:first-child{flex:1}.find .no{color:#c5221f;font-weight:700}.find .yes{color:#188038}
/* the table */
.sh{position:absolute;inset:0;background:#fff;font-family:Arial,sans-serif}.sh .bar{height:44px;border-bottom:1px solid #dfe3e7;display:flex;align-items:center;padding:0 18px;font-size:17px;color:#202124;gap:14px}.sh .bar i{width:22px;height:28px;background:#188038;border-radius:3px}.sh table{border-collapse:collapse;margin-top:0}.sh td,.sh th{border:1px solid #dfe3e7;height:50px;padding:0 15px;font-size:20px;color:#202124;font-weight:400;text-align:left;white-space:nowrap}.sh th{background:#f8f9fa;height:26px;font-size:14px;color:#5f6368;text-align:center}.sh td:first-child{background:#f8f9fa;width:44px;text-align:center;font-size:14px;color:#5f6368;padding:0}.sh .hd td{font-weight:700;background:#eef4ff}.sh .hd td:first-child{background:#f8f9fa;font-weight:400}.sh .bad{background:#fde7e5;color:#a50e0e;font-weight:700}.sh .ok{background:#e6f4ea}
/* where else they are listed */
.wb td{height:54px}.wb td:nth-child(2){width:300px}.wb td:nth-child(3){width:150px}.wb td:nth-child(4){width:400px}.wb td:nth-child(5){width:290px}.wb .yes{color:#188038;font-weight:700}.wb .no{color:#c5221f;font-weight:700}.wb .q{color:#80868b}.wb .dif{background:#fde7e5;color:#a50e0e;font-weight:700}.wb .me td{background:#f6f9ff}
/* two phones on a slow connection */
.race{position:absolute;inset:0;background:#e6eaee}.race .p{position:absolute;top:22px;width:262px;height:520px;border-radius:38px;background:#10181f;padding:10px;box-shadow:0 14px 36px rgba(10,22,34,.28)}.race .p>div{width:242px;height:500px;border-radius:29px;overflow:hidden;background:#fff}.race .p img{width:242px}.race .c{position:absolute;top:46px;width:270px}.race .c h4{font-size:23px;line-height:1.2;color:#1d2730}.race .c b{display:block;font-size:66px;letter-spacing:-.03em;font-variant-numeric:tabular-nums;color:#1d2730;margin-top:8px}.race .c span{font-size:17px;color:#4b5864;display:block;line-height:1.35}.race .foot{position:absolute;left:0;right:0;bottom:84px;text-align:center;font-size:15px;color:#5a6772}
/* the check list */
.cl{position:absolute;inset:0;padding:20px 34px 0;background:#fff}.cl h3{font-size:25px;color:#17212b;margin-bottom:12px}.cl .cols{column-count:3;column-gap:26px;height:512px;column-fill:auto}.cl .c4{column-count:4;column-gap:18px}.cl .few{column-count:2;column-gap:60px;height:530px}.cl .few li{font-size:19px;line-height:30px}.cl .few li i{width:21px;height:21px;font-size:14px}.cl .few h4{font-size:17px;margin-top:2px}.cl h4{font-size:14.5px;color:#53606c;margin:0 0 3px;break-after:avoid}.cl li+h4{margin-top:9px}.cl li{list-style:none;display:flex;gap:8px;align-items:center;font-size:14.5px;line-height:22px;color:#1d2730;white-space:nowrap;overflow:hidden;break-inside:avoid}.cl li i{flex:none;width:17px;height:17px;border-radius:4px;display:grid;place-items:center;font:700 12px Arial;color:#fff;background:#1e8e3e}.cl li.x i{background:#d93025}.cl li b{font-weight:400}.cl li.x b{font-weight:600}
"""

JS = r"""
const L = __LINES__, FEED = __FEED__, LV = __LEVELS__, FACE = __FACE__, WINS = __WINS__, RACE = __RACE__, MARKS = __MARKS__;
const $ = id => document.getElementById(id), E = p => p <= 0 ? 0 : p >= 1 ? 1 : (p < .5 ? 4*p*p*p : 1 - Math.pow(-2*p + 2, 3) / 2), EO = p => p <= 0 ? 0 : p >= 1 ? 1 : 1 - Math.pow(1 - p, 3), mix = (a, b, p) => a + (b - a) * p;
const flick = (p, n) => { if (p >= 1) return 1; if (p <= 0) return 0; const k = p * n, i = Math.floor(k); return (i + EO(Math.min(1, (k - i) / .82))) / n; };
// pen strokes, a little shaky like a real hand
const rnd = s => () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
const layers = {}; const layer = k => { if (layers[k]) return layers[k]; const host = k === 'screen' ? document.body : k === 'feed' ? $('list') : document.querySelector('#w-' + k + '>.pg') || $('w-' + k), s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); if (k === 'screen') { s.id = 'scr'; s.style.zIndex = 7; } else s.setAttribute('class', 'ov'); s.setAttribute('width', 1280); s.setAttribute('height', k === 'screen' ? 720 : 9000); host.append(s); return layers[k] = s; };
const MK = MARKS.map(m => { let b = m.box; if (typeof b === 'string') { const e = document.querySelector('#w-' + m.win + ' ' + b); if (!e) return null; const r = e.getBoundingClientRect(), o = $('w-' + m.win).getBoundingClientRect(); b = {x: r.left - o.left, y: r.top - o.top, w: r.width, h: r.height}; }
  const q = rnd(m.seed * 7919 + 11), pts = []; for (let i = 0; i < 6; i++) q();
  if (m.k === 'u') for (let i = 0; i < 10; i++) pts.push([b.x - 3 + (b.w + 8) * i / 9, b.y + b.h + m.py + (q() - .5) * 3.4]);
  else { const cx = b.x + b.w / 2, cy = b.y + b.h / 2, rx = b.w / 2 + m.px, ry = b.h / 2 + m.py, a0 = -2.6 + q() * .6; for (let i = 0; i < 43; i++) { const a = a0 + (2 * Math.PI + .45) * i / 42, k = 1 + .05 * Math.sin(3 * a + m.seed) + (q() - .5) * .03; pts.push([cx + rx * k * Math.cos(a), cy + ry * k * Math.sin(a)]); } }
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('class', 'mk'); p.setAttribute('d', 'M' + pts.map(v => v.map(x => x.toFixed(1)).join(',')).join(' L')); layer(m.layer).append(p); return {p, l: m.l, at: m.at, len: p.getTotalLength()}; }).filter(Boolean);
// a zoom point or a cursor given as "this element"
for (const s of L) for (const k of ['at', 'cursor']) if (typeof s[k] === 'string') { const e = document.querySelector('#w-' + s.win + ' ' + s[k]); if (!e) { s[k] = null; continue; } const r = e.getBoundingClientRect(), o = $('w-' + s.win).getBoundingClientRect(); s[k] = [r.left - o.left + (k === 'at' ? Math.min(r.width, 300) / 2 : 60), r.top - o.top + r.height / 2 + (k === 'at' ? 0 : 16)]; }
const AP = [...document.querySelectorAll('[data-a]')].map(e => ({e, a: +e.dataset.a, v: -1}));
let last = '';
window.__seek = t => {
  let i = L.findIndex(s => t < s.t1); if (i < 0) i = L.length - 1; const s = L[i], q = L[i - 1], u = Math.max(0, t - s.t0), dur = s.t1 - s.t0, tabOf = w => (WINS[w] || {}).tab, same = q && q.win === s.win, sig = [];
  // which page is in front (the first quarter second still shows the page before: the click has to land first)
  const swap = same || !q ? 0 : .28, win = u < swap ? q.win : s.win;
  for (const w of document.querySelectorAll('.win')) w.style.visibility = w.id === 'w-' + win ? 'visible' : 'hidden'; sig.push(win);
  const meta = WINS[win] || {}; document.querySelectorAll('.tab').forEach(e => { e.classList.toggle('on', e.dataset.k === meta.tab); e.hidden = +e.dataset.from > t || +e.dataset.to < t; });
  if ($('url').dataset.v !== meta.url) { $('url').innerHTML = meta.url || ''; $('url').dataset.v = meta.url; }
  // camera; two pictures of the same page (before and after a click) keep the place
  const near = q && !same && tabOf(q.win) === tabOf(s.win) && (WINS[s.win] || {}).keep && (WINS[q.win] || {}).keep, kept = same || near;
  const far = Math.abs((s.scroll ?? 0) - (kept ? q.scroll ?? 0 : 0)), mv = Math.min(dur * .62, s.flicks > 1 ? .55 + s.flicks * .34 : .85), sp = s.flicks > 1 ? flick(u / mv, s.flicks) : E(u / mv);
  const from = kept ? (q.scroll ?? 0) : 0, to = s.scroll ?? from, sc = u < swap ? (q.scroll ?? 0) : mix(from, to, kept || s.flicks > 1 ? sp : 1);
  const zf = kept ? q.zoom : 1, zp = E((u - (s.flicks > 1 ? mv * .72 : .1)) / 1.0), z = u < swap ? q.zoom : mix(zf, s.zoom, zp), a0 = kept && q.at ? q.at : (s.at || [640, 328]), a1 = s.at || a0;
  const ax = u < swap && q.at ? q.at[0] : mix(a0[0], a1[0], zp), ay = u < swap && q.at ? q.at[1] : mix(a0[1], a1[1], zp);
  const ox = Math.min(0, Math.max(1280 - 1280 * z, 640 - ax * z)) * (z > 1 ? 1 : 0), oy = Math.min(0, Math.max(656 - 656 * z, 328 - ay * z)) * (z > 1 ? 1 : 0);
  $('cam').style.transform = `translate(${ox.toFixed(2)}px,${oy.toFixed(2)}px) scale(${z.toFixed(4)})`; sig.push(ox.toFixed(1), oy.toFixed(1), z.toFixed(3), sc.toFixed(1));
  const pg = document.querySelector('#w-' + win + '>.pg'); if (pg && win !== 'maps') pg.style.transform = `translateY(${(-sc).toFixed(1)}px)`;
  if (win === 'maps' && FEED) $('list').style.transform = `translateY(${(-sc).toFixed(1)}px)`;
  if (meta.phone) { const im = document.querySelector('#w-' + win + ' .ph img'), top = s.scroll != null && !meta.auto ? -sc * .723 : -mix(0, Math.min(meta.auto || 260, Math.max(0, im.offsetHeight - 580)), E((u - .5) / (dur - .7))); im.style.top = top + 'px'; const sv = document.querySelector('#w-' + win + ' svg.ov'); if (sv) sv.style.top = (top + sc * .723) + 'px'; sig.push(top.toFixed(1)); }
  // typing the search
  const ty = $('type'); if (ty) { const full = L[0].typed, n = i === 0 ? Math.floor(Math.max(0, u - .5) / .055) : 999; ty.style.visibility = i === 0 && n < full.length ? 'visible' : 'hidden'; if (n < full.length) { ty.textContent = full.slice(0, n) + (Math.floor(u * 2) % 2 ? '|' : ''); sig.push(ty.textContent); } const v = $('veil'); v.style.opacity = i === 0 ? 1 - E((u - .75 - full.length * .055) / .25) : 0; sig.push(v.style.opacity); }
  // the find box in the page source
  const fd = document.querySelector('#w-' + win + ' .find'); if (fd) { const k = L.findIndex(x => x.win === win && x.typed), f = L[k], n = f ? Math.floor((t - f.t0 - .9) / .07) : 0, tx = f ? f.typed.slice(0, Math.max(0, n)) : ''; fd.children[0].textContent = tx + (f && n < f.typed.length && Math.floor(t * 2) % 2 ? '|' : ''); fd.children[1].style.visibility = f && n > f.typed.length + 3 ? 'visible' : 'hidden'; sig.push(tx, fd.children[1].style.visibility); }
  // things that appear while talking
  for (const x of AP) { const v = +E((t - x.a) / .16).toFixed(2); if (v !== x.v) { x.v = v; x.e.style.opacity = v; if (x.e.closest('.win').id === 'w-' + win) sig.push(x.a + ':' + v); } }
  // two phones loading
  if (win === 'race' && RACE) { const k = L.findIndex(x => x.win === 'race'), run = Math.max(0, t - L[k].t0 - .55) * RACE.speed; RACE.p.forEach((p, n) => { const f = p.f.findLast(v => run >= v[0]) || p.f[0], im = $('rc' + n); if (im.dataset.v !== f[1]) { im.src = f[1]; im.dataset.v = f[1]; } const v = Math.min(run, p.end).toFixed(1), el = $('rt' + n); el.textContent = v + ' s'; el.style.color = run >= p.end ? (p.mine ? '#c4211b' : '#188038') : ''; sig.push(f[1], v); }); }
  // pen marks
  for (const m of MK) { const ln = L[m.l], a = ln.t0 + (ln.t1 - ln.t0) * m.at, on = (i === m.l) || (i === m.l + 1 && L[i].win === ln.win && t < L[i].t0 + .25), p = on ? E((t - a) / .62) : 0; m.p.style.strokeDasharray = m.len; m.p.style.strokeDashoffset = m.len * (1 - p); m.p.style.visibility = p > 0 ? 'visible' : 'hidden'; if (on) sig.push(p.toFixed(2)); }
  // cursor
  const at = k => { for (let j = k; j >= 0; j--) if (L[j].cursor) return L[j].cursor; return [760, 470]; };
  const c0 = q ? at(i - 1) : [820, 520], c1 = at(i), early = s.click ? .26 : .9, cp = E((u - (s.click ? 0 : .12)) / early), bend = Math.sin(cp * Math.PI) * Math.min(60, Math.hypot(c1[0] - c0[0], c1[1] - c0[1]) * .12);
  const cx = mix(c0[0], c1[0], cp) + bend * (i % 2 ? 1 : -1), cy = mix(c0[1], c1[1], cp) - bend * .6; $('cur').style.transform = `translate(${cx.toFixed(1)}px,${(cy + 64 * (s.click && cy < 40 ? 0 : 1)).toFixed(1)}px)`; $('cur').style.opacity = win === 'bye' ? 0 : 1; sig.push(cx.toFixed(1), cy.toFixed(1));
  const rp = s.click ? (u - .2) / .4 : -1; $('rip').style.opacity = rp > 0 && rp < 1 ? 1 - rp : 0; $('rip').style.transform = `translate(${(c1[0] - 18).toFixed(0)}px,${(c1[1] + 46).toFixed(0)}px) scale(${(.4 + rp * .8).toFixed(2)})`; sig.push(rp > 0 && rp < 1 ? rp.toFixed(2) : '');
  // the counter: every problem that was shown
  const fs = L.slice(0, i + 1).filter(x => x.found && t >= x.t0 + .8), n = fs.length, cur = fs[n - 1], co = $('cnt'), vis = n && !/^(new|bye|list)/.test(s.win) ? 1 : 0; co.style.opacity = vis; if (vis) { co.querySelector('b').textContent = n; co.querySelector('p').textContent = cur.found.slice(0, Math.max(0, Math.floor((t - cur.t0 - .8) / .03))); const k = Math.max(0, 1 - (t - cur.t0 - .8) / .35); co.querySelector('b').style.transform = `scale(${(1 + k * .5).toFixed(3)})`; sig.push(n, co.querySelector('p').textContent, k.toFixed(2)); }
  if (win === 'bye') { const p = E(u / .5); document.querySelector('#w-bye .card').style.opacity = p; sig.push(p.toFixed(2)); }
  // captions, a few words at a time
  const c = s.caps.findLast(x => t >= x[0]) || s.caps[0], cap = $('cap'); if (cap.textContent !== c[1]) cap.textContent = c[1]; const beside = meta.phone; cap.style.left = beside ? '1036px' : '50%'; cap.style.width = beside ? 'max-content' : ''; cap.style.maxWidth = beside ? '430px' : ''; cap.style.bottom = beside ? '150px' : ''; sig.push(c[1]);
  if (FACE.n) { const lv = LV[Math.floor(t / .05)] || 0, k = FACE.n > 1 ? (f => f < FACE.n ? f : 2 * FACE.n - 2 - f)(Math.floor(t * 10) % Math.max(1, 2 * FACE.n - 2)) : 0; const f = 'face' + String(k).padStart(3, '0') + '.jpg'; if ($('fi').getAttribute('src') !== f) $('fi').src = f; $('face').style.boxShadow = `0 0 0 ${(2 + lv * .9).toFixed(1)}px rgba(37,99,235,.55),0 10px 26px rgba(8,18,28,.4)`; sig.push(k, lv); }
  const S = sig.join('~'), changed = S !== last; last = S; return changed;
};
window.__total = L[L.length - 1].t1;
"""


def captions(line: Line, talk: float) -> list[tuple[float, str]]:
    """The sentence in pieces of up to about nine words, timed by their length."""
    words, parts, cur = line.text.split(), [], []
    for w in words:
        cur.append(w)
        if (len(cur) >= 5 and w[-1] in ".,?!") or len(cur) >= 10:
            parts.append(" ".join(cur))
            cur = []
    if cur:
        if parts and len(cur) < 3:
            parts[-1] += " " + " ".join(cur)
        else:
            parts.append(" ".join(cur))
    total, t, out = sum(len(p) for p in parts) or 1, line.t0, []
    for p in parts:
        out.append((round(t, 2), p))
        t += talk * len(p) / total
    return out


# ── the small tools ─────────────────────────────────────────────────
e = html.escape
PHONE_BAR = "<div class='tb'>Phone view <i>390</i> x <i>844</i> 75%</div>"          # like the phone mode of a browser


def color_code(line: str) -> str:
    """One line of HTML the way a browser's "view source" colors it."""
    out, pos = [], 0
    for m in re.finditer(r"<!--.*?(?:-->|$)|</?[A-Za-z!][^>]*>?", line):
        out.append(e(line[pos:m.start()]))
        t = m.group(0)
        if t.startswith("<!--"):
            out.append(f"<span class='cm'>{e(t)}</span>")
        else:
            parts = re.split(r"([\w:-]+)(=)(\"[^\"]*\"?|'[^']*'?|[^\s>]+)", t)
            s = "".join(f"<span class='at'>{e(p)}</span>" if k % 4 == 1 else e(p) if k % 4 == 2 else f"<span class='vl'>{e(p)}</span>" if k % 4 == 3 else e(p) for k, p in enumerate(parts))
            out.append(f"<span class='tg'>{s}</span>")
        pos = m.end()
    out.append(e(line[pos:]))
    return "".join(out)


def google_html(rows: list[dict[str, Any]], a: dict[str, float]) -> str:
    """The result as Google draws it: theirs, the one above them, and a better one."""
    out = []
    for i, r in enumerate(rows):
        key = f"g{i + 1}"
        tag = f"<div class='tag'>{e(r['tag'])}</div>" if r.get("better") else ""
        out.append(f"<div class='r{' better' if r.get('better') else ''}' id='{key}'{app(key, a)}>{tag}<div class='s'><div class='ic'>{'' if r.get('icon', True) else '&#127760;'}{e(r['name'][:1]) if r.get('icon', True) else ''}</div><div><div class='n'>{e(r['name'])}</div><div class='u'>{e(r['url'])}</div></div></div>"
                   f"<div class='t'>{e(r['title'])}</div><div class='d{'' if r.get('desc') else ' none'}'>{e(r.get('desc') or '(nothing written here, so Google picks something from the page)')}</div></div>")
    return "<div class='g'><h3>Preview: how Google shows a page in the results</h3>" + "".join(out) + "</div>"


def app(key: str, a: dict[str, float]) -> str:
    return f" data-a='{a[key]:.2f}'" if key in a else ""


def source_html(lines: list[str], term: str, hits: int) -> str:
    rows = "".join(f"<p data-n='{i + 1}'>{re.sub(re.escape(term), lambda m: '<mark>' + m.group(0) + '</mark>', color_code(x), flags=re.I) if hits else color_code(x)}</p>" for i, x in enumerate(lines[:27]))
    return f"<div class='src'>{rows}</div><div class='find'><span></span><span class='{'yes' if hits else 'no'}'>{'1/' + str(hits) if hits else '0/0'}</span></div>"


def sheet_html(title: str, head: list[str], rows: list[dict[str, Any]], a: dict[str, float]) -> str:
    """``rows``: {"id", "cells": [label, yours, others...], "bad": True}"""
    n = len(head)
    letters = "".join(f"<th style='width:{330 if i == 0 else 205}px'>{chr(65 + i)}</th>" for i in range(n))
    body = "".join(f"<tr id='{r['id']}'><td>{k + 2}</td>" + "".join(f"<td class='{'bad' if j == 1 and r.get('bad') else 'ok' if j > 1 and r.get('bad') else ''}'><span{app(r['id'], {r['id']: a[r['id']] + .12 * j} if r['id'] in a else {})}>{e(str(c))}</span></td>" for j, c in enumerate(r["cells"])) + "</tr>" for k, r in enumerate(rows))
    empty = "".join(f"<tr><td>{len(rows) + 2 + k}</td>" + "<td></td>" * n + "</tr>" for k in range(max(0, 9 - len(rows))))
    return f"<div class='sh'><div class='bar'><i></i>{e(title)}</div><table><tr><th></th>{letters}</tr><tr class='hd'><td>1</td>{''.join(f'<td>{e(h)}</td>' for h in head)}</tr>{body}{empty}</table></div>"


def places_html(title: str, rows: list[dict[str, Any]], a: dict[str, float]) -> str:
    """``rows``: {"id", "name", "found": bool, "address", "phone", "bad_address", "bad_phone", "me"}"""
    body = "".join(f"<tr id='{r['id']}'{' class=me' if r.get('me') else ''}><td>{k + 2}</td>" + "".join(f"<td{f' class={c}' if c else ''}><span class='{sp}'{app(r['id'], {r['id']: a[r['id']] + .09 * j} if r['id'] in a else {})}>{e(t)}</span></td>" for j, (t, sp, c) in enumerate((
        (r["name"], "nm", ""), ("yes" if r["found"] else "not found", "yes" if r["found"] else "no", ""), (r.get("address") or ("" if not r["found"] else "not shown"), "ad" if r.get("address") else "ad q", "dif" if r.get("bad_address") else ""), (r.get("phone") or ("" if not r["found"] else "not shown"), "te" if r.get("phone") else "te q", "dif" if r.get("bad_phone") else "")))) + "</tr>" for k, r in enumerate(rows))
    empty = "".join(f"<tr><td>{len(rows) + 2 + k}</td><td></td><td></td><td></td><td></td></tr>" for k in range(max(0, 9 - len(rows))))
    return f"<div class='sh wb'><div class='bar'><i></i>{e(title)}</div><table><tr><th></th><th>A</th><th>B</th><th>C</th><th>D</th></tr><tr class='hd'><td>1</td><td>Place</td><td>Listed</td><td>Address there</td><td>Phone there</td></tr>{body}{empty}</table></div>"


def checklist_html(groups: list[tuple[str, list[dict[str, Any]]]], good: int, fix: int, t0: float | None) -> str:
    out, k = [], 0
    for name, rows in groups:
        out.append(f"<h4>{e(name)}</h4>")
        for c in rows:
            ok = c["state"] == "good"
            out.append(f"<li id='c-{e(c.get('key', ''))}' class='{'' if ok else 'x'}'{f' data-a={t0 + .35 + k * .045:.2f}' if t0 is not None else ''}><i>{'&#10003;' if ok else '!'}</i><b>{e(c['title'])}</b></li>")
            k += 1
    return f"<div class='cl'><h3>What I checked: {good + fix} points, {good} are fine, {fix} need work</h3><div class='cols{' c4' if k + len(groups) > 62 else ' few' if k + len(groups) <= 30 else ''}'>{''.join(out)}</div></div>"


def race_html(names: list[str], ends: list[float], speed: float) -> str:
    one = len(names) == 1
    pos = [(330, 640)] if one else [(70, 350), (660, 940)]
    cells = "".join(f"<div class='p' style='left:{x}px'><div><img id='rc{i}'></div></div><div class='c' style='left:{c}px'><h4>{e(n)}</h4><b id='rt{i}'>0.0 s</b><span>until the main part of the page is there</span></div>" for i, (n, (x, c)) in enumerate(zip(names, pos, strict=False)))
    return f"<div class='race'>{cells}<div class='foot'>Both opened on a slow phone connection (the setting Google's own test tool uses){f', shown {speed:.0f} times faster' if speed > 1.2 else ''}</div></div>".replace("Both opened", "Opened" if one else "Both opened")


# ── putting it together ─────────────────────────────────────────────
def build(f: dict[str, Any], lines: list[Line], talks: list[float], levels: list[int], faces: int) -> str:
    """``f``: maps, shots {window: {"img", "url", "title", "tab", "secure", "phone", ...}}, google, source, sheet, race, checks, spoken, sender, agency."""
    maps, shots = f.get("maps"), f.get("shots") or {}
    first: dict[str, float] = {}
    end: dict[str, float] = {}
    for ln in lines:
        first.setdefault(ln.win, ln.t0)
        end[ln.win] = ln.t1
    a = {k: ln.t0 + d for ln in lines for k, d in ln.show}
    wins: dict[str, dict[str, Any]] = {}
    tabs: list[tuple[str, str, float]] = []
    parts: list[str] = []

    def add(key: str, title: str, url: str, body: str, tab: str | None = None, secure: bool = True, **kw: Any) -> None:
        if key not in first:
            return
        wins[key] = {"url": ("" if secure else "<span class='ns'>Not secure</span> &nbsp;") + e(url), "tab": tab or key, **kw}
        if not tab or not any(t[0] == tab for t in tabs):
            tabs.append((tab or key, title, first[key]))
        parts.append(f"<div class='win' id='w-{key}'>{body}</div>")

    if maps:
        fd, sb = maps["feed"], maps["search"] or {"x": 113, "y": 28, "w": 260, "h": 24}
        add("maps", f"{maps['query']} - Google Maps", "google.com/maps/search/" + maps["query"].replace(" ", "+"),
            f"<img src='{f['maps_img']}' width='1280'><div id='feed' style='left:{fd['x']}px;top:{fd['y']}px;width:{fd['w']}px;height:{fd['h']}px'><div id='list'><img src='{f['list_img']}'>"
            f"</div></div><div id='veil' style='position:absolute;left:80px;top:72px;width:416px;height:584px;background:#fff'></div>"
            f"<div id='type' style='left:{sb['x']}px;top:{sb['y']}px;width:{sb['w'] + 6}px;height:{sb['h']}px'></div>")
    for ln in lines:                                            # in the order they are shown
        key = ln.win
        if key in wins or key in ("maps", "bye"):
            continue
        if key == "google" and f.get("google"):
            add(key, "Google result preview", "google result preview", google_html(f["google"], a))
        elif key == "source" and f.get("source"):
            add(key, "view-source", "view-source:" + f["source"]["url"], source_html(f["source"]["lines"], f["source"]["term"], f["source"]["hits"]))
        elif key == "sheet" and f.get("sheet"):
            add(key, "Compare - table", "table: you and the ones above you", sheet_html(f["sheet"]["title"], f["sheet"]["head"], f["sheet"]["rows"], a))
        elif key == "web" and f.get("places"):
            add(key, "Where else you are listed", "table: where else you are listed", places_html(f["places"]["title"], f["places"]["rows"], a))
        elif key == "list" and f.get("checks"):
            add(key, "Check list", "check list", checklist_html(f["checks"], f["totals"]["good"], f["totals"]["fix"], first["list"]))
        elif key == "race" and f.get("race"):
            add(key, "Slow phone test", "slow phone test", race_html([p["name"] for p in f["race"]["p"]], [p["end"] for p in f["race"]["p"]], f["race"]["speed"]))
        elif key in shots:
            s = shots[key]
            if s.get("phone"):
                body = f"<div class='dev'>{PHONE_BAR}<div class='ph'><div><img src='{s['img']}'>" + (f"<img class='bar' src='{s['bar']}'>" if s.get("bar") else "") + "</div></div></div>"
            else:
                body = f"<div class='pg'><img src='{s['img']}' width='1280'></div>"
            add(key, s["title"], s["url"], body, tab=s.get("tab"), secure=s.get("secure", True), **{k: s[k] for k in ("phone", "auto", "keep") if s.get(k)})
    who = " | ".join(x for x in (f.get("sender"), f.get("agency")) if x)
    wins["bye"] = {"url": "", "tab": "new" if "new" in shots else ""}
    back = f.get("back")
    parts.append("<div class='win' id='w-bye'><div id='bye' style='position:absolute;inset:0;overflow:hidden'>" + (f"<img class='shot' src='{back}'>" if back else "")
                 + f"<div class='card'><h2>Just reply to my email</h2><p>{('The new website is right under this video.' if f.get('link') else 'I will send you the link to the new website.') if 'new' in shots else 'Happy to help.'}</p>{f'<div class=who>{e(who)}</div>' if who else ''}</div></div></div>")
    data = [{**{k: getattr(ln, k) for k in ("win", "scroll", "zoom", "at", "cursor", "click", "flicks", "found", "typed", "t0", "t1")}, "caps": captions(ln, talk)} for ln, talk in zip(lines, talks, strict=True)]
    marks = [{**m, "l": k, "win": ln.win, "layer": "feed" if m["layer"] == "list" else "screen" if m["layer"] == "screen" else ln.win} for k, ln in enumerate(lines) for m in ln.marks]
    race = f.get("race") and {"speed": f["race"]["speed"], "p": [{"f": p["frames"], "end": p["end"], "mine": bool(p.get("mine"))} for p in f["race"]["p"]]}
    js = JS
    for key, v in (("__LINES__", data), ("__FEED__", maps["feed"] if maps else None), ("__LEVELS__", levels), ("__FACE__", {"n": faces}), ("__WINS__", wins), ("__RACE__", race or None), ("__MARKS__", marks)):
        js = js.replace(key, json.dumps(v).replace("</", "<\\/"))
    ends = {t: max(end[k] for k, w in wins.items() if w["tab"] == t and k in end) for t, _, _ in tabs}
    many = len(tabs) > 7                                        # like a person: close what is done when the bar is full
    bar = "".join(f"<div class='tab' data-k='{k}' data-from='{max(0, t - 0.3):.2f}' data-to='{ends[k] + 6 if many and k not in ('maps', 'new') else 9999:.2f}'>{e(title)}</div>" for k, title, t in tabs)
    preload = "".join(f"<img src='{x[1]}'>" for p in (f.get("race") or {}).get("p", []) for x in p["frames"]) if "race" in first else ""
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body><div id='chrome'><div id='tabs'>{bar}</div><div id='addr'><i>&#8592;</i><i>&#8594;</i><i>&#8635;</i><div id='url'></div></div></div>"
            f"<div id='view'><div id='cam'>{''.join(parts)}</div></div><div id='cnt'><b>0</b><span>to fix so far</span><p></p></div><div id='rip'></div>"
            "<svg id='cur' viewBox='0 0 24 24'><path d='M4 2 L4 19.5 L8.6 15.4 L11.6 22 L14.4 20.7 L11.5 14.4 L17.6 14.2 Z' fill='#fff' stroke='#10181f' stroke-width='1.5' stroke-linejoin='round'/></svg>"
            + ("<div id='face'><img id='fi' src='face000.jpg'></div>" if faces else "") + f"<div id='cap'></div><div style='position:absolute;left:-9999px;top:0;width:10px;height:10px;overflow:hidden'>{preload}</div><script>{js}</script></body></html>")


def uri(folder: Path, name: str) -> str:
    return (folder / name).resolve().as_uri()
