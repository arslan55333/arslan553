# LeadEngine

Lead intelligence for US local service businesses: find businesses by **keyword + ZIP**,
store them once, never pay for the same data twice.

> **New here? Read [USER_GUIDE.md](USER_GUIDE.md)** (simple English + Roman Urdu, step by step).
> Build history and status: `PROGRESS.md`. The original desktop tool is kept unchanged in `legacy/LeadHunterPro_v3.py`.

What it does: free Google Maps scraping over a whole ZIP (adaptive grid) → **Ads finder** (everyone paying
Google in your area + their ad landing pages) → emails (found + verified) → Website Score and **Local SEO
score** with reasons and screenshots → Google Ads / LSA detection → **Rank map** (Local-Falcon-style
Google Maps heatmap) → Opportunity Score with Hot / Warm / Cold labels → dashboard + mini CRM → preview
site + **audit report** per lead → personalised cold email drafts (drafts only unless you opt in) →
**weekly watch** that alerts you when a business starts advertising. Everything is cached so you never pay twice.

Lead finding (Round 5):
- **🎯 Lead Hunter**: county + service → one ranked call list.
- **Market Weakness Index** per town, plus "what wins the map pack here".
- **Domain Rescue**: expired / expiring / for-sale domains, with a weekly monitor.
- **Unclaimed Google listings** + an owner claim kit.
- **Fake listing hunter.**
- **Who owns page 1.**
- **New-business radar** from state registries.
- **Citation gap** vs the top 3.

For one lead (Phase 9): **full check** (website, SEO basics, Google listing, directories: 20 to 60 points with proof) → a
**whole website** as a preview (5 looks, service and town pages, booking, prices, ZIP check) → a **video with a voice** that walks
through all of it → **Citation Builder** (plan per client for US / UK / CA / AU / DE, Chrome form filler, re-check, client report).

Windows, no typing: install Python, download the ZIP, double-click **`setup.bat`** once, then
**`start.bat`** every day (see USER_GUIDE.md). A newer version later: close the tool and double-click **`update.bat`**.

## Quick start (Windows / macOS / Linux, Python 3.11+)

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate      macOS/Linux:  source .venv/bin/activate
pip install -e ".[dev]"
python -m playwright install chromium   # free browser used by the scraper
copy .env.example .env                  # macOS/Linux: cp .env.example .env
# optional: put SERPAPI_API_KEY in .env (only used to fill gaps for shortlisted leads)

