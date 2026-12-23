# PROGRESS

## Current Status
- Current phase: **all phases (0–10) + Rounds 2–5 built and self-tested**. Remaining: owner's live runs on a real PC/network (see "Next Steps").
- Latest: Elite Phase 9 (23 Dec 2026, branch `claude/phase-9-full-audit`, built on Phase 8): full check with proof, whole websites as previews, the film that walks through the check, Citation Builder with a Chrome form filler, update.bat, check of the whole tool.
- Before: Elite Phase 8 (22 Dec 2026, branch `claude/phase-8-sites-video`, built on Phase 7): detailed landing pages in 8 designs, study of the top businesses' homepages, video v3 with voice, action bar on the lead page, wrong-stars fix.
- Before: Elite Phase 7 (21 Dec 2026, branch `claude/phase-7-global`, built on Phase 4): UK / Canada / Australia / Germany, personal page per lead, night check, owner sources, daily backup.
- Before: Elite Phase 4 (21 Dec 2026, branch `claude/phase-4-video-v2`, built on Phase 5): video audit v2 + website bot-check fix.
- Before: Elite Phase 5 (21 Dec 2026, branch `claude/phase-5-citations`): Citation Engine v2 + Citation Bank — see PROJECT_STATUS.md.
- Before: Elite Phase 3 (21 Dec 2026, branch `claude/phase-3-rank-matrix`): Rank Matrix + Underdog.
- Before: Elite Phase 2 (21 Dec 2026, branch `claude/phase-2-lead-types`): lead types by offer.
- Before: Elite Phase 1 (21 Dec 2026, branch `claude/phase-1-area-picker`): area picker + money score.
- Before: Elite Phase 0 (20 Dec 2026, branch `claude/phase-0-firecrawl-v2`): Firecrawl moved to API v2 + faster domain step.
- Before: Round 6 (Dec 2026, branch `claude/leadengine-10x`): Simple mode UI + 15 "10x" features + 3 reply fixes + Round 7. 370 tests pass. Waiting on the owner's live test (USER_GUIDE section 0) and MailWizz API key.
- Before: Round 5 (lead-finding engine L1–L8, Lead Hunter). 294 tests pass.
- Last completed step: Round 4 (area explorer, reviews audit, money insights, pro landing page, citations,
  whole-site audit + content gap, rank tracking, agency detector, new-business radar). 267 tests pass.
- Previous: Round 3: real-world testing with the owner's keys (live Google Maps, live Google SERP, real
  websites, Firecrawl). Bugs found in those runs are fixed, and the Settings page, live results, Firecrawl and My
  targets are added. 243 tests pass.
- Owner tested on Windows: dashboard runs; found "–" (unchecked) shown for Google Ads on Prime Dumpster -> fixed (see Round 2)
- Waiting on: owner:
  - a free PageSpeed key;
  - optionally an AI key, Netlify and a mailbox;
  - which next features to build (see "Next Steps").

### Final summary (what you have now)
| Area | What it does | Command / place |
|---|---|---|
| Discovery | Free Google Maps scraping of a whole ZIP with an adaptive grid; many ZIPs / whole city as one resumable job; paid APIs only fill gaps for top leads | `discover`, `scan`, dashboard "New scan" |
| Storage | One SQLite database (Postgres-ready), every result cached with expiry, credits tracked | `credits`, `backup`, `prune` |
| Emails | mailto / Cloudflare-protected / JSON-LD / obfuscated / JS emails, owner names, pattern guesses, MX/SMTP verification, confidence 0–100 | `emails`, `find-email` |
| Website Score | 0–100 + plain reasons: mobile, speed, HTTPS, age, tech, conversion basics, screenshots, optional AI design review | `website` |
| Google Ads | live search ads, Local Services Ads, Maps sponsored, site tags, Ads Transparency → Active / Likely / Past / None | `ads` |
| Opportunity | weighted score, Hot / Warm / Cold / Skip + one-line reason, ZIP ranking | `score`, `leads`, `zips` |
| Dashboard + CRM | filters, lead pages, pipeline, notes, never-contact-twice, CSV/Excel/Sheets export, background jobs | `ui` |
| Previews | modern one-page concept site per lead (3 styles), noindex + clear banner, Netlify/Cloudflare publish | `preview` |
| Outreach | 3 personalised angles + follow-ups from real findings, CAN-SPAM footer; export / IMAP drafts / webhook; opt-in approved+throttled sending, reply/unsubscribe/bounce handling | `draft`, `outreach …`, Outbox page |
| Health | setup check, backups, cleanup, CI | `doctor`, `backup`, `prune` |
| Ads finder | everyone paying Google (search ads, LSA, map ads) across phrase variations x places + ad landing-page audit | `sweep`, dashboard "Ads finder" |
| Rank map | Local-Falcon-style geo-grid Google Maps heatmap, share of top 3 per business | `rankgrid`, dashboard "Rank map" |
| Local SEO | on-page + Google profile + optional authority score with fixes | in scans / deep check |
| Audit report | one shareable page per lead with every finding | lead page "Build audit report" |
| Weekly watch | alerts when a business starts advertising | dashboard "Alerts", `watch`, `monitor`, `schedule.bat` |
| Windows | double-click setup / start / backup / schedule | `setup.bat`, `start.bat`, `backup.bat`, `schedule.bat` |

