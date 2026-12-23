# LeadEngine — Project Status

Last updated: 2026-12-23 10:15 PKT (updated after every work step — the newest line of the Live log, section 9, is the current step)

One page to see what is built, what is waiting, and what comes next.
Full history with proofs: [PROGRESS.md](PROGRESS.md). How to use the tool: [USER_GUIDE.md](USER_GUIDE.md).

---

## 0. Handoff — read this first if you are a new Claude session

The owner may move this work to a new Claude account. If you were given this file, you can continue on your own:
read this section, then the Live log (section 9), then carry on with the next step there.

**The owner:** speaks Roman Urdu, lives in Pakistan, runs the agency "Aun SEO". He is not a programmer: he
downloads a branch as a ZIP from GitHub and runs `setup.bat` / `start.bat` on his Windows laptop.

**His rules (always follow):**
- Reply to him in short, simple Roman Urdu. Text inside the tool and in these docs is easy English.
- Every new feature goes on its own test branch. It joins his live tool only after he tests it and says OK
  (exception: Phase 9, he asked on 22 Dec 2026 to put it into the live tool when it is finished and tested).
- Never use a paid service or spend credits on something new without asking him first.
  (He allowed tests with his Firecrawl credits.)
- API keys go only into the tool's Settings → Keys. Never write a key into the repo, a file, a commit or memory.
- Setup / how-to help: one step at a time, then wait for his screenshot.
- Research answers must be based on real data with sources; say clearly what is only an estimate.

**Repo:** https://github.com/arslan55333/arslan553