python -m leadengine doctor                                     # checks Python, browser, DB, keys, config
python -m leadengine zip 75201                                  # offline ZIP facts + planned grid
python -m leadengine discover "dumpster rental" --zip 75201     # whole-ZIP scan (free)
python -m leadengine scan "septic service" --city "Dallas, TX"  # many ZIPs as one resumable job
python -m leadengine ui                                         # dashboard at http://127.0.0.1:8765
python -m leadengine emails --zip 75201                         # find + verify emails for saved leads
python -m leadengine find-email acme-roofing.com bestplumber.com  # any domains (old "Bulk Email Finder")
python -m leadengine leads --min-reviews 50
python -m leadengine export leads.csv
python -m leadengine credits
pytest
```

## How `discover` works (hybrid, cost-saving)

1. ZIP → centre + land area from bundled Census-based data (offline, no API).
2. The area is covered by a grid of map cells. Each cell is searched with a real headless
   browser (Playwright): Google Maps' own JSON responses are captured, the DOM is used as a
   fallback, images/fonts are blocked for speed, several browser contexts run in parallel.
3. A cell that is still "full" (Google caps results at ~120) is split into 4 smaller cells
   and searched again — so dense areas are not under-counted.
4. Results are merged and de-duplicated by Google place id / feature id / phone+domain.
   "Sponsored" listings are recorded (an early "runs ads" signal).
5. Shortlisted businesses (enough reviews + rating) get their place page opened for
   activity signals: newest review dates, owner reply rate, claimed status, photo count.
6. Only shortlisted leads still missing phone/website use the paid API (SerpAPI), capped
   per run. Everything is cached — repeating a run costs nothing.
7. Shortlisted websites are crawled for emails (see below).

Options: `--towns` (also search each town), `--cell-km`, `--max-depth`, `--max-cells`,
`--no-activity`, `--no-fill`, `--no-emails`, `--refresh`, `-p serpapi|google_places|osm|selenium`.

## Email finder (Phase 3)

Per website: homepage → linked contact / about / team / privacy pages (footer links too) → standard
paths only if not linked → the business's Facebook page if linked. Extraction covers mailto, visible
text, Cloudflare-protected emails, schema.org JSON-LD, data attributes, JS-assembled addresses,
HTML entities and "name [at] domain [dot] com" styles. Junk (Sentry/Wix ids, image names,
placeholders, no-reply, platform addresses) is rejected.

Every email gets a **confidence (0–100)** and a **source** ("mailto on contact page (/contact-us)").
Emails on another company's domain (usually the web designer) score low. Owner/manager names are
read from schema.org and about pages; pattern guesses (`first@`, `first.last@`, `info@`) are added
and clearly marked **guessed** (capped at 35 unless verified).

Verification levels (`[emails] verify` in config.toml): `mx` (default: syntax + domain accepts mail,
null-MX aware), `smtp` (mailbox check + catch-all detection — needs outbound port 25, so run it on a
VPS), or `reacher` (your self-hosted [Reacher](https://github.com/reacherhq/check-if-email-exists)).

Benchmark v3 vs v2: `python scripts/benchmark_emails.py` (built-in sites) or
`python scripts/benchmark_emails.py --live my_sites.txt` (your real sites). Latest result:
`benchmarks/email_benchmark.md`.

## Website Score (Phase 4)

`python -m leadengine website --zip 75201` (also runs inside `discover` for shortlisted leads).
Score 0–100 (higher = more modern) from separately stored signals, each with a plain-English reason:
HTTPS/certificate expiry, real mobile rendering (Playwright phone emulation), freshness (copyright
year, sitemap lastmod, Last-Modified), outdated tech (old jQuery/WordPress, Flash, FrontPage, table
layouts, frames, pre-HTML5), Google PageSpeed mobile score + Core Web Vitals, conversion basics
(click-to-call, quote/booking form, CTA, reviews), SEO basics, and an optional AI design review of the
screenshot (`--vision`, provider in `[llm]`). Flags: `no_website`, `facebook_only`, `broken`, `parked`,
`ssl_invalid`, `builder_subdomain`, `redirects_elsewhere`. Desktop + mobile screenshots are saved in
`data/screenshots/`. Wider tech detection: `python -m leadengine update-fingerprints` downloads the
open-source webappanalyzer set (GPL-3.0, kept local).

## Google Ads detection (Phase 5)

`python -m leadengine ads --zip 75201 -k "dumpster rental"` (also inside `discover`). Combines:
1. **Live Google search** for "keyword + city" (localised with Google's `uule` location): Sponsored
   text ads and Local Services Ads (Google Guaranteed / Screened), matched to businesses by domain,
   phone or name. Free via the headless browser, or `serp_provider = "serpapi"` (1 credit per
   keyword+city). One results page is cached and shared by every business in that city.
2. **Website code** (free): Google Ads conversion/remarketing tags (`AW-...`), tags hidden inside the
   site's Google Tag Manager container, gclid handling, call tracking (CallRail, CTM, WhatConverts,
   Invoca, Marchex), Meta Pixel (reported separately as Meta ads), Microsoft Ads.
3. **Sponsored on Google Maps** (seen during discovery) and, optionally, the **Ads Transparency
   Center** via SerpAPI (`transparency = true`, 1 credit per business).

Result per business: `ads_status` Active / Likely / Past / None, `lsa` yes/no, confidence and evidence.

## Opportunity Score (Phase 6)

`python -m leadengine score` (runs automatically after `discover`). 0–100 from reputation (rating +
reviews), activity (review recency/velocity, owner replies), ads (Active/Likely/Past/LSA), website
weakness (low score, no site, Facebook-only, broken/parked) and reachability (verified email, phone).
Weights and thresholds live in `[opportunity]` in config.toml. Labels: **Hot / Warm / Cold / Skip**
(Skip = closed, already contacted, low rating, modern site, or no way to contact), each with a one-line
reason. Filters: `python -m leadengine leads --label hot --ads active --max-site-score 40 --email verified`.
Which ZIPs next: `python -m leadengine zips --near 75201 --radius-km 30 -k "dumpster rental"`.

## Dashboard & mini CRM (Phase 7)

`python -m leadengine ui` opens a local web dashboard (http://127.0.0.1:8765):
start scans (keyword + many ZIPs + options) that run in the background with a live log, browse and
filter leads (label, ads, website score, rating, reviews, verified email, search), open a lead to see
ads evidence, website weaknesses with desktop + phone screenshots, emails with confidence/source, and
move it through **New → Preview Built → Emailed → Replied → Won / Lost** with notes. The same business is
never marked Emailed twice (also across duplicate records sharing a domain, email or phone).
Export CSV / Excel from the leads page or `python -m leadengine export leads.xlsx`; Google Sheets with a
service account (`[export] google_credentials_file`, `pip install gspread`). Jobs survive crashes and
resume where they stopped; `python -m leadengine worker` runs the queue without the UI.

![Leads](docs/img/dashboard-leads.jpg)
![Lead detail](docs/img/dashboard-lead1.jpg)

## Preview landing pages (Phase 8)

`python -m leadengine preview 12` (or `--label hot --limit 10`, or the button on a lead page) builds a
modern, fast, mobile-first one-page site for the business: name, click-to-call, services, service area
(nearby towns from the ZIP data), hours, up to 3 real Google review quotes (4–5★, first name + initial),
FAQ, quote form and strong calls to action, in one of three styles (`clean`, `bold`, `warm`).
Copy is written by the AI provider from verified facts only (a filter also removes unverifiable claims
such as years in business, licences, awards, prices, guarantees), or by safe templates (`--no-ai`).

Every preview is clearly a concept: a banner "Website redesign preview prepared for <Business> by <your
brand>", a footer disclaimer, `noindex, nofollow` (meta, `X-Robots-Tag` header, robots.txt), and a demo
form that sends nothing. No Google Maps photos are used. Desktop + phone screenshots are saved for the
outreach email. Publish with `--deploy` to Netlify (`NETLIFY_TOKEN`) or Cloudflare Pages (wrangler),
optionally as `business-slug.previews.yourdomain.com` (`[preview] base_domain`, wildcard DNS).
Set your brand in `[preview]` in config.toml.

![Preview](docs/img/preview-bold.jpg)

## Outreach drafts (Phase 9) - drafts only

`python -m leadengine draft 12 --show` (or `--label hot`, or "Write email drafts" on a lead page) writes
three first-email angles per lead plus a 3-step follow-up sequence (day 3 / 7 / 14):

* **short** - one real problem + the preview + a soft question
* **detailed** - up to 3 measured problems as a list, the Google Ads angle (if they run ads), the preview
* **competitor** - a stronger competitor from the same Maps search (better site / ads / LSA; unnamed unless
  `name_competitors = true`), and their own review lead if they have more reviews

Everything comes from what LeadEngine measured (Website Score reasons translated into plain English,
PageSpeed, ads evidence, reviews, preview link or attached preview screenshot). The AI (`[llm]`) only sees
those facts; a filter drops invented numbers/percentages/guarantees/rankings, foreign links and model
sign-offs, and fake "Re:" subjects. Without an AI key, good template drafts are used (`--no-ai`).
Your signature and a **CAN-SPAM footer** (your postal address + an unsubscribe line) are added by code.

Getting drafts out (nothing is sent):
* `outreach export drafts.csv` - mail-merge CSV for Instantly / Smartlead / lemlist / GMass
  (columns for each follow-up), or `outreach export eml/` - `.eml` files that open as drafts
* `outreach push --imap` - saves them into your mailbox's Drafts folder (Gmail/Outlook app password)
* `outreach push --webhook` - POSTs JSON to n8n / Make / Zapier (`OUTREACH_WEBHOOK_URL`)

**Optional sending (off by default).** Only if you set `[outreach.sending] enabled = true`, fill in
`sender_email` (use a separate outreach domain; `allowed_from_domains` locks it), `physical_address`,
`smtp_host` and the mailbox login in `.env`, **and approve each email yourself**
(`outreach approve 12 --angle short` or the "Approve this one" button). `outreach send` / the Outbox
page then sends approved emails throttled (`max_per_day`, `min_delay_seconds` + jitter), with a
`List-Unsubscribe` header, and refuses leads already contacted (never-contact-twice), on the
do-not-contact list, or with invalid emails. Follow-ups go out in the same thread only while the lead
is still "Emailed". `outreach replies` reads your inbox: replies stop the sequence, "unsubscribe" adds
the address to the do-not-contact list, bounces mark the email invalid.

![Drafts](docs/img/outreach-drafts.jpg)

## Ads finder — who is paying Google right now

Dashboard → **Ads finder** (or `python -m leadengine sweep "dumpster rental" --city "New York, NY"`).
For each place it searches several real phrases (the keyword, "near me", "emergency …", Google's own
autocomplete ideas) from that location, with pauses so Google doesn't block you, and collects every
**search ad, Local Services Ad and sponsored map listing**. Each advertiser is merged across searches
("seen in 9 of 14 searches"), matched to businesses you already have (domain / phone / name) or added.
Then the **page each ad sends people to** is audited: homepage instead of a landing page, headline that
doesn't match the ad, no tap-to-call, no form, not built for phones, slow PageSpeed, no HTTPS, no trust
signals → a 0–100 landing score with plain-English reasons and screenshots. Advertisers also get a
website score, local SEO score and emails. A Google check that fails (captcha / offline) is shown as
"check failed", never as "no ads".

![Ads finder](docs/img/ads-finder.jpg)

## Rank map — where a business shows up on Google Maps

Dashboard → **Rank map** (or "Rank map around this business" on a lead, or `rankgrid "septic service"
--zip 75201`). Searches Google Maps from every point of a 5×5 / 7×7 / 9×9 grid and records every
business's position at every point: top-3 share ("share of local voice"), average position, and a
coloured heatmap over an OpenStreetMap background. One run ranks every business in the area — like paid
geo-grid tools, free.

![Rank map](docs/img/rank-map.jpg)

## Local SEO score

On-page (city + service in title/H1, LocalBusiness schema, phone matches the Google listing, service
pages, area pages, map link, reviews, content depth, noindex, sitemap) + Google profile (claimed, photos,
reviews vs the businesses ranking above, review velocity, owner replies, categories, hours) + optional
authority (free `OPENPAGERANK_API_KEY`). Runs in scans, deep checks and the Ads finder.

## Audit report

On a lead: **Build audit report** → one branded, printable page (Print → Save as PDF) with score cards,
the biggest problems, the rank heatmap, ads evidence + landing page issues, website screenshots, local
SEO fixes, a competitor table and your preview concept. Optionally published (Netlify / Cloudflare) —
email drafts then include the link. Facts only, noindex, with a "not affiliated with Google" note.

![Audit report](docs/img/audit-report.jpg)

## Settings page (keys, proxies, options in the dashboard)

**⚙ Settings** in the dashboard:
- **API keys**: SerpAPI, Google Places, PageSpeed, Firecrawl, Claude / Gemini / Groq, Open PageRank, Netlify,
  outreach mailbox, alert webhook.
  - Each key has a free **Test** call.
  - Keys are saved to `.env` only (chmod 600, never committed) and shown masked.
- **Proxies**: one per line, each tested against Google.
- **Options**: brand, sender, postal address, default source, ads-check mode, Firecrawl mode, AI provider.
  - Saved to `data/settings.json`, layered over `config.toml`.

Changes apply immediately, without a restart. The scan form greys out sources whose key is missing.

## Firecrawl (optional)

`FIRECRAWL_API_KEY` plus `[firecrawl] mode`:

| Mode | What it does |
|---|---|
| `off` | Firecrawl is never called. |
| `fallback` | Reads a page through Firecrawl only when the normal fetch is blocked (401/403/429/503) or returns an empty JavaScript shell. Used by the email crawler, Website Score, ad landing audit and SEO audit. |
| `smart` (default) | `fallback`, plus `/map`: the full page list of the site and of the top 3 competitors. This gives real service / town / blog page counts and a "pages vs competitors" table in the lead page and audit report. |
| `full` | `smart`, plus AI JSON extraction of services, areas served, owner, founded year, license, offers and online booking. Stored as the `site_info` enrichment; fills the owner name. |

`max_per_run` caps credits per run. A 401, 402, 403 or 410 from Firecrawl switches it off for the rest of the run.
Every call is recorded in **Credits** as provider `firecrawl`, with the credits Firecrawl reports (`creditsUsed`).

Firecrawl API v2 (`https://api.firecrawl.dev/v2`) is used; v1 was retired in December 2026 and answers HTTP 410.
v2 differences handled here: JSON extraction is a format object `{"type": "json", "schema", "prompt"}`, search
results are in `data.web`, `/map` links are `{"url", "title", "description"}` objects, and `/team/credit-usage` uses
camelCase (`remainingCredits`). The Settings **Test** button calls `/v2/team/credit-usage`.