## Phase Checklist
- [x] Phase 0 — Audit & plan (approved: Path B)
- [x] Phase 1 — Foundation: storage, cache, config, provider interface (self-tested by Claude at owner's request)
- [x] Phase 2 — Scraping engine v2 (Playwright, ZIP grid, proxies) — live-tested: real Google Maps, 20 results per cell
- [x] Phase 3 — Email extraction v2 (+ verification, confidence) — live-tested on real sites (incl. Cloudflare-protected)
- [x] Phase 4 — Website Score (0–100) — live-tested (PageSpeed needs the owner's free key)
- [x] Phase 5 — Google Ads detection — live-tested: real search ads parsed, Maps sponsored listings, SerpAPI captcha fallback
- [x] Phase 6 — Opportunity Score & filtering — built + self-tested (pure scoring, no live dependency)
- [x] Phase 7 — Dashboard & mini CRM — built + self-tested (rendered and checked in a real browser)
- [ ] Phase 8 — Preview landing page generator — built + self-tested; live AI copy + live deploy need owner keys
- [ ] Phase 9 — AI personalised outreach drafts — built + self-tested; live AI drafts, IMAP and SMTP need owner keys
- [x] Phase 10 — Hardening & polish (self-tested; CI on Linux + Windows)

## Phase Log (newest first)
### Elite Phase 9 — Full check, whole websites, Citation Builder, check of the whole tool (2026-12-23, branch `claude/phase-9-full-audit`)
His words (22 Dec): the video names only one or two points, it must feel like a real audit of the whole website and the SEO basics; the landing page
isn't good enough; look at the whole tool again and make it bug free; build the citation part and go beyond the other tools; update his real tool.

| Part | Where | State |
|---|---|---|
| **Full check**: website (every page), SEO basics, Google listing, directories, phone, speed: 20 to 60 points, each with proof, reason and fix. A point that could not be measured is "unknown" and never claimed | `leadengine/audit/` (read, collect, rules, lead, report, trades) | ✅ |
| **Film** built on the check: circles on the real page, Yelp / Facebook / BBB table, Google result with a better title, race against a competitor on a slow phone, table with the three above, the whole list, then the new website. Long (2 to 3 min) or short (90 s); chapters on the page under it | `preview/story.py`, `stage.py`, `video_v3.py` | ✅ |
| **Whole websites**: 5 new looks, home + a page per service + a page per town, booking box, usual prices with source (US), ZIP check, "what's going on?" with first help, counted review topics, schema, own photos first | `sitebuild/site.py`, `templates/site`, `assets/site.js`, `prices.py`, `first_help.py`, `photos.py`, `stock.py` | ✅ |
| Gap in the market counted on 50 real homepages (6 show a price, 1 lets you pick a time, 0 check the ZIP) | `docs/research-plumber-homepages.md` | ✅ |
| **Citation Builder**: 92 checked directories for 5 countries, plan per client by country and trade, one precise finder (free Google in our own browser, stops at a robot check), a different text for every directory, weekly re-check, report + CSV | `leadengine/citations/`, `ui/citation_builder.py` | ✅ |
| **Chrome form filler**: tried on 40 real sign-up pages in 5 countries (nothing sent): fills, marks, never presses a button, never touches passwords or robot checks | `browser-filler/` | ✅ |
| **Emails from the check**: the first email names three real points, the follow-ups a fourth one and a tip; Contact now runs the full check first | `audit/mail.py`, `outreach/compose.py` | ✅ |
| **update.bat**: the tool updates itself in its own folder: backup, new files, old version back when something fails, `--undo` | `scripts/update.py`, Settings → Backups | ✅ |
| **Check of the whole tool** on a copy: 80 page types opened at two screen sizes, 92 buttons pressed, one job of each of the 21 kinds run for real; stress test of the 5 websites (8 kinds of businesses, 6 widths, with and without photos) | see the bug list below | ✅ |

**Found and fixed in the check of the whole tool**
- One dead website held up a whole scan for minutes (it was asked again for every page and every step). Now it is left alone after two tries.
- An empty box, an old link or a crash showed raw program text. Now a normal page with a way back.
- Every time was shown in UTC (five hours off in Pakistan); a call-back reminder rang five hours late.
- The quick citation check said "not on Yelp / Facebook" although the business was there, and once took a firm in another state. Replaced by the new finder everywhere.
- "Price list" and "Word of mouth" designs crashed without prices or reviews; UK/AU times stuck out of the box; a wall of tools was shown for a pet groomer; "we're open" was shown without opening hours.
- "2-10 Thorp Rd" and "10 Thorp Road" counted as two addresses; a supply shop was told to call itself a plumber; the film promised a price on pages without prices.
- A search that was cut short by Google's robot check was kept as the truth for 30 days. Now for one day.
- Tables and lists were wider than the screen on a phone (credits, rescue, keywords, areas, lead details); the client's citation report ran off the page with long links.
- The map in the first scene of the film was often empty (Google refuses its map squares for a whole visit now and then). The tool sees that now, makes a new visit (up to three), and stays close to the list when no map comes.
- "Schedule your appointment by phone" on a competitor's page counted as online booking, and the film then said "none of them has that" next to a table with "yes". Now only a booking service or a button counts, and the film says exactly what was counted.
- Prices in pounds and euros were not seen on websites abroad.
- One huge competitor website made everybody else look small ("they have 70, 51 and 1"). Now the middle one counts, and only those with more pages are named.
- The Windows files (setup, start, update, schedule) speak simple English.
- When the window was closed in the middle of a job, that job stayed "running" for ever. Now it goes on by itself about two minutes after the next start (tested: closed in the middle of a full check, finished after the restart). New "Run again" button for a job that stopped.
- The first email says "you see each point in the video", but the short video could leave one of the three out. Now the points of the email are always in it.
- No voice on Python 3.14 and newer (the voice engine does not exist there yet): the videos were silent. Now the voice gets a small Python of its own, by itself.
- One unsubscribe link in twenty did not work (found by a test that failed only sometimes).
- The updater on Windows: a program folder that was in use could be left half deleted. Now all or nothing.

**Tested on real Windows machines** (GitHub, Python 3.11, 3.12 and 3.15): all tests, setup.bat, update.bat from the version of 22 Dec with a lead and a key, and one full run (check, website, film) for a real business.

### Elite Phase 8 — Landing pages + human-like video (2026-12-22, branch `claude/phase-8-sites-video`)
His test of Phase 7: preview too basic and always the same look; video 20 s with only a name and a phone; buttons too far down.
| Part | Where | State |
|---|---|---|
| Real data: 50 plumber homepages (Katy/Houston, New York) opened and counted | `leadengine/sitebuild/sections.py`, `docs/research-plumber-homepages.md` | ✅ |
| 8 designs, 16 trade packs, fonts/icons bundled, brand color from the logo | `leadengine/sitebuild/` (designs, model, packs, templates, styles) | ✅ |
| Rivals' homepages compared per lead (free, kept 30 days) | `leadengine/sitebuild/study.py` | ✅ |
| Hours, photos, reviews read from the listing before building | `service.preview_facts` | ✅ |
| Video v3: real Maps search, listing, rivals, their site, new page; free natural voice; face window | `preview/video_v3.py`, `preview/screens.py`, `media/kokoro.py` | ✅ |
| Lead page: action bar on top, design picker with pictures | `simple_lead.html`, `scripts/build_design_thumbs.py` | ✅ |
| Bug: a listing without reviews got the stars of a business from "People also search for"; repair job `stars_check` (12 leads at a time, only while the browser is free, marks each lead with `stars_checked`) | `providers/playwright_maps.py`, `service.recheck_stars`, `ui/extra.stars_loop` | ✅ |
| Stress test: 7 kinds of leads x 8 designs x 4 screen widths (224 pages): long names, no reviews, no hours, UK, Australia, unknown trade: nothing sticks out, no empty section, no open gap | `tests/test_sitebuild.py` | ✅ |
| UK/CA/AU pages: local words, phone numbers and towns; call links always with the country code | `sitebuild/model.py`, `geo/countries.towns_near`, `preview/content.tel_link` | ✅ |
| Fresh install from the ZIP: old leads imported, page and video made with one click (voice downloaded by itself) | tested in the sandbox | ✅ |

### Elite Phase 7 — Other countries + personal page per lead (2026-12-21, branch `claude/phase-7-global`)

| What | Proof |
|---|---|
| UK / Canada / Australia / Germany: 18,640 postal codes (GeoNames, CC BY) work as ZIPs; Find page Country; Maps `gl` per country; addresses per country | tests/test_countries.py |
| ~~Cold-email law per country~~ - removed on the owner's request (21 Dec 2026, 21:47); emails are not blocked by country | - |
| Personal page per lead (video, Maps case, live-checked problems, categories incl. primary check, design, booking button) + tracking (open, video 25/50/90 %, booking, design) ; emails link to it | tests/test_personal_page.py; live A&E NYC Plumbing page (5 sections) |
| Germany: German page + A4 letter PDF with QR code (segno, BSD) | tests/test_personal_page.py |
| Night check: same Rank Matrix cells at 9 pm local time (delayed jobs), day vs night, who moves up | tests/test_rank_matrix.py |
| Emails: primary-category / category-gap line, night line | tests/test_rank_matrix.py, test_outreach |
| Owner names: review-reply signatures, Companies House directors, ABN Lookup sole traders, BBB management, German Impressum | tests/test_owner_sources.py (registry answers faked in the shape of the official APIs; not run live - no keys in the sandbox) |
| Daily backup + newer-versions list | tests/test_backup.py |

Not built yet: money score outside the US (needs each country's census data), German video captions / voice.

### Elite Phase 4 — Video audit v2 (2026-12-21, branch `claude/phase-4-video-v2`)

| What | Proof |
|---|---|
| Loom-style 1280×720 MP4: title → Google Maps underdog → their site (browser frame, cursor, hand-drawn circle, zoom) → phone / speed → preview on a phone → soft ending; frame-exact render (page clock stepped, JPEGs piped to ffmpeg) | tests/test_video_v2.py; live A&E NYC Plumbing: 37.9 s, rendered in ~42 s |
| Only real problems: each claim is checked against the live page (tap-to-call, form, review text, “Google reviews” stars picture) | live demo: the old check claimed “no quote form / no tap-to-call” - both were on the page; now dropped; the stars picture is circled with an exact sentence |
| Maps scene picks the clearest underdog (rank 1 first, near the shop, fewest reviews) from the Rank Matrix | live: “NYC Emergency Plumber & Sewer #1 with 13 reviews - you have 145 and show up #4” |
| GIF thumbnail with a play button + “Email code” on the lead page; files staged to the public site | tests/test_video_v2.py (job test) |
| Voice + your intro clip (phone selfie scaled into 1280×720); old phone style kept (Settings → Video settings → Style) | tests/test_personal.py |
| Website check bug: some sites (LiteSpeed / Cloudflare) answer plain requests with a captcha page; the check scored that page. Now: captcha page detected → read with the browser (or Firecrawl), else “shows a bot check” and no score | tests/test_website.py; live topplumbernyc.com 77 (wrong) → 96 |

Not built yet: the owner's own cloned voice (Chatterbox) - needs his 1–2 minute recording.

### Elite Phase 5 — Citation Engine v2 + Citation Bank (2026-12-21, branch `claude/phase-5-citations`)

| What | Proof |
|---|---|
| Citation Bank table + page (filter, CSV, fill from saved checks); every citation check adds its listings (competitors counted) | tests/test_citation_bank.py |
| Deep check: phone in 3 formats, name + city, name + street, address; up to 50 results; duplicates; every other page kept for the bank | live (A&E NYC Plumbing, Firecrawl): 26 listings, MapQuest duplicate, missing Angi / BBB / Nextdoor / Yellow Pages |
| Listing pages opened and compared exactly (browser user agent, Firecrawl fallback, social profiles skipped) | live: "Yahoo Local page shows phone (914) 227-0803, not your Google number (646) 392-7164"; 6 read, 6 blocked |
| Lead page Citations card: score, issues, gap, must-haves from the bank, Deep check button | UI test + screenshot |
| Local footprints per town + niche (6 searches) with a page-text check | live (Katy TX plumbers): 22 real sources; the first try also saved competitors' homepages and people named Katy — fixed |

Not built: Citation Builder (form filling) — waits for the owner's OK.

### Elite Phase 3 — Rank Matrix + Underdog (2026-12-21, branch `claude/phase-3-rank-matrix`)

| What | Proof |
|---|---|
| Rank Matrix: 5 keywords × 5 places (their location, ZIP centre, nearby towns / ZIPs inside the service area), one free Google Maps search per cell | tests/test_rank_matrix.py; live: A&E NYC Plumbing, 25 searches in 129 s, 0 failed |
| Underdogs: smaller competitors (fewer reviews or lower rating) in the top 3 where the lead is not, unless they are 1.5+ km closer to the searcher; visible differences from real data | live: 5 underdogs, e.g. Brooklyn Emergency Plumbing Co (56 reviews) beats A&E (145) in 8 searches; NYC Plumber Co — "the service is in its business name" |
| Local SEO offer from the matrix; competitor email opens with the underdog line; video title card uses it | tests; live lead moved from "Cold (no offer fits)" to "Warm: Local SEO …" |
| Lead page: colour table, underdog list, editable keywords + Run button (job `rank_matrix`) | UI test + screenshot on the live data |
| Fix during the live test: the first version picked towns up to 12 km away (Queens/Brooklyn for a Manhattan shop) — only distance showed; now 3× the ZIP radius (3–12 km), same state first | test_places_stay_in_the_service_area |

### Elite Phase 2 — lead types by offer (2026-12-21, branch `claude/phase-2-lead-types`)

The live run (plumber, 10001) sent all 5 deep checks to big players (3 Roto-Rooter listings + 2 businesses with
400–1,200 reviews) and all 5 ended "Skip"; it also picked `privacy.policy@rotorooter.com` as the best email.

| What | Proof |
|---|---|
| Shortlist before deep checks: chains and shared websites skipped first; wider gate (20+ reviews, OR Maps ads, OR 10+ reviews with no site / recent reviews); order by offer fit, not review count | tests/test_offers.py; live on the cached 10001 scan: old top 5 = 3 Roto-Rooter + 2 giants, new top 5 = mid-size plumbers (132–268 reviews), 53 qualify (was 48) |
| Legal / privacy / sms / opt-out mailboxes never the best email; old leads repaired on rescore | live: the 3 Roto-Rooter leads lost `privacy.policy@` (now no best email) |
| 6 offers (Website rebuild, No website, Ads waste, Local SEO, Unclaimed, Fake competitors) with their own Hot rules; label = best offer; modern site + another offer ≠ Skip; no offer → Cold | live rescore of 258 real leads: No website 44, Unclaimed 38, Local SEO 1 |
| Bug fix: the WordPress version was read from the bundled jQuery (`/wp-includes/js/jquery/jquery.min.js?ver=3.7.1`), so modern WordPress sites were flagged "WordPress 3.7.1 (before 2018)" | found on 2 real sites (Lopez, Taylor Group); test_wordpress_version_is_not_read_from_the_bundled_jquery |
| My leads "What to sell" chips, offer tags on cards, "What to sell them" on the lead page | UI test + screenshots on the live data |

### Elite Phase 1 — area picker + money score (2026-12-21, branch `claude/phase-1-area-picker`)

The owner wanted to see the towns inside a ZIP and pick where to search, and to know which areas have the
homeowners who pay for home services. All data is bundled (no key, no paid service).

| What | Proof |
|---|---|
| Census data per ZIP: homes, owners %, detached houses %, built before 1980 %, median year built, home value (ACS 2020–2024, 33,772 ZIPs) + cities / towns covering each ZIP with land share (2020 ZCTA–Place file, 70,086 rows); rebuild script | `scripts/build_zip_extras.py`; tests on its parsers with sample lines |
| Money score 0–100 (owners 25, houses 20, old homes 25, income 15, home value 15; percentiles weighted by homes; weights in `[area_money]`) | test_money_score_prefers_owner_houses_over_downtown_apartments (30062 Marietta 71 Good vs 75201 Downtown Dallas 30 Low) |
| Find page card: one ZIP → facts, money score + why, town tick boxes, neighborhoods (OpenStreetMap, on click), nearby ZIPs with money score; city/county/state → ZIP table + search order (biggest / best money score) | tests/test_area_picker.py UI tests; screenshots checked (77493, Dallas, TX) |
| Ticked places searched by name ("plumber Katy, TX") on top of the map grid, cached per ZIP + place, only for the typed ZIP; ticked nearby ZIPs searched after it; CLI `--place` | test_discover_searches_ticked_places_by_name_and_shortlists_them, cache + job tests |
| Live: 77493, 1 map cell + "plumber Katy, TX" | grid 85, place search 117, 65 new; 69 s, no paid service |

Not checked live from the sandbox: OpenStreetMap (Overpass) — the sandbox proxy drops that connection; tested with a fake server.

### Elite Phase 0 — Firecrawl API v2 (2026-12-20, branch `claude/phase-0-firecrawl-v2`)

Firecrawl removed API v1 (free plans 10 Dec 2026, everyone 17 Dec 2026; v1 now answers HTTP 410). LeadEngine used v1
everywhere, so every Firecrawl feature failed.

| What | Proof |
|---|---|
| `/v2` base URL; JSON site info as a format object (no `jsonOptions`); search reads `data.web`; map reads link objects; scrape title may be a list | tests/test_firecrawl.py (fake API is strict: v1 → 410, `jsonOptions` → 400) |
| Real credits from `creditsUsed` (top level or `data.metadata`); 410 switches Firecrawl off for the run | test_v2_search_reads_web_results_and_real_credits, test_retired_api_version_stops_firecrawl_for_the_run |
| Citation audit through Firecrawl v2 (phone + name searches, wrong phone on BBB found) | test_citation_audit_through_firecrawl_v2 |
| Settings → Test uses `/v2/team/credit-usage` and shows "key works: 84,849 credits left (plan 100,000)" | tests/test_settings_page.py |
| Live check through the owner's Firecrawl connector: real v2 search (`data.web`, `creditsUsed: 2`) and scrape (`metadata.creditsUsed: 1`, `links` as strings) | 3 credits |
| Live end-to-end run of LeadEngine's own code with the owner's key: Settings Test ("key works: 84,849 credits left"), search, scrape, map (200 pages), AI site info, citation audit | 11 credits |

374 tests pass. New file: PROJECT_STATUS.md (done / waiting / next).

### Round 7 — speed, left menu, bring-over, free citations, personal touches (2026-12-20)

| What | Proof |
|---|---|
| Faster scans: quick website check for all, full check only for weak sites + advertisers; best-first batches of 15 scored at once; PageSpeed pause on 429; shorter waits; time per step in the log | tests/test_speed.py |
| Left sidebar (Simple mode), wider desktop pages, burger menu on phones | screenshots |
| Settings → Bring over keys/settings/old leads (+ pictures, paths re-pointed, backup first) | tests/test_importer.py |
| Free citations + radar lookups via Google in our own browser | test_ads::test_free_citations_search_in_our_own_browser |
| Personal email opener from a real detail (5-star review / ad / Maps rank / years) | tests/test_personal.py |
| Video: "Hi Mike" title card + Maps rank vs #1, your intro clip, free voice-over, MP4 (bundled ffmpeg) | tests/test_personal.py |
| Preview: their own logo + Google listing photo | tests/test_personal.py |

### Round 6 — Simple mode + "10x" features (2026-12-19, branch `claude/leadengine-10x`)

| # | What | Proof |
|---|---|---|
| Fixes | Replies: quoted footer no longer reads as "unsubscribe"; auto-replies only postpone follow-ups; replies from another address/domain/thread are matched | tests/test_replies.py |
| 1 | Permission-first first email (no link, no attachment; link goes in the answer) | test_outreach |
| 2 | One public site for every preview/report/video (VPS / Cloudflare / Netlify / folder), one upload per batch, view tracking -> hot alert | test_hosting |
| 3 | Two job lanes (browser + network) with atomic claim; shared country-wide tiles for multi-ZIP scans (34–58% fewer starting searches) | test_crm_jobs_ui, overlap sim |
| 4 | MailWizz Bridge: new single opt-in list per batch, personal fields P1–P6, campaign on your OK, sync unsubscribes/bounces/sent back | test_mailwizz (fake MailWizz) |
| 5 | Deliverability Guard: SPF/DKIM/DMARC check, auto-pause on bounces/opt-outs/spam, warm-up ramp, mailbox rotation, one-click unsubscribe | test_deliverability |
| 6 | Reply Brain: alert + ready answer draft (+ video link) + webhook | test_replies |
| 7 | Simple mode: Find leads (city / county / state / "near ZIP") → My leads cards → one-screen lead view → Emails; Mailboxes page | test_simple_ui, screenshots |
| 8 | Ad proof screenshots ("seen in X of Y checks") + thumbnails + proof strip | test_ads |
| 9 | Signals inbox (started ads, weak ad page, domain, site down, bad reviews, rank drop) | test_signals |
| 10 | Owner Finder from free license files (FL DBPR preset + any CSV) | test_owners |
| 11 | Accuracy check (free browser / paid SerpAPI), site-vs-Google cross check, stale data warning | test_accuracy + browser e2e |
| 12 | 60-second video audit (phone recording + captions → new design) | test_video (real browser) |
| 13 | What works: reply rates by segment + suggested score weights | test_learn |
| 14 | Team mode: login, roles, give out leads, call list + script + call notes | test_team |
| 15 | Monthly client report; Keyword numbers + money on the table + lost households; AI search visibility (paid, off) | test_monthly, test_keywords_money, test_ai_visibility |

### Round 5 — lead-finding engine, built autonomously and tested live (2026-10-21)

| Step | What | Tested live on |
|---|---|---|
| L1 | **Domain Rescue** (RDAP + WHOIS fallback): grace / redemption / pending delete / for sale / expiring / site down; renew-until and drop dates; weekly domain monitor; optional Porkbun availability | 3 NYC dumpster listings on lapsed `.us` domains |
| L2 | **Fake listing hunter**: cheap TLD, builder site, name/domain mismatch, stuffed name, review burst, shared phone/site, template networks, duplicates → Skip + pitch line | Stratum Lab / Cascade Cool / Luminary Works = 100 |
| L3 | **Google listing profile** + **unclaimed** + Rescue score + owner claim kit | — |
| L4 | **Market Weakness Index** per ZIP + market scan job + Markets page + Areas column | Corona dumpster = easy, Queens junk removal = hard |
| L5 | **Page 1 owners** (ads, LSA, map pack, organic); Google searches use a ZIP location + state (fixed wrong-city results) | — |
| L6 | **Radar**: new registrations NY / CO / OR / CT + find online + add to leads | 126 NY junk/hauling companies in 30 days |
| L7 | **What wins the map pack** (Spearman per signal) + levers per lead + citation gap vs top 3 | junk removal = name/category/reviews, dumpster = distance |
| L8 | **🎯 Lead Hunter**: county → markets → real businesses → domain + ads → Hunt score list | Queens dumpster rental: 7 checked → 4 leads, #1 S & M Prompt Rubbish Removal |

Fixes found while testing:
- Radar fetch / add-to-leads buttons crashed (missing import) → fixed, now covered by a test.
- An empty Google Maps list is retried once.
- Listings with nothing to pitch are dropped from hunts.
- On phones, the top menu overlapped the page → it now scrolls sideways.

294 tests pass.

### Round 4 — elite local-SEO features, tested with real keys (2026-10-07)

Built in the owner's order:
1. **Area explorer** (State → County → Town → ZIP, villages inside towns), scan coverage per keyword, and wealth from
   bundled Census ACS 2023 income / home values (92% of ZIPs, `scripts/add_acs_income.py`).
2. **Google reviews audit**:
   - negatives and unanswered ones, with suggested replies;
   - reply rate, review speed, complaint themes, Google topics.

   Plus a **free Ads Transparency lookup by domain or business name** (for advertisers without a website).
   - Real test: Royal Waste scored 43/100, with 6 unanswered negative reviews.
3. **Money insights**: ad-budget waste, work lost to competitors, gap to the top 3 (with Google categories); GA4
   detection; numbers in the email drafts.
4. **Pro landing page**:
   - a premium design built from the business's real data;
   - schema, map, sticky call bar;
   - a "What's improved?" panel for the owner.
5. **Citations / NAP** via 2 web searches.
   - Real test: Royal Waste's Yelp and Chamber listings still show its old address.
6. **Whole-site audit + content gap**:
   - Real test: Dumpster Champs' 15 town pages are noindex; Ant's is a JavaScript site.

   Also: rank history + weekly rank watch, agency detector, new-business radar, and a one-click **Full audit**.

Live test spend this round: SerpAPI 3 credits (2 reviews + 1 Transparency name test), Firecrawl ~60 credits.
The PageSpeed key works (real mobile score returned). 267 tests pass.

The free Transparency endpoint answers with a captcha from datacenter IPs. It is built for the owner's home
connection, and the parser is unit-tested.

### Round 3 — real-world testing with the owner's keys + Settings page + Firecrawl (2026-10-06)

Bugs found in live runs, all fixed with regression tests:
- **Google Maps ad links.** Sponsored Maps listings link to `google.com/aclk?…adurl=`.
  - The site was treated as google.com, so LoadUp showed "only a Facebook page" and scored Warm 85.
  - Fix: ad links are unwrapped to the real site (or the redirect is followed). The listing is recorded as a paid
    Maps ad, so ads become **Active** with evidence.
- **National chains / franchises** (LoadUp, 1-800-GOT-JUNK, …) were scored as leads.
  - Fix: they are skipped, using `leadengine/data/chains.txt` plus domains seen in 3 or more cities (`skip_chains`).
- **Search-ad attribution by headline name** gave false matches. Search ads now match by domain or phone only.
- **An empty Google Maps scan was cached for 14 days.** Empty results and empty grid cells are no longer cached.
  The run fails with a clear message.
- **Place pages in Google's "limited view"** (empty h1) hung each detail fetch. They now fail fast, and a circuit
  breaker stops after 2 failures.
- **Bot-blocked sites were reported as "broken".** A Cloudflare 403 said "website is down", which made a fake Hot lead.
  - Now flagged `blocks_bots` (neutral), or read through Firecrawl.
  - Real case: `actioncarting.com` went from "broken" to 79/100, WordPress 3.7.1, and 4 real emails.
- **Live table** showed "landing" on every row (Jinja Undefined). Fixed.

New features:
- **⚙ Settings page**:
  - every API key with a free Test call; proxies with a test;
  - brand, sender and options;
  - the scan form greys out sources without a key.
- **Live results** on scan and sweep job pages, as businesses and advertisers are found.
- **Ads check `auto` mode**: the free browser first, SerpAPI only on a captcha, capped at `paid_fallback_max` per run.
- **Firecrawl** (`leadengine/enrich/firecrawl.py`), with modes off / fallback / smart / full:
  - fallback reads for emails, Website Score, landing audit and SEO;
  - the full page list, giving real service / town / blog page counts;
  - a "pages vs competitors" table on the lead page and audit report;
  - AI site facts: services, areas, owner, founded year and offers;
  - a per-run credit cap; it disables itself on 401 / 402.
- **🎯 My targets** filter and dashboard card: running ads, plus no or weak website / landing / SEO, and not a chain.

Live test spend: SerpAPI 2 credits in this round, 233 left of 250 this month. Firecrawl 16 credits.

### Round 2 — owner feedback + 6 advancements (2026-10-06)
- Owner feedback fixed:
  - Prime Dumpster showed "–" for ads. The deep checks ran only for businesses *inside* the scanned ZIP. Manhattan ZIPs are ~1 km and Google returns the whole city, so most leads were never checked. Now every qualifying business found is deep-checked (`check_scope = "all"`, `max_checks`), with an "only inside my ZIPs" option.
  - Businesses without city/ZIP get them from their map position.
  - A failed Google check (captcha / offline) is stored as "Unknown / check failed", never "no ads".
  - The leads table says "not checked" (with the reason) instead of "–". Leads can be ticked → "Deep-check selected"; lead page has "Check this lead".
  - Hot now requires proof of ad spend (`require_ads_for_hot`). Reasons say "not checked yet" instead of "no email found" when nothing was checked.
  - Dashboard cards and pipeline tiles are clickable; CRM status filter; every job kind has a proper job page.
- Search suggestions:
  - keyword box: your history + niches + Google autocomplete;
  - place box: ZIP / city / neighbourhood via ZIP data + OpenStreetMap Photon;
  - "areas" around a ZIP: towns and neighbourhoods via ZIP data + OSM Overpass, cached; click to add ZIPs.
- Ads finder (ads-first discovery):
  - phrase variations x places, throttled and cached;
  - collects search ads, LSA and sponsored map-pack listings (new SERP parsing, landing URLs);
  - merges advertisers across searches; matches or adds businesses; "new since last sweep";
  - optional free Ads Transparency Center read (experimental).
- Ad landing-page audit: homepage vs landing page, ad-to-headline message match, tap-to-call, form, CTA, mobile, PageSpeed, HTTPS, trust → `landing_score` (feeds Opportunity Score and email drafts).
- Rank map: N×N Google Maps grid from every point, share of local voice, average position, SVG heatmap with OSM background, leaderboard; lead panel.
- Local SEO score: on-page + Google profile + optional Open PageRank (`OPENPAGERANK_API_KEY`) → `seo_score` (new Opportunity weight `seo`).
- Audit report: branded printable page per lead (scores, top problems, heatmap, ads + landing, website, SEO, competitors, concept). Optional publish. Drafts add the measured map visibility + audit link.
- Weekly watch & alerts:
  - Watch/Alert tables; `monitor` job;
  - runs by itself while the dashboard is open; `schedule.bat` / `monitor.bat` for Windows Task Scheduler;
  - `ALERT_WEBHOOK_URL` webhook; Alerts page with badge; CLI `watch`, `monitor`, `alerts`.
- Windows: `setup.bat` (verified on a clean Windows runner in CI), `start.bat`, `backup.bat`, `schedule.bat`.
- Test result: 224 tests pass locally. New: scope / location / unknown-ads fixes, suggestions (mocked Google/Photon/Overpass), sweep end-to-end in real Chromium vs fake Google, landing scoring, transparency parsing, rank grid end-to-end, SEO checks, report content, watches/alerts, all new pages. All pages smoke-tested and screenshotted in Chromium.
- Known limits:
  - Google's real pages (ads layout, map-pack "Sponsored" markup, Transparency Center) can't be reached from the build machine. The parsers follow today's structure, and fake pages guard them. Please run a real Ads finder sweep and send me anything that looks wrong.
  - Google suggestions and neighbourhoods need internet on your PC.
  - Map tiles come from OpenStreetMap (attribution shown).

### Phase 10 — Hardening & polish (2026-10-05)
- What was done:
  - Big runs: `scan` runs many ZIPs (`--zip`, `--zips-file`, `--city "Dallas, TX"`, `--near ZIP --radius km`) as one queued job with a live log; Ctrl+C / crash / captcha stop is safe and `scan --resume <id>` continues; `jobs` lists them. New **grid-cell checkpoints** (`grid_cell_cache`): inside a ZIP, finished cells are reused on resume (0 extra requests); `--refresh` ignores them.
  - Performance (measured with 5,000 leads): bulk enrichment/status lookups instead of one query per lead — re-score 4.4 s → 0.7 s, CSV export 2.6 s → 0.4 s; Excel export rewritten in write-only mode 34 s → 3.1 s; leads page ~0.03 s.
  - Bug fixed: dashboard search only looked inside the first 200 leads — now searched in the database (name, email, website, phone digits, city).
  - `doctor` (Python, Chromium, DB, ZIP data, keys, brand/address, sending state, proxies, disk; `--network` tests Google/SerpAPI/Anthropic/PyPI), `backup` (SQLite online backup, keeps last 10), `prune` (drops superseded cache versions + expired checkpoints, VACUUM).
  - CLI polish: rich markup no longer swallows `[llm]` / `[outreach.sending]` in help and errors; preview template now included in package data.
  - GitHub Actions: tests on Ubuntu + Windows, Python 3.11 + 3.12, with Chromium. The first Windows run caught a real Windows bug: CSV exports were written with doubled line endings (blank rows in Excel) — fixed (`newline=""`), preview files now always use `\n`, tests read files as UTF-8.
  - Docs: `USER_GUIDE.md` (step by step, simple English + Roman Urdu), README overview + maintenance section.
- Test result: Claude self-test — new tests for grid checkpoint resume, CLI help for every command, basic commands on an empty DB, `scan` interrupted then resumed (only unfinished ZIPs re-run), city/radius ZIP expansion, SQL search. End-to-end `scan` over 2 ZIPs with real headless Chromium against the local fake Maps server. 194 tests pass locally.
- Known issues: live Google Maps behaviour (layout changes, captchas, proxy quality) can only be confirmed on your network; the fake-Maps tests guard the parser but Google can change its page at any time — if `discover` suddenly finds 0 results, run `doctor --network` and report it.

### Phase 9 — AI outreach drafts (2026-10-05)
- What was done:
  - `leadengine/outreach/facts.py`: per-lead facts from real findings only — owner first name, Website Score reasons rewritten in plain English (mobile, PageSpeed, HTTPS, years without updates, missing click-to-call/form), Facebook-only = "no website", ads status + evidence, strongest competitor from the same Maps searches (better website / Google Ads / LSA; anonymous unless `name_competitors = true`), preview link or preview screenshot.
  - `compose.py`: 3 angles (short / detailed / competitor; "reviews vs website" when there is no competitor) + follow-ups (bump, a genuinely useful free tip matched to their main problem, polite last note) on `followup_days`. AI drafts via `[llm]` with a strict facts-only prompt (recipient address never sent to the model); post-filter removes invented numbers/percentages/guarantees/rankings, foreign links, model sign-offs and fake "Re:"; per-variant template fallback. Signature + CAN-SPAM footer (postal address + unsubscribe line) added by code; placeholder shown until `physical_address` is set.
  - Export / push without sending: mail-merge CSV (Instantly / Smartlead / lemlist / GMass, follow-up columns), `.eml` drafts (X-Unsent, screenshot attached when the text says so), IMAP "save to Drafts" folder, webhook JSON (n8n / Make / Zapier). Contacted and do-not-contact leads are skipped.
  - Opt-in sending (`mail.py`): disabled by default; needs `[outreach.sending] enabled`, sender on an allowed outreach domain, postal address, unsubscribe line, SMTP host + `.env` login, and **your approval per email** (`outreach approve` / "Approve this one"). Sender re-checks every email (do-not-contact, invalid email, never-contact-twice, follow-ups only while still "Emailed"), daily cap + delay with jitter, List-Unsubscribe header, follow-ups threaded (In-Reply-To). First send moves CRM to Emailed and schedules follow-ups. `outreach replies` (IMAP): reply -> Replied, "unsubscribe" -> do-not-contact + Lost, bounce -> invalid + do-not-contact; pending follow-ups cancelled.
  - DB: `outbound_emails`, `suppressions`. Dashboard: drafts on the lead page with approve buttons, new Outbox page (due/sent today, readiness checklist, send with confirmation, cancel, do-not-contact list, drafts CSV). Jobs `outreach` and `send`. AI draft calls recorded in Credits as `llm:<provider>`.
- Self-test found and fixed: my own template said "Google Guaranteed" / "top of Google" (caught by the claim filter — reworded); Facebook-only businesses were addressed as having a website; awkward competitor sentence; "jpe" attachment name; rich markup ate `[outreach.sending]` in CLI messages; outbox tables overflowed on phones.
- How to test: fill `[outreach]` (sender_name, agency, physical_address, offer); `python -m leadengine draft --label hot --show` (add `--no-ai` without an AI key); `python -m leadengine outreach export drafts.csv`; open the lead page -> Outreach drafts. Sending only after you enable it and approve emails.
- Test result: Claude self-test — 13 new tests (facts, plain-English issues, competitor, template safety, AI filtering + fallback, footer, service skip/credits, approval guards, opt-in refusal, throttled send + threaded follow-up + stop on reply, daily cap + SMTP failure, IMAP replies/unsubscribe/bounce, CSV/eml/IMAP/webhook exports, dashboard flow). Drafts reviewed by reading real output on demo leads; pages checked in Chromium (desktop + phone). 190 tests pass.
- Known issues: real AI drafts, IMAP and SMTP not exercised from the build machine (no keys, port 25/587 blocked); deliverability depends on your outreach domain setup (SPF, DKIM, DMARC, warm-up) — outside this tool.

### Phase 8 — Preview landing page generator (2026-10-05)
- What was done:
  - `leadengine/preview/`: `content.py` (facts from DB + review quotes + hours + service area; AI copy with strict no-invention prompt and a claim filter; template copy fallback), `templates/page.html` (one self-contained, mobile-first page, 3 styles: clean / bold / warm, sticky "Call" button on phones), `builder.py` (writes `data/previews/<slug>/site/` + screenshots, picks/rotates styles), `deploy.py` (Netlify API zip deploy with optional custom subdomain; Cloudflare Pages via wrangler, creating the project on first use).
  - Safeguards: preview banner naming the business and your brand, footer disclaimer ("not affiliated / not the official website"), `noindex, nofollow, noarchive` meta + `X-Robots-Tag` via `_headers` + `robots.txt Disallow: /`, demo-only form (no action, shows "Demo only — this preview form does not send or store anything"), no external assets or Google Maps photos, HTML-escaped business data.
  - Review quotes: Phase 2 place-page scraping now also captures review text, stars and author; `top_reviews` keeps 4–5★ reviews with real text and shortens names to "First L.".
  - LLM layer tests: Claude request shape (official SDK, image block, effort, `fallbacks: "default"` beta, refusal -> error), Gemini, Ollama, config selection.
  - Storage + CRM: enrichment `preview` (path, url, style, screenshots, copy source); status auto-moves New -> Preview Built. CLI `preview`; dashboard "Build preview" (style + publish) runs as a background job; lead page shows the preview screenshot/link.
- Self-test found and fixed: "#1 rated" claims slipped through the filter (regex word boundary before '#'); template had an invented "same-week scheduling" claim (removed); awkward category/headline wording; phone number wrapping in the mobile header.
- How to test: set `brand_name` etc. in `[preview]`; `python -m leadengine preview <id> --no-ai` (template copy) or with an AI key; open `data/previews/<slug>/site/index.html`; for hosting add `NETLIFY_TOKEN`, `deploy = "netlify"`, optional `base_domain`, then `--deploy`.
- Test result: Claude self-test — 11 new tests (facts/hours/service area, review picking, claim filter, AI copy filtering + fallback, page safeguards incl. XSS escaping and no external assets, builder + CRM status, Netlify deploy flow with zip contents, Cloudflare create-then-deploy, LLM providers). Rendered all three styles in Chromium (desktop + phone) and checked them visually. 177 tests pass.
- Known issues: real AI copy and real deploys not exercised from the build machine (no keys); Cloudflare needs Node.js + wrangler installed; custom subdomains need a wildcard DNS record pointing at the host.

### Phase 7 — Dashboard & mini CRM (2026-10-05)
- Decision: **FastAPI + Jinja2 + htmx** (htmx 2.0.11 vendored, 0BSD) instead of Streamlit — long Playwright jobs run as real background tasks with a live, polling log; pages are plain HTML (fast, testable), no build step. Local only by default (127.0.0.1).
- What was done:
  - `leadengine/ui/` app: Dashboard (counts, Hot leads, pipeline, recent jobs, credits), New scan form (keyword + many ZIPs + options), Jobs list + live job page (progress bar, per-ZIP results, cancel), Leads table (filters: search, label, ads, max site score, min rating/reviews, email, ZIP, keyword; re-score; CSV/Excel export of the current filter), Lead page (business facts, ads evidence, CRM status + notes + timeline, website score with signals, tech and desktop/phone screenshots, emails with confidence/source/guess flag, preview/draft placeholders for Phases 8–9), Credits page. Screenshots served via `/media/` confined to the data folder.
  - `leadengine/crm.py`: statuses New → Preview Built → Emailed → Replied → Won / Lost, notes + `lead_events` timeline; **never contact twice**: refuses Emailed when the lead or another record with the same domain / email / phone was already contacted (override with force). Contacted leads become Skip.
  - `leadengine/jobs.py` + `workers.py`: DB job queue (`jobs` table) — one job at a time, heartbeat, retries (bad input not retried), cancel, **resume**: stale running jobs are requeued on start and finished ZIPs are skipped (and every step is cached).
  - `leadengine/exporting.py`: one column set for CSV (Excel-friendly BOM), styled Excel (label colours, frozen header, filters) and Google Sheets (service account, optional gspread).
  - CLI: `ui`, `worker [--once]`, `status <id> <status>`, `export leads.xlsx|csv --label hot`.
- Test result: Claude self-test — 8 new tests (CRM flow + duplicate guard + override, job retries/resume/cancel/stale recovery, dashboard pages, filters, CSV/XLSX contents, status change + guard via the UI, scan form -> job, media path traversal blocked, discover job skipping finished ZIPs). Rendered all pages in Chromium with demo data and checked them visually (docs/img). 166 tests pass.
- Known issues: single-user local app (no login) — keep it on 127.0.0.1; Google Sheets export needs a service account set up once.

### Phase 6 — Opportunity Score & filtering (2026-10-05)
- What was done:
  - `leadengine/scoring/opportunity.py`: score 0–100 from reputation 25 (rating + log-scaled reviews), activity 15 (last review recency, reviews in 90 days, owner reply rate), ads 25 (Active/LSA 1.0, Likely 0.7, Past 0.4), website 25 (100 − website score; no site / Facebook-only / broken / parked = full points), reachability 10 (verified email, email confidence, phone). Unknown signals are left out and re-normalised; unknown ads status caps the score at 85.
  - Labels: Hot >= 70, Warm >= 50, else Cold; **Skip** when closed, already contacted (Emailed/Replied/Won/Lost), rating < 3.5, website score >= 80, or no phone and no email. All thresholds + weights in `[opportunity]`.
  - One-line reason, e.g. "4.8★, 210 reviews, 5 reviews in 90 days, running Google Ads, website score 22 — copyright 2014, not mobile friendly".
  - Columns opportunity_score / lead_label / lead_reason / scored_at; `discover` rescores everything it found; CLI `score`; `leads` filters `--label --ads --max-site-score --email verified|any --min-opp --sort opportunity`.
  - ZIP prioritisation (`leadengine/scoring/zips.py`, CLI `zips --state TX` or `--near 75201 --radius-km 30 -k keyword`): log population (+ income where known), distance penalty, already-scanned ZIPs pushed down.
- Test result: Claude self-test — 6 new tests (ideal Hot lead + exact reason text, label ladder, every Skip rule, unknown ads cap, configurable weights, rescore + filters through the DB, ZIP ranking). 158 tests pass.
- Known issues: weights are a sensible starting point; tune after the first real campaigns (which Hot leads actually replied).

### Phase 5 — Google Ads detection (2026-10-05)
- What was done:
  - `leadengine/enrich/ads/`: `site_tags.py` (ad tech in the site's code + Google Tag Manager container), `serp.py` (live Google results: browser or SerpAPI, uule localisation, ad parsing, matching), `status.py` (verdict + Ads Transparency parsing).
  - Verdict rules: live search ad or LSA, Sponsored on Maps, or Transparency ad shown in the last 30 days -> **Active**; Google Ads tag/remarketing on site (incl. inside GTM) -> **Likely** (70); call tracking + gclid -> Likely (55); call tracking only -> Likely (40); Transparency ads older than 30 days -> **Past**; else **None**. `lsa` = matched Local Services Ad. Meta Pixel -> `meta_ads` flag. Every verdict carries plain-English evidence ("Google search ad live now (position 1: ...)", "Google Ads tag on website: AW-111222333 (inside Google Tag Manager)").
  - Matching: ad landing/display domain = business domain, or same phone, or strong name match (>= 2 meaningful words); single generic words never match.
  - Caching: one SERP snapshot per keyword + city (new `serp_snapshots` table, 7 days) shared by all businesses there; site tags and Transparency cached per business. Columns ads_status / lsa / ads_confidence / meta_ads; CLI `ads`; `discover --ads` (on by default for the shortlist); discover table shows "Active +LSA"; export includes ads columns.
- Self-test found and fixed: LSA parser treated the whole results block as one card (missed every LSA) — rewritten to find each card by its badge.
- How to test: after a discover, `python -m leadengine ads --zip 75201 -k "dumpster rental"`; compare with what you see searching Google in that city. `serp_provider = "serpapi"` in config for the paid, captcha-free source.
- Test result: Claude self-test — 10 new tests: tag scanning, GTM container with hidden AW- tag, uule, ad URL unwrapping, SerpAPI ads/local_ads parsing, matching, all verdict levels, Transparency dates, real Chromium against a local fake Google results page (2 search ads + 2 LSAs parsed, uule sent), full service run (Active / Active+LSA / Likely via GTM / None, one SERP fetch then cache). 152 tests pass.
- Known issues / limitations: Google's results DOM changes often; the parser uses `data-text-ad`, `data-dtld` and the badge text — validate on the first live run. Google may show a captcha to the headless browser at volume (use proxies or SerpAPI). Transparency Center parsing follows SerpAPI's documented fields defensively.

### Phase 4 — Website Score (2026-10-05)
- What was done:
  - `leadengine/enrich/website/`: `signals.py` (HTML signals), `tech.py` (Wappalyzer-format engine + built-in rules), `remote.py` (TLS certificate, PageSpeed Insights, Wayback CDX, sitemap lastmod), `render.py` (Playwright desktop full-page + phone screenshots, real mobile layout test, JS-reported versions), `score.py` (0–100 with per-signal points and reasons), `analyzer.py` (pipeline).
  - Score weights: security 10, mobile 15, freshness 15, tech 15, speed 15, conversion 15, SEO basics 5, AI design 10. Signals that could not be measured are left out and the score is re-normalised (no fake zeros).
  - Reasons are written for pitches, worst first, e.g. "not mobile friendly (no mobile viewport tag, phones show a shrunken desktop page)", "copyright 2009 (~17 years without updates)", "slow on mobile (PageSpeed 22/100, loads in 9.4s)", "jQuery 1.7.2", "uses Flash", "no click-to-call button, no quote/booking form ...".
  - Flags: no_website, facebook_only / social_or_directory_only, broken, parked, server_default_page, ssl_invalid, builder_subdomain, redirects_elsewhere. Parked/default pages are capped at 10.
  - Tech detection: our own rules (CMS/builders + versions, old JS libs, Flash/Silverlight/FrontPage/iWeb, booking/review/chat widgets, GA/GTM/Google Ads/remarketing/Meta Pixel/Bing, CallRail/CTM/WhatConverts/Invoca, parking). `update-fingerprints` downloads the full webappanalyzer set (GPL-3.0 -> kept local, not shipped) and merges it.
  - Optional AI design review (`--vision`): screenshot -> LLM -> outdated 1–10 + era + why + top fixes. New `leadengine/llm.py`: pluggable providers — Claude via the official Anthropic SDK (default `claude-opus-5-5`, effort configurable, server-side refusal fallback `fallbacks: "default"`), Gemini, Groq (text only), Ollama (local).
  - Storage: enrichment `website` (30 days; broken sites retried after 1 day), business columns website_score / website_grade / website_flags / screenshot_path. CLI `website`, `update-fingerprints`; `discover --website` (on by default for the shortlist); discover table shows site score; export includes it.
- How it was done / decisions:
  - Certificate is read even when invalid (second handshake with verification off) so we can say "expired 10 days ago" instead of just "error".
  - Mobile check uses real phone emulation: pages without a viewport tag render as a shrunken ~980px desktop layout — that is the signal, not horizontal overflow.
  - Fixed while testing: http-only sites were wrongly flagged `ssl_invalid` (flag now only set when the page loads with verification off); secrets-guard test refined.
- How to test: `python -m leadengine website --zip 75201` (after discover) or `--all`; add `PAGESPEED_API_KEY` for speed scores; `--vision` with an AI key. Screenshots in `data/screenshots/`.
- Test result: Claude self-test — 14 new tests (signals, tech incl. Wappalyzer syntax/implies/js, scoring, PageSpeed/Wayback/sitemap parsing, expired self-signed certificate on a local TLS server, real Chromium analysis of local old/modern/parked/broken sites incl. screenshots and AI review with a stub model). Old 2009 FrontPage/Flash site scores 1/100 "Outdated"; modern site 85 "Modern" (only missing HTTPS on the local test server). 142 tests pass.
- Known issues / limitations: not run on real sites from the build machine; PageSpeed without a key is heavily rate-limited (429 -> shown as "add PAGESPEED_API_KEY"); Wayback is slow at times (30 s timeout, optional); AI review costs API credits and is off by default.

### Phase 3 — Email extraction v2 (2026-10-05)
- What was done:
  - `leadengine/enrich/emails/`: `crawl.py` (site crawler), `extract.py` (candidates), `filters.py` (junk rejection, role/free-mail/own-domain), `people.py` (owner/manager names), `guess.py` (pattern guesses), `verify.py` (MX/SMTP/Reacher), `finder.py` (pipeline + confidence).
  - Crawl order fixed vs v3: homepage -> linked contact/about/team/privacy pages (scored by URL + link text incl. "Get in Touch", footer bonus) -> standard paths only for page types not linked -> Facebook page if linked. www/http fallbacks, redirects followed (new domain counts as own domain), broken SSL retried without verification and flagged (`ssl_error`, useful for Phase 4), 1.5 MB page cap, max pages configurable.
  - Extraction: mailto (URL-encoded too), visible text, Cloudflare cfemail (href + data attr), JSON-LD, data-* attributes, JS string concatenation, comments, HTML entities, obfuscations ([at]/(at)/{at}/_at_/＠ and "x at y dot com"; plain "at" only with a word "dot", so "find us at facebook.com" is not an email).
  - Filters (v3 bugs fixed): junk domains matched with subdomains (Sentry ingest, wixpress), asset names (logo@2x.png), placeholders (you@, yourname@), no-reply/system, hash/token locals.
  - Owner/manager names from schema.org (Person, founder, employee) and text ("John Smith, Owner", "Owner: ...", "founded by ...", "Meet ...", "My name is ...").
  - Guesses: first@, first.last@, flast@ for the top 2 people (or the learned pattern if a real address like mary.jones@ was found) + info@/contact@/office@ when nothing on the own domain was found. Always `is_guess`, capped at 35 unless verified valid.
  - Verification: syntax/placeholder -> disposable -> MX (null-MX aware, cached per domain in new `domain_checks` table) -> optional SMTP RCPT probe with random-address catch-all detection (one connection) or self-hosted Reacher. Port-25-blocked = "unknown" with a clear reason.
  - Confidence 0–100: method + page type + own-domain/free-mail/foreign-domain + seen on several pages + matches owner name, then adjusted by verification (valid up, invalid -> ~0, catch-all capped 75). Each email stores a human-readable source ("mailto on contact page (/contact-us)").
  - Storage: `emails` table (method, source URL, guess, role, verification, confidence), business `best_email` / `email_confidence` / `email_status` / `owner_name`, enrichment `emails` (30-day cache, 1 day when the site was unreachable) and `site_fetch` (reachable, ssl_error, redirect, pages, Facebook) for Phase 4.
  - CLI: `emails` (saved leads, shortlist filters by default), `find-email` (any domains / file, CSV out — replaces v3 Bulk Email Finder), `discover --emails` (on by default for shortlisted leads); `discover` table + `export` now show email + confidence.
  - Benchmark script `scripts/benchmark_emails.py` loads the v3 extractor straight from the untouched legacy file and runs both on the same sites; `--live sites.txt` for real websites.
- How it was done (key decisions):
  - Facebook: logged-out pages sometimes include the email in page JSON (`\u0040`); best effort, low confidence (52) because it may be stale.
  - Self-test found and fixed: link text "Get in Touch" (spaces) not matched; "find us at facebook.com" read as an email; names regex too permissive; retries on certificate errors; unreachable sites cached 30 days.
- How to test: see "How to test Phase 3" below.
- Test result (filled after I test): Claude self-test — benchmark on 20 built-in sites: **v3 6/20 correct (1 picked the web designer's email), v2 20/20 correct, 0 junk picks** (`benchmarks/email_benchmark.md`). Note: these sites were written to mirror common real-site patterns but by the same author as the code, so the live benchmark on real sites is the real judge. Live MX lookups checked (gmail.com, homedepot.com, null-MX example.com, NXDOMAIN). SMTP probe tested against a local SMTP server (valid / rejected / catch-all); from the build machine port 25 is blocked, which correctly yields "unknown". 128 tests pass.
- Known issues / limitations:
  - Not yet run on real websites (blocked from the build machine) — run the live benchmark.
  - SMTP verification needs port 25 (VPS) or Reacher; default level is MX, which proves the domain takes mail but not the mailbox.
  - Facebook often shows a login wall to logged-out visitors; expect few hits there.
  - JavaScript-only sites (email rendered by JS frameworks) are read from the raw HTML; a browser-rendered fallback can be added in Phase 4 (Playwright is already in the project).

#### How to test Phase 3 (on your PC)
1. `pip install -e ".[dev]"` (adds beautifulsoup4, dnspython).
2. `pytest` -> `128 passed`.
3. `python scripts/benchmark_emails.py` -> the v3 vs v2 table on built-in sites.
4. Make `sites.txt` with 20 real business websites (one per line, e.g. from your old v3 results) and run
   `python scripts/benchmark_emails.py --live sites.txt` -> side-by-side v3 vs v2 with confidence; check which is right.
5. `python -m leadengine find-email somebusiness.com anotherone.com -o found.csv`
6. After a `discover`: `python -m leadengine emails --zip 75201` -> best email, confidence, verified status, source, owner.
7. Optional SMTP: on a VPS set `verify = "smtp"`, `smtp_helo`, `smtp_from` in config.toml (or run Reacher and set `reacher_url` + `REACHER_SECRET`).

### Phase 2 — Scraping engine v2 (2026-10-05)
- What was done:
  - **Playwright provider** (`providers/playwright_maps.py`, name `playwright`, free): async headless Chromium; images/fonts/media + trackers blocked; N parallel browser contexts; real-Chrome user agent; consent cookies; per-context proxy.
  - **Network-JSON first, DOM fallback**: captures `/search?tbm=map` XHR payloads and the XSSI JSON inside `APP_INITIALIZATION_STATE`; a type-checked parser (`providers/maps_parser.py`) finds business arrays anywhere in the payload; DOM cards give ranking, the "Sponsored" label and fallback fields; merged by Google feature id.
  - **Extra fields**: data_id (Google feature id), phone, full address, categories, hours, rating, review count, lat/lng, Maps URL, **Sponsored seen** (stored as `maps_sponsored` enrichment = early ads signal), and from the place page: **newest review dates (sorted "Newest"), owner-reply rate, claimed status, photo count**.
  - **ZIP data bundled** (`leadengine/data/us_zips.csv.gz`, 805 KB, 33,100 ZIPs): centroid, land area (Census Gazetteer), city/county, population (ACS 2022). Offline; Nominatim is now only a fallback for unknown ZIPs. `python -m leadengine zip <ZIP>`.
  - **Adaptive grid** (`geo/grid.py`, `discovery.py`): ZIP area -> square cells at a matching map zoom; a cell that is still saturated (Google's ~120 cap) is split into 4 and searched again up to `max_depth`; `max_cells` budget; cells run in parallel; one failed cell never stops the run.
  - **Towns option** (`--towns`): also searches "keyword in <town>" for towns whose ZIP centres fall inside the ZIP (ads are city-targeted).
  - **Proxies** (`proxy.py`): `PROXIES` / `PROXY_FILE` in .env; round-robin per context; failures bench a proxy for 10 min; captcha = instant ban; `proxies --check` health check; works with no proxies (direct).
  - **Hybrid pipeline** (`service.discover`, CLI `discover`): free grid scan -> merge/dedupe -> shortlist (min reviews + rating, in/near ZIP) -> free activity check of shortlisted place pages (cached 14 days) -> paid SerpAPI place lookup **only** for shortlisted leads still missing phone/website (capped by `max_fill`, cached 30 days, fills blanks only — never overwrites).
  - Grid-aware paid providers: SerpAPI uses the cell's zoom; Places (New) uses a `locationRestriction` rectangle per cell. Paid discovery asks for confirmation with a worst-case credit estimate (`--yes` to skip).
  - DB: new columns (data_id, recent_review_dates, owner_response_rate, searches.mode/cells) + automatic "add missing column" upgrade so an existing Phase 1 database keeps working.
  - CLI: `discover`, `zip`, `proxies`; `leads`/`export` now include last review, owner replies, claimed, photos, Maps-ad-seen.
- How it was done (key files, libraries, design decisions & why):
  - Playwright 1.56 (async). Google's positional JSON is parsed defensively: every field is type/range checked, so a Google layout change shows up as missing fields (DOM fallback fills them) rather than wrong data.
  - Grid rows use their own latitude for longitude scale so cells share edges exactly (a test caught gaps in the first version).
  - Found and fixed while self-testing: SQLite "database is locked" when the credits tracker wrote during an open transaction (now: commit before every network call, credits logging is best-effort); paid gap-fill overwrote good scraped data (now `fill_only`).
  - ZIP data source: Ready APIs curated-us-zips (CC BY 4.0, attribution in `leadengine/data/README.md`) + Census Gazetteer land area; rebuild script `scripts/build_zip_data.py`.
- How to test: see "How to test Phase 2" below.
- Test result (filled after I test): Claude self-test — 91 automated tests pass, including real headless Chromium against a local fake Google Maps (`tests/fake_maps.py`): scrolling/XHR capture, JSON+DOM merge, Sponsored flag, captcha detection, saturated vs. finished lists, place page reviews/claim/photos, full `discover` with grid split (4 saturated cells -> 16 sub-cells), activity cache and capped paid fill. Live Google run: pending (owner).
- Known issues / limitations:
  - **Not yet run against real Google Maps** (blocked from the build machine). CSS selectors and JSON positions follow current public scrapers; if Google differs, fields come back empty rather than wrong — the first live run will tell, and fixes are quick.
  - Scraping Google Maps is against Google's Terms of Service; the practical risk is captchas/IP blocks. Keep runs moderate, use residential proxies for large runs. SerpAPI/Places are the ToS-safe alternatives.
  - ZIP income / home value are only present for ~200 ZIPs in the bundled data (population covers 99.6%). Phase 6 can use the free Census ACS API for full coverage.
  - Towns option only finds towns whose ZIP centre is inside the ZIP, so city ZIPs usually return just the main city.
  - Per-cell place-page visits (`details = "missing"`) make dense runs slower; set `details = "none"` in config.toml for speed.

#### How to test Phase 2 (on your PC)
1. `pip install -e ".[dev]"` then `python -m playwright install chromium`
2. `pytest` -> expect `91 passed`.
3. `python -m leadengine zip 75201` -> Dallas, population, planned grid.
4. `python -m leadengine discover "dumpster rental" --zip 75201` -> table of businesses with rating, reviews, last review date, owner reply %, claimed; summary line with cells scanned, Sponsored count, shortlist.
5. Same command again -> `From CACHE - discovery reused, 0 searches.`
6. Bigger area: `python -m leadengine discover "lawn care" --zip 78245 --max-cells 12` -> watch cells split when dense.
7. `python -m leadengine export leads.csv` -> open in Excel; check columns last_review_at, owner_response_rate, claimed, maps_ad_seen.
8. If Google shows a captcha: wait, lower `contexts` in config.toml, or add proxies (`PROXIES=` in .env, then `python -m leadengine proxies --check`).
9. Tell me: how many results vs. what you see in Google Maps, and any empty columns.

### Phase 1 — Foundation: storage, cache, config (2026-10-05)
- What was done:
  - `legacy/LeadHunterPro_v3.py` — original tool copied byte-for-byte (untouched, still runs on its own).
  - New package `leadengine/` with a CLI (`python -m leadengine ...`): `init`, `providers`, `search`, `leads`, `credits [--live]`, `stats`, `export`.
  - SQLite database (`data/leadengine.db`) via SQLAlchemy 2 — generic types, so Postgres = change `DATABASE_URL` only.
  - Master `businesses` table keyed by Google `place_id`; fallback dedupe on normalised phone + own domain (Facebook/Yelp etc. are ignored as "domains"). Two different place_ids are never merged.
  - Search cache: same provider + keyword (case/space-insensitive) + ZIP within 14 days → served from DB, **0 API calls**. `--refresh` forces a paid re-fetch. Bigger `--max` than cached → re-fetch.
  - Enrichment cache (`leadengine/cache.py::cached_enrichment`) with per-kind TTL, timestamped history in `enrichments` — ready for Phases 3–5.
  - Credits tracker: every external call logged in `api_usage` (success/failed, list-price estimate, free calls left this month). `credits --live` asks SerpAPI for real remaining searches (free endpoint).
  - Shared async HTTP client: timeouts, retries with exponential backoff on 429/5xx/network errors (honours Retry-After), concurrency limit, optional delay — all from `config.toml`. Error messages never contain API keys; httpx URL logging is silenced.
  - Providers behind one interface (`leadengine/providers/base.py`): `serpapi` (Google Maps engine, pagination to ~120), `google_places` (Places API **New**, up to 60), `osm` (Overpass, free), `selenium` (v3 scraper ported: dedupe by place id, captures place_id/lat/lng, no webdriver-manager).
  - ZIP → lat/lng via Nominatim, cached 365 days (temporary; Phase 2 uses bundled Census ZCTA data).
  - Structured logging: readable console + JSON lines in `logs/leadengine.jsonl`.
- How it was done (key files, libraries, design decisions & why):
  - `config.py` (config.toml + .env, real env vars win), `db/models.py`, `db/repo.py` (all storage rules), `service.py` (cache → geocode → provider → merge → record), `http.py`, `credits.py`, `providers/*`, `cli.py` (typer + rich).
  - Sync SQLAlchemy inside async code: fine for SQLite; each record is stored inside a SAVEPOINT so one bad record cannot break a run.
  - Raw HTTP provider from v3 dropped (it did not work). Places switched to the New API because the legacy API cannot be enabled on new Google Cloud projects.
- How to test: see "How to test Phase 1" below.
- Test result (filled after I test): owner asked Claude to self-test — 48/48 tests passed, full CLI run end-to-end (fake SerpAPI): live search -> cache hit with 0 calls, credits, leads filter, CSV export all correct. Live SerpAPI key test still to be done by owner.
- Known issues / limitations:
  - Not tested against live SerpAPI / Google / OSM from the build machine (its network blocks them); all providers tested with recorded-format mock responses, and the whole CLI was run end-to-end against a fake SerpAPI.
  - Selenium provider not run here (no Chrome in the build container); only its URL parsing is unit-tested.
  - OSM coverage for US service businesses is low; it is a free fallback, not a main source.
  - Cost figures are list-price estimates from `config.toml`; SerpAPI's own count (`credits --live`) is the source of truth.
  - No DB migrations tool yet (tables are created automatically); Alembic can be added when the schema starts changing.

#### How to test Phase 1
1. Python 3.11+ installed. In the project folder:
   `python -m venv .venv` → activate (`.venv\Scripts\activate` on Windows) → `pip install -e ".[dev]"`
2. `copy .env.example .env`, open `.env`, paste `SERPAPI_API_KEY=...` (free key from serpapi.com).
3. `pytest` → expect `48 passed`.
4. `python -m leadengine providers` → serpapi shows **ready**.
5. `python -m leadengine search "dumpster rental" --zip 75201 --max 20` → table of ~20 businesses, last line `LIVE - 1 API call(s)`.
6. Run the exact same command again → same table, last line `From CACHE - 0 API calls`.
7. `python -m leadengine credits --live` → serpapi 1 call this month; SerpAPI's own "searches left" number.
8. `python -m leadengine leads --min-reviews 50` and `python -m leadengine export leads.csv` → open leads.csv in Excel.
9. Optional: `python -m leadengine search "lawn care" --zip 75201 -p osm` (free source).
10. Old tool still works: `python legacy/LeadHunterPro_v3.py`.

### Phase 0 — Audit & plan (2026-10-05)
- What was done: read the whole existing tool (`LeadHunterPro_v3.py`) and the master prompt; produced the audit below.
- How it was done: manual line-by-line review; two findings verified by running small Python snippets (email page-queue order, `Pillow` auto-install check).
- How to test: nothing to run yet — read the audit and approve / correct it.
- Test result: approved by owner — go with Path B, keep the good parts, start fresh.
- Known issues / limitations: the existing tool's source is NOT in this repo yet (repo was empty). It was reviewed from an uploaded copy.

#### Audit summary
**Stack:** Python, CustomTkinter desktop GUI, Selenium + webdriver-manager, requests + BeautifulSoup, dnspython, pandas, openpyxl, folium. Everything in one 3.8k-line file. No database, no tests, no logging framework.

**Actual scraping sources in code:** Selenium (Google Maps DOM), "Raw HTTP" (regex over Maps HTML), Google Places API (legacy Nearby + Details), SerpAPI (google_maps engine). OpenStreetMap is only used for city lookup / geocoding / heatmap tiles — there is no OSM business-discovery provider.

**Good parts (keep / port):**
- Email extractor ideas: Cloudflare `cfemail` decode, 8 obfuscation patterns, mailto, entity decode, JSON/comments scan, hash/token filter, junk-domain + junk-prefix blacklists, quality ranking.
- Selenium consent-dismiss + stealth flags; SerpAPI pagination; RDAP domain-age chain; folium rank heatmap; CSV/Excel/Mailwizz export.

**Critical bugs:**
1. Email crawler never visits `/contact` or `/about`. Guessed paths are inserted at index 0 one by one, so the queue is reversed; with the 10-page cap it visits `/who-we-are, /company, /en/about, /en/contact, /pages/about, /pages/contact, /hello, /help, /people, /staff` and never reaches `/contact`, `/about` or real links found on the homepage. (Verified.)
2. Lead scoring is the opposite of the business goal: it rewards no website, few reviews, low rating and low rank. Target is strong reviews + running ads + weak website.
3. Results table: double-click / right-click map the tree row index to `self._results`, so with any filter or search active they show/copy the WRONG business's data.
4. Places API path has no try/except; a network error kills the worker thread, `_on_done` never runs, UI stays stuck in "running".
5. Results live only in memory — closing the app loses them; no dedupe across runs, so paid SerpAPI/Places calls are repeated.
6. No `place_id` captured by any provider; Selenium dedupes by lowercase name (drops different branches with the same name).

**Other bugs / weaknesses:**
- `REQUIRED["Pillow"]` → `__import__("Pillow")` always fails (module is `PIL`), so pip runs on every launch. Auto-pip-install at import is also a supply-chain / reliability risk.
- Email enrichment is sequential, up to ~11 pages × (https + http retry) × 8–10 s timeout per site; `bulk_find_email` then repeats the www variant the crawler already tried.
- Only ONE email kept per business; no preference for emails on the business's own domain (old sites often show the web designer's email in the footer).
- `verify_email`: "MX exists" is reported as valid/90; unknown DNS errors are reported as valid/50; no catch-all / SMTP; syntax regex caps TLD at 7 chars (rejects `.photography`, `.consulting`) while the extractor allows 10.
- `_email_quality` prefix rules: `auto*` hard-rejected (bad for auto-repair niches), `pr*` gets a bonus (`preston@`).
- Places API: legacy endpoints (not enable-able on new Google Cloud projects since Mar 2025); one paid Details call per result; `hours` stored as "Open" only if open at scrape time; category is raw `types`.
- "Raw HTTP" provider is effectively non-functional (regex over minified Maps HTML; several variables computed and unused).
- Selenium: obfuscated CSS classes (`hfpxzc`, `DUwDvf`, `F7nice`) break often; fixed sleeps; clicks every card (~4–7 s each); Google caps a search at ~120 results, so "500" max results is not reachable; no phone/lat-lng/place URL from list view; webdriver-manager redundant with Selenium Manager.
- Pause only works during enrichment, not during scraping.
- Bulk-email and heatmap Stop buttons re-enable Start while worker threads are still running → two runs can write to the same lists.
- Heatmap: launches a fresh Chrome per grid point (49 launches for 7×7); "Target Business" marker is placed at the city centre, not at the business; loose name matching (`"dental" in name`); `rank-1` label shows "Not found (>-2)" when no data.
- `HIST_FILE` uses `"__file__" in dir()` inside the class body (always False) → history JSON is written to the current working directory, while settings go next to the script.
- `verify=False` on most requests + global `warnings.filterwarnings("ignore")`; ~50 bare `except:` blocks hide real errors.
- No ZIP-code input at all (country + city dropdown; default country Pakistan). Target workflow is keyword + US ZIP.
- Outdated pricing text in Settings tab ("$200 credit/month", "5000 free requests", SerpAPI "$50/month").

**Security:** no API keys hardcoded in source (good), but keys are saved in plaintext `leadhunter_settings.json` next to the script (easy to commit/share by mistake). TLS verification disabled on most calls. Business names are injected unescaped into heatmap HTML (local-only, low risk).

**Scalability:** single process, threads + Tk `after()`, no queue/resume, no cache, no rate-limit config, no credit tracking, desktop-only UI. Fine for 100 leads at a time; not for multi-ZIP runs.

#### Recommendation: Path (B) — new clean version alongside v3
v3 mixes UI, scraping, enrichment and scoring in one file, has no storage layer and no ids, and its scoring model is inverted. Phases 1–10 need a DB keyed by `place_id`, cache/TTL, a provider interface, async Playwright and a web dashboard — retrofitting all that into the Tk file would be a rewrite anyway. Build `leadengine/` next to v3, port the good parts (email extractor with the queue bug fixed, cfemail, obfuscation, filters, RDAP, SerpAPI mapping, Selenium consent handling), and leave v3 untouched and runnable.

#### Proposed structure
```
legacy/LeadHunterPro_v3.py        # untouched original
leadengine/
  config.py  logging.py  credits.py
  db/        models.py repo.py cache.py migrations/
  providers/ base.py serpapi.py places.py osm.py playwright_maps.py selenium_legacy.py
  geo/       zcta.py grid.py
  enrich/    emails/ (crawl, extract, verify, guess)  website_score/  ads/  domain_age.py
  scoring/   opportunity.py
  outreach/  preview_pages/  drafts/
  ui/        (Phase 7)
  cli.py
data/zcta_gazetteer.txt
tests/
.env.example  pyproject.toml  PROGRESS.md
```

#### Proposed data model (core tables)
- `businesses` — place_id (PK), dedupe_key (norm phone + domain), name, categories, phone, address, city, state, zip, lat, lng, website, domain, rating, review_count, last_review_at, photo_count, claimed, hours_json, first_seen, last_seen
- `business_sources` — place_id, provider, raw_json, fetched_at
- `searches` — id, keyword, zip, provider, grid_cell, result_count, ran_at
- `search_results` — search_id, place_id, rank
- `enrichments` — place_id, kind (emails / website_score / ads / domain_age / pagespeed …), payload_json, fetched_at, expires_at
- `emails` — place_id, email, source, is_guess, verification, confidence, checked_at
- `lead_status` — place_id, status (New → Preview Built → Emailed → Replied → Won/Lost), updated_at, notes
- `api_usage` — provider, endpoint, units, cost_estimate, at

## Decisions Log
- (2026-10-05) Path B approved: new `leadengine/` package, v3 kept untouched in `legacy/`.
- (2026-10-05) SQLite + SQLAlchemy 2 (Postgres-ready). Internal integer id, `place_id` unique; fallback dedupe = phone + own domain.
- (2026-10-05) Google Places → Places API (New); legacy API can't be enabled on new projects since Mar 2025.
- (2026-10-05) v3 "Raw HTTP" provider dropped (non-functional). Selenium kept as legacy provider until Playwright (Phase 2).
- (2026-10-05) CLI first (typer + rich); web dashboard decided in Phase 7.
- (2026-10-05) Free-tier check: SerpAPI free = 250 searches/month; Places Text Search Enterprise ≈ $35/1,000 with 1,000 free/month.
- (2026-10-05) Owner asked Claude to self-test Phase 1 and continue to Phase 2 without waiting.
- (2026-10-05) Discovery default = free Playwright; paid APIs only fill gaps for shortlisted leads (capped, cached, fill-only).
- (2026-10-05) ZIP data bundled offline (Ready APIs CC BY 4.0 + Census Gazetteer) because census.gov is unreachable from the build machine and offline lookups are faster anyway.
- (2026-10-05) Owner said "start" Phase 3 before live-testing Phase 2; Phase 2 live test still outstanding.
- (2026-10-05) Email verification default = MX (works everywhere); SMTP/Reacher opt-in because port 25 is usually blocked on home connections.
- (2026-10-05) Guessed emails are stored but never used as "best email" and capped at 35 unless verified deliverable.
- (2026-10-05) Owner: "keep testing and build the remaining phases" — Claude continues phase by phase without waiting, self-testing each.
- (2026-10-05) webappanalyzer is GPL-3.0: not bundled; optional local download command instead, plus our own rule set.
- (2026-10-05) LLM layer pluggable; Claude uses the official Anthropic SDK with server-side refusal fallback by default.
- (2026-10-05) Dashboard: FastAPI + htmx (background jobs with live log) rather than Streamlit; local-only by default.
- (2026-10-05) Per-context proxies; captcha -> immediate proxy ban; without proxies a captcha stops the run with a clear message.
- (2026-10-05) Phase 10: resume works at two levels (finished ZIPs in the job + finished grid cells in a ZIP); CI covers Windows because the owner likely runs Windows.
- (2026-10-05) Outreach = drafts only by default. Sending is opt-in, per-email approval, throttled, CAN-SPAM footer + List-Unsubscribe, separate outreach domain enforced via `allowed_from_domains`; unsubscribe handled by reply ("unsubscribe") + IMAP check rather than a hosted link.

## Next Steps
- Owner:
  - pull the latest code (`setup.bat`), open **Areas**;
  - scan a few wealthy towns for your keyword;
  - open 🎯 My targets and run **★ Full audit** on 2–3 leads;
  - build a pro preview and the audit report, then read the email draft.
- Next build (owner's choice):
  - **MailWizz integration**: list + custom fields + template + campaign through its API (needs the MailWizz URL
    and API key).
- Later ideas:
  - auto video audit (screen recording of their site + voice);
  - keyword volume / CPC from DataForSEO;
  - backlinks vs competitors;
  - a monthly client report for won clients;
  - sending-domain checks (SPF / DKIM / DMARC).

### Open questions for owner
1. Which OS and Python version do you use? (Instructions assume Windows + Python 3.11+.)
2. The brief mentions a "Google Search API" source — the uploaded v3 has Places API + Raw HTTP instead. Is there a newer version of the file?
3. GitHub push from the build session is blocked (Claude GitHub App has no access to this repo) — needs reconnecting before commits can be pushed.

## Setup & Keys
`.env` (copy from `.env.example`; never committed — in `.gitignore`):
- `SERPAPI_API_KEY` — SerpAPI Google Maps searches (default provider).
- `GOOGLE_PLACES_API_KEY` — Google Places API (New); enable "Places API (New)" in Google Cloud.
- `CONTACT_EMAIL` — sent in the User-Agent to free OpenStreetMap services (their policy asks for it).
- `DATABASE_URL` — optional; default SQLite `data/leadengine.db`.
- `LOG_LEVEL` — DEBUG / INFO / WARNING.
- `PROXIES` — optional comma-separated proxy list (http://user:pass@host:port, host:port, host:port:user:pass, socks5://...).
- `PROXY_FILE` — optional file with one proxy per line.
- `REACHER_SECRET` — optional secret header for a self-hosted Reacher email verifier.
- `PAGESPEED_API_KEY` — Google PageSpeed Insights (free key; needed for volume).
- `NETLIFY_TOKEN` / `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` — preview hosting (Phase 8).
- `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `GROQ_API_KEY` / `OLLAMA_URL` — AI provider chosen in `[llm]`.
- `OUTREACH_SMTP_USER` / `OUTREACH_SMTP_PASSWORD` — outreach mailbox login (app password) for IMAP drafts, reply checks and opt-in sending (Phase 9).
- `OUTREACH_WEBHOOK_URL` — optional n8n / Make / Zapier webhook for drafts.
- `OPENPAGERANK_API_KEY` — optional, free: domain authority in the Local SEO score.
- `ALERT_WEBHOOK_URL` — optional: new-advertiser alerts to n8n / Make / Zapier / Slack.
Non-secret settings (cache days, retries, concurrency, price estimates) live in `config.toml`.
The legacy v3 tool still keeps its own keys in `leadhunter_settings.json` (ignored by git).