| Branch | Built on | Notes |
|---|---|---|
| `claude/project-analysis-issues-fr1dyt` | — | His live tool (GitHub default branch), the branch **update.bat** installs. Never push here without his OK. Since 23 Dec 2026 = Phase 9 |
| `claude/live-backup-before-phase-9` | — | The live tool as it was before (commit 9652131) |
| `claude/leadengine-10x` | live branch | Round 6 + 7 |
| `claude/phase-0-firecrawl-v2` | 10x | Elite Phase 0 |
| `claude/phase-1-area-picker` | phase-0 | Elite Phase 1 — done, waiting for his test |
| `claude/phase-2-lead-types` | phase-1 | Elite Phase 2 — done, waiting for his test |
| `claude/phase-3-rank-matrix` | phase-2 | Elite Phase 3 — done, waiting for his test |
| `claude/phase-5-citations` | phase-3 | Elite Phase 5 — done (Engine v2 + Bank), waiting for his test |
| `claude/phase-4-video-v2` | phase-5 | Elite Phase 4 — video v2 done (his own voice / intro clip plug in later). **The one he is testing now (21 Dec)** |
| `claude/phase-7-global` | phase-4 | Phase 7 done (countries, personal page, night check, owner sources, backup). He tested it on 22 Dec |
| `claude/phase-8-sites-video` | phase-7 | Phase 8 done (8 landing page designs, rivals' homepage study, video v3 with voice, lead page action bar, wrong-stars fix) |
| `claude/phase-9-full-audit` | phase-8 | Phase 9: full check, whole websites, film, Citation Builder, update.bat, check of the whole tool. **Newest branch** (same as the live tool) |
| `ci/windows-real-run` | — | A one-time test on a Windows machine at GitHub (23 Dec). Not needed any more, can be deleted |

**Fresh sandbox setup:**
```
git clone https://github.com/arslan55333/arslan553 && cd arslan553
git checkout claude/phase-9-full-audit       # the newest branch in the table above
python3 -m venv ../venv && ../venv/bin/pip install -e ".[dev]" ruff
../venv/bin/python -m playwright install chromium
../venv/bin/python -m pytest -q               # 556 tests, about 5 minutes
```
Lint the files you change with `ruff check`; add no new issues compared with the parent branch.
Push after every finished step and add a line to the Live log, so the next session can pick up from there.
Every push runs the tests on real Windows machines at GitHub (Actions): **look at the result** (`gh api repos/arslan55333/arslan553/actions/runs`);
they were red from Phase 7 to 9 without anybody noticing. The job `windows-update` installs the version of 22 Dec and runs update.bat on it.

---

## 1. Where the code is (branches)

| Branch | What it is | Status |
|---|---|---|
| `claude/project-analysis-issues-fr1dyt` | Your live tool (GitHub default branch) | **Phase 9 since 23 Dec 2026** (he asked for it on 22 Dec). The tool as it was before: `claude/live-backup-before-phase-9` |
| `claude/leadengine-10x` | Round 6 + Round 7: Simple mode, "10x" features, speed | Built, 370 tests pass — waiting for your test |
| `claude/phase-0-firecrawl-v2` | Elite Phase 0 (Firecrawl moved to v2) + this file. Built on top of `claude/leadengine-10x` | Firecrawl part done and live-tested with your key; 374 tests pass — waiting for your test |
| `claude/phase-1-area-picker` | Elite Phase 1 (area picker + money score). Built on top of `claude/phase-0-firecrawl-v2`, so it has everything above | ✅ Done 21 Dec 2026 — included in Phase 2 |
| `claude/phase-2-lead-types` | Elite Phase 2 (lead types by offer). Built on top of `claude/phase-1-area-picker`, so it has everything above | ✅ Done 21 Dec 2026 — included in Phase 3 |
| `claude/phase-3-rank-matrix` | Elite Phase 3 (Rank Matrix + Underdog). Built on top of `claude/phase-2-lead-types`, so it has everything above | ✅ Done 21 Dec 2026 — included in Phase 5 |
| `claude/phase-5-citations` | Elite Phase 5 (Citation Engine v2 + Citation Bank). Built on top of `claude/phase-3-rank-matrix`, so it has everything above | ✅ Done 21 Dec 2026 — included in Phase 4 |
| `claude/phase-4-video-v2` | Elite Phase 4 (video audit v2 + website bot-check fix). Built on top of `claude/phase-5-citations`, so it has everything above | ✅ Done 21 Dec 2026 — the owner is testing this one now |
| `claude/phase-7-global` | Elite Phase 7 (UK / CA / AU / DE, personal page, night check, owner sources, daily backup). Built on top of `claude/phase-4-video-v2` | ✅ Done 21 Dec 2026 — he tested it on 22 Dec (his notes became Phase 8) |
| `claude/phase-8-sites-video` | Elite Phase 8 (8 landing page designs, study of the top businesses' homepages, video with voice, action bar on the lead page, wrong-stars repair). Built on top of `claude/phase-7-global` | ✅ Done 22 Dec 2026 — he tested it on 22 Dec (his notes became Phase 9) |
| `claude/phase-9-full-audit` | Elite Phase 9 (full check with proof, 5 whole websites, the long and the short film, Citation Builder + Chrome form filler, update.bat, check of the whole tool). Built on top of `claude/phase-8-sites-video` | ✅ Done 23 Dec 2026 — also in the live tool; **waiting for his test** |

**How he gets a new version (since Phase 9):** close the tool → double-click `update.bat` in its folder → `start.bat`.

**Rule:** new work always goes on a test branch. It joins the live tool only after you test it and say OK.

**How to test a branch:** download
`https://github.com/arslan55333/arslan553/archive/refs/heads/<branch-name>.zip`,
unzip into a new folder, double-click `setup.bat`, then `start.bat`, then
Settings → Bring over (brings your keys and old leads from the old folder).

---

## 2. What the tool does (short)

1. You type a keyword ("plumber") and pick a ZIP, city, county or state.
2. It searches Google Maps area by area and saves every business it finds.
3. It checks the best ones: Google profile, website, emails, local SEO, Google Ads, domain, citations.
4. It scores each lead (Hot / Warm / Cold / Skip) with plain reasons.
5. For the leads you pick, it builds a preview website, an audit video and a personal email.
6. Emails go out through MailWizz; replies and page views come back as alerts.

---

## 3. Done so far

### Finding leads
- Free Google Maps search with an adaptive grid: a search box that comes back full (~120 results) is split into 4 smaller boxes.
- Whole city / county / state / "near this ZIP" scans; a stopped scan resumes where it left off.
- Shared tiles for multi-ZIP scans (no searching the same area twice).
- Ads finder (everyone paying Google), Lead Hunter, Radar (newly registered companies), market weakness per ZIP.
- Paid sources (SerpAPI, Google Places API) are off by default and only fill gaps.
- One business = one lead (merged by Google's place ID), even when it is found by many keywords.

### Checks on each lead
- **Google profile:** claimed or not, photos, hours, review dates, owner replies, categories.
- **Website score 0–100:** quick check for every site; full check (PageSpeed, screenshots, site age from the Wayback Machine) for weak sites and advertisers.
- **Emails + owner names** from the website and Facebook; MX / SMTP verification.
- **Local SEO audit:** on-page, Google profile, authority.
- **Google Ads:** live search ads, Local Services Ads, Maps sponsored pins, AW- tags in the site code (also inside Google Tag Manager), Ads Transparency Center → Active / Likely / Past / None.
- **Domain Rescue:** expiring, expired, for sale (RDAP).
- **Fake listing hunter**; national chains are skipped.
- **Citations:** free search in our own browser (or Firecrawl / SerpAPI) + gap against the top competitors.
- **Rank map** (geo-grid, share of top 3), reviews audit, keyword numbers + "money on the table", AI visibility (paid, off).

### Scoring and CRM
- Opportunity score with one-line reasons; "What works" learns from your replies.
- CRM statuses (New → Preview Built → Emailed → Replied → Won / Lost), notes, never-contact-twice, CSV / Excel export.
- Simple mode with a left menu: Find leads → My leads → one-screen lead view → Emails.
- Team mode: logins, give out leads, call list with script and notes.

### Outreach
- Preview website per lead (their own logo and Google photo), audit report page, 60-second video (title card, Maps rank vs #1, your intro clip, optional voice), all on one public site with view tracking.
- Personal email opener from a real detail (5-star review, ad, Maps rank, years in business); permission-first first email.
- MailWizz Bridge, Deliverability Guard (SPF / DKIM / DMARC, auto-pause, warm-up), Reply Brain, Signals inbox, monthly client report.

### Speed and setup
- Two job lanes (browser + network), best-first batches of 15, PageSpeed pause when Google says "too many", time per step in the log.
- Windows: `setup.bat`, `start.bat`, `backup.bat`, `schedule.bat`; Settings → Bring over from the old folder.

---

## 4. Waiting on you

| # | What | Why |
|---|---|---|
| 1 | Test Phase 9 on your laptop: full check, website, long and short video on 2 or 3 leads | His own leads and his own network (a run on a Windows machine at GitHub worked: check, website, film with voice, citation plan) |
| 1c | Test the Citation Builder on one client, with the Chrome form filler | He said he will test it (22 Dec) |
| 1b | On **Find leads** type a ZIP, then press **Show neighborhoods** — send a screenshot | OpenStreetMap could not be reached from Claude's sandbox; it should work on your laptop |
| 2 | PageSpeed key → Settings → Keys | Faster, complete website checks (25,000 free checks a day) |
| 3 | Firecrawl key → Settings → Keys, then press **Test** | The tool needs its own key. The Firecrawl connector in Claude is only for Claude's own research; it does not give the key to the tool |
| 4 | MailWizz API key → Settings → Keys (type it yourself, never in chat) | Sending |
| 5 | Port 25 test result from the Contabo server | SMTP email verification |
| 6 | One run's "Time per step" (Jobs page → open the run → copy the last lines) | Fix the slowest step with real numbers |
| 7 | 1–2 minute voice recording (phone is fine) + OK to clone your own voice; optional 5–10 s hello clip — **he said he will send it on 22 Dec 2026; remind him if it hasn't come** | Video voice + intro (Phase 4; the video works without them) |
| 7b | A picture of him, or a 5-9 second clip looking at the screen (Settings → Video settings) | The round face window in the corner of the video |
| 7c | Which voice he likes best (he can listen to 7 samples in Settings → Video settings); Claude can't hear them | The video's voice |
| 8 | Laptop RAM, GPU (NVIDIA or not) and free disk space (it was 1.9 GB) | Voice speed, parallel work |
| 9 | 5 good and 5 bad leads from your test | Tune the score to your taste |
| 10 | DataForSEO: yes or no (paid) | Phase 6 only |
| 11 | Settings → Your details: booking link (Calendly / Cal.com) and sender email | The personal page's button |
| 12 | Optional free keys: COMPANIES_HOUSE_API_KEY (UK), ABN_LOOKUP_GUID (Australia) | Owner names |

---

## 5. Built but not yet tested live

- Picking the listing photo on real Google Maps pages.
- Free citation search when Google shows a captcha.
- YouTube boxes inside a lead's website show black in Claude's sandbox (YouTube is blocked there); on your laptop they load.
- **Show neighborhoods** on the Find page (OpenStreetMap is blocked inside Claude's sandbox; tested with a fake server).
- Phase 7: Companies House / ABN Lookup / BBB calls (tested with answers shaped like the official APIs, no live keys);
  a real search outside the US; the night check at 9 pm their time; time zones on Windows (tzdata).

---

## 6. Next — the Elite plan

> These phases are new (December 2026). They are not the old "Phase 0–10" build steps in PROGRESS.md.
> Each phase is built on its own test branch and goes live only after your OK.

| Phase | What | Status |
|---|---|---|
| 0 | Firecrawl v1 → v2; PageSpeed key check; fix the slowest step from the time log | Firecrawl ✅ · slowest step ✅ (domains 27 s → 2 s) · PageSpeed key waiting on you |
| 1 | Area picker + Census data + Money score | ✅ Done (21 Dec 2026) — waiting for your test |
| 2 | Lead types by offer (your suggestion) | ✅ Done (21 Dec 2026) — waiting for your test |
| 3 | Rank Matrix + Underdog | ✅ Done (21 Dec 2026) — waiting for your test |
| 4 | Personal audit video v2 | ✅ Done (21 Dec 2026) — your own voice + intro clip plug in later |
| 5 | Citation Engine v2 + Citation Bank, then Citation Builder | ✅ Engine v2 + Bank done (21 Dec 2026) · Builder waits for your OK |
| 6 | Optional paid "Turbo" (DataForSEO) | Only with your OK |

### Phase 0 — Firecrawl v2 and quick fixes
- Why: Firecrawl removed its old v1 API for free plans on 10 December 2026 and for everyone on 17 December 2026;
  v1 calls now get "HTTP 410". The tool still used v1 — **your live branch too**, so its Firecrawl features fail
  until this fix goes live.
- ✅ Done (20 Dec 2026): page reading, page list (map), search, AI site info and the Settings **Test** button now
  use v2. Real credits are read from Firecrawl's answer. A retired-version answer (410) switches Firecrawl off for
  the run instead of failing on every lead.
- ✅ Tested: 374 tests pass (4 new). Live check with the real API through the Firecrawl connector: one search and
  one page read (3 credits) — the answers match what the code reads.
- ✅ Live test with your real key (20 Dec 2026), through the tool's own code: Settings Test ("key works:
  84,849 credits left"), search, page read, page list (200 pages, 27 service pages), AI site info (services,
  areas, phone, online booking) and a citation audit (5 listings found, 5 core sites missing) — 11 credits.
- ✅ Slowest step fixed, using the time log of our own live run (20 Dec 2026): "domains" went from 27 s to 2 s
  for the same 5 businesses. A domain shared by several listings (3 Roto-Rooter listings) is now checked once
  per run, up to 4 checks run at the same time, and slow RDAP answers are not waited on so long.
- Waiting on you: put the Firecrawl key in Settings on your laptop and press **Test**; add your PageSpeed key.
  Your own "Time per step" log is still welcome (your laptop and network may have a different slow step).

### Phase 1 — Area picker
- ✅ Done (21 Dec 2026, branch `claude/phase-1-area-picker`). Census data is stored inside the tool (no key).
- Type a ZIP on **Find leads** → a card: people, homes, % owner-occupied, % detached houses, % built before 1980
  (+ median year), income, **💰 money score** (with "why"), how many businesses of your service were already found.
  - Tick boxes: cities / towns covering the ZIP (Census ZIP–place file, % of the ZIP) and neighborhoods
    (OpenStreetMap, button "Show neighborhoods"). Ticked places are also searched by name ("plumber Katy, TX").
  - Nearby ZIPs with distance, people, money score and "found so far" — ticked ones are searched after yours.
- Type a city / county / state → ZIP table with money score + **Search order**: biggest towns or best money score.
- Money score 0–100 = owners 25 %, detached houses 20 %, homes built before 1980 25 %, income 15 %, home value 15 %
  (each compared with all US homes; weights in `config.toml` → `[area_money]`). 80+ Excellent, 60+ Good, 40+ Fair.
- ✅ Tested: 21 new tests; screenshots of the card; live run 77493: one map box found 85 plumbers, the
  "plumber Katy, TX" search found 117 — 65 of them new (69 s, free).
- Command line: `python -m leadengine discover "plumber" --zip 77493 --place "Katy, TX"`.

### Phase 2 — Lead types by offer
- ✅ Done (21 Dec 2026, branch `claude/phase-2-lead-types`).
- Each lead gets the offers that fit, each with its own Hot rule (`config.toml` → `[offers]`):

| Offer | Hot when |
|---|---|
| Website rebuild | Weak site (< 50) or a hard problem (old CMS / tech, no HTTPS, not mobile friendly) + a review in the last 90 days (no ads needed) |
| No website | No real website + 10+ reviews + a recent review + a phone (the preview site is the pitch) |
| Ads waste | Paying for Google / LSA / Maps ads + landing page or site < 60 (any review count) |
| Local SEO | Good website, local SEO < 35 + a recent review (ranking part comes with Phase 3) |
| Unclaimed listing | Owner never claimed the Google listing + 10+ reviews + a recent review |
| Fake competitors | 3+ likely fake listings rank above them |

- Lead label = best offer. A modern site is no longer "Skip" when another offer fits; all checks done and no offer
  fits → "Cold (no offer fits)".
- Deep-check gate: 20+ reviews, OR a paid Maps listing, OR 10+ reviews with no website / a recent review.
  Chains and listings sharing one website are skipped **before** deep checks; order by offer fit.
- `privacy@` / `legal@` / `sms@` / opt-out addresses are never the best email.
- My leads: "What to sell" chips + offer tags on cards; lead page: "What to sell them".
- Bug found in live data and fixed: modern WordPress sites were marked "WordPress 3.7.1 (before 2018)" (the tool
  read the version of the bundled jQuery).
- ✅ Live proof (plumber 10001): old top 5 deep checks = 3 Roto-Rooter + 2 giants (all Skip); new top 5 = mid-size
  plumbers with 132–268 reviews. Rescore of 258 real leads: No website 44, Unclaimed 38, Local SEO 1.

### Phase 3 — Rank Matrix + Underdog
- ✅ Done (21 Dec 2026, branch `claude/phase-3-rank-matrix`).
- Lead page → **Rank Matrix → Run** (free, ~2 min): 5 keywords (editable) × 5 places (their location, ZIP centre,
  nearby towns / ZIPs inside the service area) → one Google Maps search each. Table: green 1–3, amber 4–10,
  red 11–20, "—" = not in top 20, plus one summary line.
- **Underdog:** competitors in the top 3 where the lead is not, with fewer reviews or a lower rating (not counted
  when they are 1.5+ km closer to the searcher), with the visible differences: main category, distance, new reviews
  in 90 days, photos, service in the name, website, claimed listing, owner replies.
- Feeds the Local SEO offer, the competitor email (first line) and the video title card.
- ✅ Live: A&E NYC Plumbing — top 3 in 11 of 25, 5 underdogs (Brooklyn Emergency Plumbing Co: 56 reviews vs 145).
- Not built yet: the optional weekly re-check with a trend (the old Rank map watch still works for one keyword).

### Phase 7 — Other countries + personal page per lead (✅ built 21 Dec 2026, branch `claude/phase-7-global`)
Owner's words: build for UK, Canada, Germany, Australia too; a personal page per lead; find more (free / open-source
tools) — only verified facts, no guesses. He said: SKIP "reviews per month" and SKIP "learning from results" for now.
Plan (in this order; tick in the Live log):
1. Countries foundation: country per search (Google Maps `gl`), international phone numbers, postal codes from
   GeoNames (CC BY, commercial use allowed), area picker outside the US.
   **The email-law guard (block cold email per country) was built and then REMOVED on the owner's request
   (21 Dec 2026, 21:47: "ye to maine kaha hi ni hai"). Do not add email blocking by country again; he decides.**
   **Screen fix (22 Dec 2026): his first run of this branch showed a wall of plain links (photo). Reproduced: Chrome
   re-used app.css of the older version (same 127.0.0.1 address). Now every page links `app.css?v=<hash>`, `/static`
   is sent with `Cache-Control: no-cache` (FreshStatic in leadengine/ui/app.py) and .css/.js types are forced
   (Windows registry can say text/plain). Keep this. One-time cure on an old copy: Ctrl+F5.**
2. Personal page per lead: one link = video + Google Maps position + top problems + free design + "book a call";
   tracks opened / video watched % / clicks; German version for DE.
3. Primary-category check (Whitespark 2026: primary category = #1 factor) + existing category gap on the Simple lead
   page, in emails and video; night rank check (Whitespark 2026: "open at time of search" = #5) — re-run the Rank
   Matrix at the lead's local evening; fake listings above them in the video.
4. Owner names: German Impressum (§5 DDG requires the owner/managing director name), UK Companies House officers
   (free key, 600 requests / 5 min), Australian ABN Lookup (free GUID; sole traders' legal name), review-reply
   signatures, BBB "Business Management" (US/CA).
5. Daily backup (DB + settings, keep 7) and a safe Update button.

### Phase 4 — Personal audit video v2
✅ Built (21 Dec 2026, branch `claude/phase-4-video-v2`): `leadengine/preview/video_v2.py`, Settings → Video settings →
Style (New / Old), lead page GIF + “Email code”. Demo for A&E NYC Plumbing: 37.9 s. Plan as agreed:
- ~75 seconds: your real intro → their Google Maps position vs a competitor → their website like a screen recording (browser frame, moving cursor, hand-drawn circle, zoom, one sentence per issue, 4–5 biggest issues only) → their preview site on a phone → soft ending.
- Voice: your own voice, cloned on your own computer with Chatterbox (open source, MIT licence, free).
- Only real, measured issues with real numbers.
- Email gets a GIF thumbnail that opens their personal video page (views are tracked).

### Phase 5 — Citation Engine v2, then Citation Builder
- ✅ Engine v2 + Citation Bank done (21 Dec 2026, branch `claude/phase-5-citations`):
  - Deep check (lead page button): phone in 3 formats, name + city, name + street, address; up to 50 results per
    search; duplicates; listing pages opened and compared exactly (old phone / old ZIP / removed).
  - Must-haves: sites 2+ competitors in the same town + niche use (from the bank).
  - Citation Bank (More tools): every source with kind, area, niche, example + submit link, businesses and
    competitors seen, indexed, last seen; CSV; "Find local listing sites in a town" (6 footprint searches).
  - ✅ Live: A&E NYC Plumbing — Yahoo Local shows an old phone, MapQuest duplicate, missing Angi / BBB / Nextdoor /
    Yellow Pages; Katy TX plumbers — 22 local sources.
- Not done yet: "is the listing page indexed" by a separate Google check (now: indexed = found in a search);
  competitor mining for the top 10 (now: the top 3 from the gap check + the bank grows with every check).
- ✅ **Citation Builder** built in Phase 9 (23 Dec 2026): `leadengine/citations/`, `browser-filler/`, USER_GUIDE section 2f.

### Phase 6 — Optional paid Turbo (only with your OK)
- DataForSEO for rank grids at scale and competitor business info (extra categories, review keywords, claim status). The free browser stays the default.

---

### Phase 8 — Landing pages and a human-like video (✅ built 22 Dec 2026, branch `claude/phase-8-sites-video`)
Owner's words (22 Dec, 03:53): the preview is "bht basic", one template, options come after a lot of scrolling; the video
is 20 seconds and explains nothing; it must feel like "kisi human ne beth k mera business prha" and then recorded it.
What was wrong: the video only used checks that already existed (no Rank Matrix, no website = name + phone picture, 19 s).
What was built: see PROGRESS.md (Phase 8 table) and USER_GUIDE sections 4 and 4b.
Rules that must stay: pages and videos say only what the listing, the website or the search really shows; AI text stays
off unless he turns it on (`[preview] ai_text`); everything is free. Old saved style "v2" now means the new video
("v2-old" = the silent one), an old `style = "pro"` in config.toml means "pick a new design" ("classic-pro" = the old page).
Runtime data (`/data/`) is not part of the repo: never `git add` it (leads, keys, pages, videos live there).
Ideas left: his own cloned voice (needs his recording), German texts for the pages and the video, more trade packs.

### Phase 9 — Full check, whole websites, Citation Builder, check of the whole tool (✅ built 23 Dec 2026, branch `claude/phase-9-full-audit`)
Owner's words (22 Dec, 14:07): the video must show many pinpoint problems so the owner feels that his whole website was checked, plus the SEO
basics for everyone; a business with a very basic website must get something far better; look at experts and competitors and put their gap
into our page; look at the whole tool again, tell him each thing, make it bug free; build the citation part better than the other tools; put it
all into his real tool; then a new demo video.
What was built and what was wrong: see PROGRESS.md (Phase 9 tables). How to use it: USER_GUIDE sections 0, 2f, 4, 4b.

**How it works inside**
- `leadengine/audit/`: `read.py` opens pages like a visitor (every fact with its place on the screen), `collect.py` reads the whole site and the
  rivals, `rules.py` turns facts into points (good / weak / bad / unknown; weights follow Whitespark 2026), `lead.py` runs it for a lead and saves
  `data/audits/<id>/audit.json` + pictures, `report.py` is the page under the film.
- `leadengine/preview/`: `story.py` writes what is said (only from the points), `stage.py` is the filmed page, `screens.py` takes the Google pictures,
  `video_v3.py` puts it together. Priorities (`prio`) decide what goes when the film gets too long.
- `leadengine/sitebuild/site.py` + `templates/site`: the whole website. `LOOKS`: crew, daylight, ledger, nightline, word.
- `leadengine/citations/`: `directories.py` (the checked list), `nap.py` (names, phones, streets in 5 countries), `finder.py` (search, open, compare),
  `profile.py` (details + texts), `builder.py` (plan, re-check, score). The Chrome filler talks to `/api/filler` on this computer only.

**Rules that must stay**
- Nothing is claimed that was not measured. "Not found" only for a directory that was really searched.
- Robot checks are never worked around: the tool stops and says so. The filler never sends a form.
- Prices on previews: usual US ranges from HomeGuide with the source; other countries show none.
- No blocking or flagging of emails by country (he had it removed on 21 Dec 2026).

**Good next steps (only with his OK):** his own voice (needs the recording), German page and film texts, prices for UK / AU / CA from a source we can name,
a monthly "what changed" film for paying clients, DataForSEO (paid).

## 7. Parked ideas (for later)

- **Owner name, 3 more free sources:** owner's signed replies to Google reviews ("Thanks! – Mike"), the BBB profile's "Business Management" section, state business registries (e.g. Florida Sunbiz officers).
- **Residential proxies:** only when you run 20+ ZIPs a day.
- **Google Places API:** Google allows keeping only the place ID long-term, so it stays off for CRM data.
- **PostgreSQL:** when the team works from several computers — on the Contabo VPS (not Supabase free: 500 MB limit).

---

## 8. Facts checked (December 2026)

| Fact | Source |
|---|---|
| Firecrawl v1 removed for free plans on 10 Dec 2026 and for everyone on 17 Dec 2026 (old calls return HTTP 410) | [Firecrawl migration guide](https://docs.firecrawl.dev/migrate-to-v2) |
| Firecrawl credits: page read 1 (cached too), JSON site info +4, map 1, search 2 per 10 results; enhanced proxy +0 | [Firecrawl billing](https://docs.firecrawl.dev/billing) |
| PageSpeed key: 25,000 free checks per day | Google PageSpeed Insights API docs |
| Census API: 500 queries a day without a key; the key is free | [Census API user guide](https://www.census.gov/data/developers/guidance/api-user-guide.html) |
| DataForSEO Maps: $0.0006 per search (standard), $0.002 (live) | [DataForSEO pricing](https://dataforseo.com/pricing/serp/google-maps-serp-api) |
| Local Falcon: $0.05 per grid point (a 5×5 scan = $1.25) | Local Falcon pricing |
| Whitespark Citation Finder $33–149 / month; BrightLocal Citation Builder $2–3.20 per site | Whitespark and BrightLocal pricing pages |
| People who send video audits for a living advise 60 to 120 seconds with a few clear problems; reported replies 10–16 % against about 4 % for plain cold email (vendor numbers, not a study) | video prospecting guides, read 22 Dec 2026 |
| Local ranking factors 2026 (47 experts): map pack = Google profile 32 %, reviews 20 %, on-page 15 %, citations 6 %; for AI answers citations 13 % | Whitespark Local Search Ranking Factors 2026 |
| About 7 of 10 homeowners are more likely to call when they see prices, about 8 of 10 look at online booking | homeowner surveys 2025, read 22 Dec 2026 |

---

### Facts checked for Phase 7 (21 Dec 2026, official sources) - background only; the owner chose not to block emails by country
- UK ICO (PECR B2B guidance): the electronic-mail rule doesn't apply to corporate subscribers (companies, LLPs,
  Scottish partnerships); sole traders + other partnerships = individual subscribers (consent / soft opt-in).
- Germany: UWG § 7 (2) Nr. 2 (gesetze-im-internet.de) - email advertising needs prior express consent; IHK pages:
  B2B too, B2B calls need at least presumed consent, letters ("Briefwerbung") allowed in principle.
- Canada: CRTC CASL guidance + CompuFinder (FCA): conspicuous publication, no "no CEM" statement, relevant to role;
  not for addresses mined from third-party directories.
- Australia: Spam Act 2003 Sch. 2 cl. 4 (consent from conspicuous publication) and s. 22 (harvested lists only
  prohibited in connection with messages that break s. 16).
- Companies House API: free key, 600 requests / 5 minutes. ABN Lookup web services: free, GUID by email.
- § 5 DDG (Germany, since 14 May 2024): Impressum must name the owner / legal representative, email + phone.
- GeoNames postal codes: CC BY, commercial use allowed. Whitespark LSRF 2026: primary category #1, open at time of
  search #5. Chatterbox Multilingual: MIT, 23 languages incl. German.
- Comparable paid features: Sendspark (AI voice says the name, personal landing page, watch analytics), lemlist
  (personalized images / landing pages), HighLevel Prospecting ($29/month premium: audit report with listings,
  reviews, GBP, rankings heatmap). Our tool now has the landing page + watch analytics; voice waits for his recording.

## 9. Live log (newest last)

| Time (PKT) | Step | Result |
|---|---|---|
| 2026-12-20 18:59 | Owner: write this status file, then start Phase 0 | Done |
| 2026-12-20 19:20 | Phase 0: Firecrawl moved to API v2 | 374 tests pass, pushed to `claude/phase-0-firecrawl-v2` |
| 2026-12-20 19:40 | Owner allowed all domains for the build machine; live test with his Firecrawl key | Key works (84,849 credits); search, page read, page list, site info, citations all work (11 credits) |
| 2026-12-20 19:55 | Handoff section added; branch `claude/phase-1-area-picker` created | Done |
| 2026-12-20 19:55 | Small live Google Maps run: "plumber", ZIP 10001, max 5 deep checks, no paid services | Works. 109 businesses from 1 search box (~1 min); 69 have a website; 48 have 20+ reviews and 4.0★+ |
| 2026-12-20 19:58 | What the live run showed | All 5 deep checks went to big players: 3 Roto-Rooter listings (same chain, same domain) + Petri (1,181 reviews) + Taylor Group (412) → all "Skip" (modern sites 89–98). Proves Phase 2: skip chains / repeat domains before deep checks and pick by offer, not by review count. Ads check worked (2 Google searches, no captcha); Ads Transparency Center showed a captcha → skipped safely. Time per step: domains 27 s (slowest — RDAP timeouts), ads 8 s, emails 5 s, local SEO 4 s, websites 3 s. Email bug: `privacy.policy@rotorooter.com` was picked as best email — privacy / legal addresses must never be picked |
| 2026-12-20 20:10 | Phase 0: faster domain step | Done — live: 27 s → 2 s for the same 5 businesses; 375 tests pass; on both phase branches |
| 2026-12-20 20:12 | Phase 1 step 1 — Census data: ZIP→city/town file (2020 ZCTA–Place relationship) + ACS 2020–2024 housing tables (B25003 owners, B25024 detached houses, B25034 year built, B25035 median year built, B25077 home value). No API key needed (bulk files) | Done — `zip_housing.csv.gz` (33,772 ZIPs) + `zip_places.csv.gz` (70,086 rows); script `scripts/build_zip_extras.py` |
| 2026-12-20 20:15 | Phase 1 step 2 — `leadengine/geo/housing.py` (loader + Money score 0–100, percentiles weighted by homes) + `pick_zips` / `zip_card` in `leadengine/geo/areas.py` | Done — 12 new tests pass. Examples: 30062 Marietta GA 71 Good, 60634 Chicago 66 Good, 77493 Katy 60 Good, 10001 Manhattan 40 Fair, 75201 Downtown Dallas 30 Low; weights in config.toml [area_money] |
| 2026-12-21 13:49 | Phase 1 step 3 — Find page area card: one ZIP → its cities/towns (Census %), neighborhoods (OpenStreetMap, loads on click), nearby ZIPs with money score, tick boxes; many ZIPs → table with money score + 'search order: biggest / best money score' | Done — screenshots checked (ZIP 77493 card + Dallas, TX table); 17 area tests pass. Note: OpenStreetMap (Overpass) can't be reached from Claude's sandbox (proxy closes the connection); the button is tested with a fake server and shows a friendly message when offline — please check it on your laptop |
| 2026-12-21 13:55 | Phase 1 step 4 — search the ticked places: discover() runs 'service in <place>' Google Maps searches (cached per ZIP + place), adds those businesses to the shortlist; places only for the typed ZIP; extra ZIPs searched after it | Done — live: ZIP 77493 with 1 map cell found 85 plumbers; the 'plumber Katy, TX' search found 117, 65 of them new (69 s, no paid services). 20 area tests pass. CLI: --place "Katy, TX" |
| 2026-12-21 13:59 | Phase 1 step 5 — docs (USER_GUIDE 'Area picker', PROGRESS entry), full test run + lint, push, short report to owner | Done — USER_GUIDE 'Area picker + money score', PROGRESS entry, status file sections 0/1/4/5/6 updated; extra: card shows how many businesses of the typed service were already found per ZIP (21 area tests) |
| 2026-12-21 14:02 | Phase 1 final check — full test suite (about 400 tests, ~4 min) + lint of changed files, then push | Done — full suite 395 passed (3.5 min) + 30 Find page tests after the last change; no new lint issues |
| 2026-12-21 14:04 | Phase 2 step 1 (branch claude/phase-2-lead-types) — before deep checks: skip chains + repeat domains, wider gate (20+ reviews, OR running Maps ads, OR 10+ reviews with no website / recent reviews), order the shortlist by offer fit (ads first, mid-size businesses before giants with 400+ reviews, known modern sites last) | Done — live on the real 10001 scan: old top 5 = 3 Roto-Rooter + 2 giants (all Skip); new top 5 = mid-size plumbers (132–268 reviews); 3 chain listings skipped before deep checks; 53 qualify (was 48). Deep checks of the new 5 took 62 s: sites 77–98 (NYC plumbers mostly have decent sites) — one runs WordPress 3.7.1 (2013) but scored 81 → the offer labels in step 3 must catch old tech. 6 tests |
| 2026-12-21 14:09 | Phase 2 step 2 — never pick privacy@ / legal@ / policy / dmca / abuse emails as the best email (live run picked privacy.policy@rotorooter.com) | Done — legal / privacy / sms / opt-out mailboxes are listed but never picked as best; old leads repaired on rescore. Live: the 3 Roto-Rooter leads (privacy.policy@rotorooter.com) now show no best email. 45 email tests pass |
| 2026-12-21 14:11 | Phase 2 step 3 — offer labels per lead (Website rebuild incl. old tech like WordPress 3.x, No website, Ads waste, Local SEO, Unclaimed listing, Fake competitors), each with its own Hot / Warm rule; the lead label = best offer; config [offers] | Done — 6 offers with their own Hot rules; label = best offer; config [offers]. Live rescore of the 258 real leads: offers no_website 44, unclaimed 38, Local SEO 1 (Mr NYC Handyman: weak local SEO 43). Found and fixed a real bug: modern WordPress sites were marked 'WordPress 3.7.1 (before 2018)' (the version came from the bundled jQuery) — it hit Lopez and Taylor Group in the live run |
| 2026-12-21 14:24 | Phase 2 step 4 — My leads: offer filter chips (Website · No website · Ads waste · SEO · Unclaimed · Fake competitors) + offer tags on lead cards and the lead page | Done — chips + tags + lead page box; screenshots checked on the real leads (No website 42 · Unclaimed listing 31 · Local SEO 1) |
| 2026-12-21 14:26 | Phase 2 step 5 — docs (USER_GUIDE, PROGRESS), full test run + lint, push, report | Docs done (USER_GUIDE 'What to sell', PROGRESS, status sections); full test run started |
| 2026-12-21 14:26 | Phase 2 final check — full test suite + lint, push | Done — full suite 413 passed (3.7 min); no new lint issues in changed files |
| 2026-12-21 14:42 | Phase 3 (branch claude/phase-3-rank-matrix) — Rank Matrix + Underdog built: lead page table (5 keywords x 5 places), underdog competitors with visible differences, Local SEO offer from it, email + video line | Done — live on A&E NYC Plumbing: 25 free Google Maps searches in 129 s, top 3 in 11 of 25, 5 underdogs (e.g. Brooklyn Emergency Plumbing Co, 56 reviews vs their 145); first version searched up to 12 km (Queens) — fixed to the service area. 8 tests |
| 2026-12-21 14:42 | Phase 3 — docs, full test run + lint, push | Done — docs (USER_GUIDE 'Rank Matrix + Underdog', PROGRESS, status); full suite 421 passed (3.7 min); no new lint issues |
| 2026-12-21 14:48 | Phase 5 step 1 (branch claude/phase-5-citations) — Citation Bank: every citation source saved (domain, kind, area, niche, example / submit link, how many businesses and competitors are listed there, last seen); filled from every citation check; Bank page + CSV export | Done — bank table + page (More tools → 🏦 Citation Bank) + CSV + 'Fill from saved checks'; filled automatically by every citation check (lead + competitors). 3 tests |
| 2026-12-21 14:50 | Phase 5 step 2 — deep NAP search: phone in 3 formats, name + city, name + street, address; up to 50 results per search with Firecrawl (2 Google pages in the free browser); every domain kept for the bank | Done — deep mode (6 searches: phone ×3 formats, name + city, name + street, address; up to 50 results each with Firecrawl), duplicate listings flagged, local sources (chambers, best-of lists, add-your-business, .gov) saved to the bank. 5 bank tests |
| 2026-12-21 14:52 | Phase 5 step 3 — open the listing pages (up to 12) and compare name / address / phone exactly (e.g. 'Yelp page shows (281) 555-0199 - Google shows (281) 555-0100'); snippet-only when a site blocks us | Done — live (A&E NYC Plumbing, Firecrawl): 26 listings; Yahoo Local page shows an old phone (914) 227-0803; MapQuest has 2 listings (duplicate); Yelp, MapQuest and Thumbtack show other ZIPs; not on Angi, BBB, Nextdoor, Yellow Pages; 6 pages read, 6 blocked. Bank cleaned up (profile sites national, shorteners / data files skipped) |
| 2026-12-21 14:56 | Phase 5 step 4 — must-have list per area + niche from the bank (sites 2+ competitors use) + lead page citations card v2 (listed / page-checked / wrong NAP / duplicates / missing must-haves) + 'Deep citation check' button | Done — lead page Citations card (screenshot checked on A&E NYC Plumbing), must-haves from the bank, Deep citation check button; social profiles no longer page-checked (X gave a false 'removed?') |
| 2026-12-21 14:57 | Phase 5 step 5 — local footprints per city / niche: Google searches like '"Katy" "add your business"', 'Katy chamber of commerce directory', 'best plumbers in Katy', 'site:.gov Katy plumber' → sources saved in the bank (button on the Citation Bank page) | Done — live (Katy TX plumbers, Firecrawl, 5 s): 22 local sources saved (Katy Magazine + Katy Christian Magazine plumber directories, katy.com business page, The Katy News directory, Katy Area Chamber, Zabalist …); the first try also saved competitors' homepages and people named Katy — fixed with a page-text check |
| 2026-12-21 14:59 | Phase 5 step 6 — docs (USER_GUIDE, PROGRESS, status), full test run + lint, push, report | Done — docs (USER_GUIDE 'Deep citation check + Citation Bank', PROGRESS, status); full suite 430 passed (3.8 min); no new lint issues |
| 2026-12-21 15:21 | Phase 4 (branch claude/phase-4-video-v2, built on phase-5) — video v2 demo: Loom-style 1280x720 (title → Google Maps underdog → their website with cursor, hand-drawn circles, zoom → phone / PageSpeed → free preview on a phone → soft ending), GIF thumbnail for emails; owner's voice + intro clip plug in later | Phase 4 video v2 done: Loom-style 1280x720 (title, Google Maps underdog, their site with cursor + circles, phone/speed, preview on a phone, ending), GIF + email code on the lead page, Style setting (new/old), no-ffmpeg fallback; only claims the live page confirms (Google stars picture case). Website check fix: captcha pages (LiteSpeed/Cloudflare) are read with the browser or marked 'bot check' (topplumbernyc.com 77 wrong -> 96). 436 tests pass |
| 2026-12-21 19:06 | Phase 4: tests for video v2 + the bot-check fix, docs (USER_GUIDE 4b, PROGRESS, status), full run, push | Done — 436 tests pass (4.3 min); no new lint issues |
| 2026-12-21 19:42 | Phase 7 (branch claude/phase-7-global, built on phase-4): research done (country email laws, registries, GeoNames, other tools); building step 1 countries foundation | Phase 7 step 1 done: countries foundation (GB/CA/AU/DE postal codes from GeoNames, Find page Country select, Maps gl per country, addresses, email-law guard per country on approve + send + lead page, 'no unsolicited email' note detection). Tests: tests/test_countries.py |
| 2026-12-21 19:49 | Phase 7 step 2: personal page per lead (video + Maps + problems + free design + book a call; tracking; German version) + printed letter for Germany | Phase 7 step 2 done: personal page per lead (video, Maps position, real problems, categories incl. primary check, free design, booking button; tracking of opens / video watched % / clicks; emails link to it; German page + A4 letter PDF with QR code for Germany). Live: A&E NYC Plumbing page built with all 5 sections |
| 2026-12-21 19:53 | Phase 7 step 3: night rank check (open at time of search), fake listings + category gap in video/email | Phase 7 step 3 done: night rank check (same searches at 9 pm their time, delayed job, day vs night table line + who moves up at night), category line (primary category vs top 3) + night line in emails, fake + night lines on the personal page |
| 2026-12-21 19:58 | Phase 7 step 4: owner names - German Impressum, UK Companies House, Australian ABN Lookup, review-reply signatures, BBB | Phase 7 step 4 done: owner names - review-reply signatures, UK Companies House directors (also unlocks UK email for Ltd/LLP), Australian ABN Lookup (sole trader = owner's name), BBB Business Management (US/CA), German Impressum. Keys: COMPANIES_HOUSE_API_KEY, ABN_LOOKUP_GUID (free). Registry calls tested with recorded-shape fake answers, not live (no keys in the sandbox) |
| 2026-12-21 20:02 | Phase 7 step 5: daily backup + safe update, then docs, full run, push, report | Phase 7 step 5 done: daily backup (DB + keys + settings, keep 7) + Settings -> Backups & newer versions (read-only GitHub list). Docs: USER_GUIDE 4c/4d, PROGRESS, status facts |
| 2026-12-21 20:04 | Phase 7: full test run, push, report | Phase 7 finished: 455 tests pass; live UK test (plumber, Manchester M1, 1 tile): 60 businesses, country GB, UK postcodes + +44 phones parsed, 107 s. Branch claude/phase-7-global pushed |
| 2026-12-22 03:39 | Fix the messy screen he saw on his laptop (22 Dec photo) | Done and pushed. He was told step 1 only: press Ctrl+F5 on that page (checked: a hard refresh fixes it on his current copy). New ZIP has the permanent fix. |
| 2026-12-22 03:58 | Phase 8 (22 Dec 03:53 PKT) - his test: preview page too basic, one look only; video 20 s with only name + phone view; buttons only after scrolling the whole preview. Wants: detailed pages built from what top competitor sites show, many designs, AI optional, human-like video. Branch claude/phase-8-sites-video (from phase-7). | Pages: 8 designs done (leadengine/sitebuild/), study of rivals' homepages works on real leads. Next: lead page toolbar + design picker, then the human-like video (leadengine/preview/video_v3.py). |
| 2026-12-22 04:55 | Phase 8: video v3 (leadengine/preview/video_v3.py + screens.py + media/kokoro.py) | Phase 8 finished. Video button tried like the owner does it (from the ZIP, old leads imported): page + video in under 3 minutes. Fixed on the way: missing import behind the Video button, repair job locking itself, empty review sections, van names, UK/AU words + phones, old picture shown after a remake. |
| 2026-12-22 14:09 | Phase 9 (22 Dec 14:07 PKT): full audit (website + SEO + listing) in the video, better landing pages with the competitor gap, Citation Builder (he said yes), check of the whole tool, then update his live tool (he asked for it; keep a backup branch) | Video, full check and lead page finished; directories (Yelp, BBB ...) are part of the check |
| 2026-12-23 06:41 | Phase 9: video fixes, then Citation Builder | Citation Builder with Chrome form filler |
| 2026-12-23 07:04 | Citation Builder | All 533 tests pass; the 5 new websites pass a stress test (8 kinds of businesses, 6 screen sizes) |
| 2026-12-23 07:18 | Tests and stress test of the new websites | Every page opened and every button pressed on a copy of the tool; error pages, phone layout, clock times fixed |
| 2026-12-23 07:51 | Citation Builder: UK client and the weekly re-check, live | One job of each kind run for real: a dead website held up scans (fixed); update.bat built and tested; first email now tells what the full check found |
| 2026-12-23 08:05 | Running one job of every kind for real | Demo films remade (Google map always drawn, booking said exactly as counted, email points always in the film) |
| 2026-12-23 08:32 | Full test suite, then demo films and the live update | All tests green on Windows and Linux at GitHub; update.bat, setup.bat, the voice and a whole run (check, website, film, citation plan) worked on a real Windows machine |
| 2026-12-23 08:47 | Remaking the demo films (the map in the first scene was empty) | Live tool = Phase 9. Checked with the real download: update from the old version (lead, key and own name kept, 18 pages open) and a fresh install from the ZIP; Settings says 'newest version' |
| 2026-12-23 09:36 | Full test run, then the update of the live tool with a backup branch | Done: 556 tests here, all green on Windows and Linux at GitHub |
| 2026-12-23 10:13 | Live tool updated to Phase 9 (backup branch first); last check: update and fresh install from GitHub | Done: both work, 18 pages open, lead + key + own name kept |
| 2026-12-23 10:15 | **Now:** Demo videos (3), before/after picture and update.bat sent to him | waiting for him: step 1 = put update.bat into his tool folder and double-click it, then a screenshot |
| next | After his screenshot: one lead (Video -> Short), then the Citation Builder + Chrome filler step by step; then his voice recording, face picture, favourite voice, booking link + sender email, DataForSEO yes/no | Not started |