Without Firecrawl, a site that blocks bots is flagged `blocks_bots`, which is neutral, instead of `broken`.

## My targets

The leads filter `?targets=1` (dashboard card **🎯 My targets**) shows businesses that:
- run Google Ads (Active / Likely or LSA);
- have no real website, or a website, landing page or local SEO score under 50;
- are not national chains (`leadengine/data/chains.txt`, plus domains seen in 3 or more cities).

## Area explorer

**Areas** page: State → County → Town/City → ZIP for the whole US.
- Each row shows: population, Census median household income and home value (ACS 2023, bundled for 92% of ZIPs),
  a $–$$$$ wealth label, scan coverage for a keyword (% of ZIPs, days ago, businesses, targets), and villages /
  neighbourhoods inside a town (OpenStreetMap).
- Tick towns, then **Scan selected** opens New scan pre-filled.

## Premium audits on the lead page (★ Full audit)

| Audit | What | Source / cost |
|---|---|---|
| Reviews | Histogram, negative count / share, unanswered negatives with a suggested reply, reply rate, reviews/month, days since last, complaint themes, Google topics, 0–100 score | Free browser; SerpAPI `google_maps_reviews` fallback (2 credits, `[reviews] serpapi_max`) |
| Money insights | Ad-budget waste (conversion tracking, homepage landing, tap-to-call, form, speed, mobile, no site); work lost to competitors (searches × map-pack CTR × call/close rates × job value); gap to the top 3 incl. Google categories | Stored data only; `data/niches.csv` |
| Citations / NAP | Directory coverage (Yelp, BBB, Facebook, Yellow Pages, Angi, Nextdoor, MapQuest …), listings with a different phone / ZIP / street | 2 web searches: Firecrawl search or SerpAPI |
| Full site audit | Every page: broken, slow, titles, meta, H1, thin, noindex, canonical, alt, schema; JavaScript sites rendered; content gap vs the 3 competitors (service + town pages) | Firecrawl `/map` (or sitemap); pages fetched free |
| Website facts | Services, areas, owner, founded, license, offers | Firecrawl JSON extraction |
| Ads by name | Ads Transparency Center (free JSON endpoint) by domain, or by business **name** when there's no website | Free |
| Agency detector | Footer credits + agency platform fingerprints; DIY builders told apart | Free |
| Rank history | Every rank-map run, with changes; weekly rank watch with alerts on 10+ point moves | Free browser |

Findings flow into:
- the audit report (new sections: costs, reviews, listings, page-by-page);
- the email drafts (lost calls, unanswered reviews, wrong directory details).

Dashboard cards **🎯 My targets** and **🆕 New businesses** (few reviews + no / young website).

## Pro landing page

`[preview] style = "pro"` (the default) builds a premium one-page site:
- sticky call header and a hero with the keyword and town;
- a quote form above the fold;
- trust strip, services, offers, how-it-works, reviews, service-area chips with a map, hours, FAQ;
- a closing call band and a sticky mobile call bar;
- LocalBusiness + FAQPage JSON-LD.

It uses the business's own services, areas, year, license and offers (Firecrawl site facts) and its best reviews.
A **What's improved?** panel compares it with the current site (score, mobile speed, missing call button / form /
reviews) and shows a thumbnail of the current homepage.

## Weekly watch & alerts

Dashboard → **Alerts**: save a keyword + places; every N days the Ads finder runs again and every
business that **starts** advertising becomes an alert (also POSTed to `ALERT_WEBHOOK_URL` for
n8n / Make / Zapier / Slack). Runs by itself while the dashboard is open; `schedule.bat` adds a daily
Windows task (`monitor.bat`). CLI: `watch add`, `watch list`, `monitor`, `alerts`.

## Smarter scans

* The scan page suggests keywords like the Google Maps search bar (your past keywords, niches, Google
  autocomplete) and places (ZIPs, cities, neighbourhoods); a ZIP shows the **towns and neighbourhoods in
  and around it** — click to add their ZIPs.
* Dense cities: Google returns businesses from the whole area, so every qualifying business found is
  deep-checked (not only those inside your ZIP; `check_scope`, `max_checks`). Missing city/ZIP is filled
  from the map position.
* Leads show **"not checked"** (with the reason) instead of a blank; tick leads → **Deep-check selected**,
  or **Check this lead** on a lead page. Hot requires proof of ad spend (`require_ads_for_hot`).
* Dashboard cards and pipeline tiles are clickable; leads filter by CRM status.

## Big runs, backups & maintenance (Phase 10)

* `scan "keyword" --zip 75201,75204` / `--zips-file zips.txt` / `--city "Dallas, TX"` /
  `--near 75201 --radius 20` runs all ZIPs as one background job. **Ctrl+C, a crash or a captcha stop
  is safe**: finished ZIPs and even finished grid cells inside a ZIP are saved, and
  `scan --resume <job id>` continues where it stopped (`jobs` lists them). The dashboard's "New scan"
  uses the same queue.
* `doctor` checks your setup; `doctor --network` also tests internet access to the services.
* `backup` makes a safe copy of the database into `data/backups/` (keeps the last 10) - also while the
  dashboard is running. `prune` removes superseded cache versions and compacts the file.
* Speed (5,000 leads, laptop-class CPU): leads page ~0.03 s, re-score all 0.7 s, CSV export 0.4 s,
  Excel export 3 s.

## AI providers

`[llm]` in config.toml: `claude` (default, `claude-opus-5-5`, official Anthropic SDK, refusal fallback on),
`gemini`, `groq` (text only) or `ollama` (local). Keys in `.env`.

## Providers

| name | cost | notes |
|---|---|---|
| `playwright` (discovery default) | free | headless Chromium; supports proxies |
| `serpapi` (`search` default) | paid, 1 credit per 20 results | free plan 250 searches/month |
| `google_places` | paid (~$35 / 1,000 pages), 1,000 free/month | Places API (New) |
| `osm` | free | OpenStreetMap; low coverage, no ratings |
| `selenium` | free | legacy Chrome scraper from v3 |

## Proxies

Optional. Paste them on **⚙ Settings → Proxies** (or put `PROXIES=http://user:pass@host:port,...` /
`PROXY_FILE=proxies.txt` in `.env`)
(residential proxies recommended for big runs). Each browser context gets the next healthy
proxy; failing or captcha'd proxies are benched automatically. `python -m leadengine proxies --check`.

Settings (grid, cache days, retries, concurrency, prices) are in `config.toml`. Secrets only in `.env`.

ZIP data: [Ready APIs curated-us-zips](https://github.com/ReadyAPIs-com/curated-us-zips)
(CC BY 4.0, from U.S. Census Bureau, USPS, SimpleMaps) + U.S. Census ZCTA Gazetteer.
