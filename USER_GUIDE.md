# LeadEngine — User Guide (simple English + Roman Urdu)

This guide takes you from a fresh PC to sending your first (approved) cold email.
Har step ke neeche Roman Urdu mein short explanation bhi hai.

---

## 0. Newest (23 Dec 2026): full check, full website, long video, Citation Builder

| # | Where | Do this | You should see |
|---|---|---|---|
| 1 | My leads → open a lead | **Full check → Start** (about 1 minute) | A card “Full check”: how many things were looked at, how many need work, the five biggest, and all of them in groups (Google listing, other places on the web, SEO basics, website, phone, speed, under the hood). Every point says what was found, why it matters and how to fix it |
| 2 | Same page | **Website design → Make it** (about 30 seconds) | A whole website: home page, a page for every service, a page for the towns around. Booking box, usual prices (US), “Do you come to me?”, reviews |
| 3 | Same page | **Website design → Choose design** | 13 designs with pictures. The first five are the new full websites |
| 4 | Same page | **Video → Long** (first time 8 to 12 minutes on a laptop, the check and the website are made first) | A 2 to 3 minute video with a voice: Google Maps, the listing, Yelp / Facebook / BBB, their website with circles on every problem, the whole list, then the new website |
| 5 | Same page | **Video → Short** | About 90 seconds, for cold emails |
| 6 | Same page | **Open** next to the video | The page the owner gets: video with chapters, the whole list under it, how to fix each point |
| 7 | Left menu → **📇 Citation Builder** | Type a lead's name, press **Start** | A plan: where they are listed, where not, what is wrong there, in the order of importance |
| 8 | Chrome | Install the form filler (section 2f) and open one directory from the plan | The form is filled in green; what is left for you is orange |
| 9 | Citation Builder → the client | **Report for the client** | A clean page (print it as PDF) and a CSV |

> **Urdu:** Pehle ek hi lead par sab try karein (full check, website, video), phir Citation Builder ek client par.
> Naya version aaye to sirf `update.bat` par double-click karein.

---

## 0b. Round 6: Simple mode + older tools, how to test

### Test checklist (har step ke baad screenshot bhej dein)

| # | Where | Do this | You should see |
|---|---|---|---|
| 1 | Top menu | Open the dashboard | 4 tabs: **Find leads · My leads · Emails · Settings** + **More tools ▾** |
| 2 | Find leads | Service `plumber`, Where `Dallas, TX`, How deep: Quick → **Find leads** | Under “Where” a green line with the ZIPs; then a progress card that counts businesses |
| 3 | Find leads | Try `Dallas County, TX`, `TX`, `near 75201 10 mi`, `75201 75204` | Each shows how many ZIPs it will search (biggest first) |
| 4 | My leads | Open after the search | Cards with a picture, a colour label (🔥 Contact now / 👍 Good lead), tags like “Runs Google Ads”, “Website 31/100” |
| 5 | My leads | Press **Skip** (pick a reason) and **Maybe** on two cards | They leave “Best leads” and show under “Skipped / lost” and “Maybe later” |
| 6 | A lead | Open a 🔥 card | 3 pictures: ① their Google ad → ② their website → ③ your free design; “seen in X of Y Google checks” |
| 7 | A lead | Press **Contact now** | “Working on it…” then the email appears: no link, it asks “Want me to send you the link?” |
| 8 | A lead | Press **Video → Make it** | See section 4b |
| 9 | Settings → **Manage mailboxes** | Add 1 mailbox (Google Workspace: use an *App password*), press **Test** | “sending works” + “reading replies works” (Test sends no email) |
| 10 | Settings | Fill **Postal address**, **Main sending email**, **Your name** → Save | Emails page no longer shows those problems |
| 11 | Emails | Tick “I'm ready…” → **Turn sending on** (only when you really want to send) | “Sending is ON”, limit per mailbox shown (starts ~10/day, goes up daily) |
| 12 | A lead | **Approve this email** → Emails → tick → **Send now** | It moves to “Sent”. Reply to it from another inbox with “yes please” |
| 13 | Emails | **Check for replies now** | The reply shows as “Interested 🎉” with a ready answer (preview link inside). **Send this answer** |
| 14 | My leads | — | “Do this now” box: the reply, and “opened your preview” when someone opens it |
| 15 | Settings → Keys | Add **MAILWIZZ_API_URL** + **MAILWIZZ_API_KEY** → Test | “connected” |
| 16 | Emails → MailWizz | **1. Send leads to MailWizz** | In MailWizz: a new list (single opt-in) with the leads + their personal text in fields |
| 17 | Emails → MailWizz | **2. Create the campaign** | A campaign in MailWizz scheduled ~60 min later (check it there first) |
| 18 | More tools → Signals | **Look for new signals** | Reasons to call: started ads, ad page weak, domain expiring, site down, bad reviews |
| 19 | More tools → Owner finder | Upload a Florida DBPR licensee file (or any CSV with name + ZIP) | “Owners found” list; emails then start “Hi John,” |
| 20 | More tools → Accuracy check | Free, 10 leads → Start | Per-field % (phone, website, rating…) and what was different |
| 21 | More tools → Keyword numbers | Upload a Keyword Planner CSV | Lead page shows “💰 Money on the table” (with a Rank map for that lead) |
| 22 | A lead | **🏆 Won** → More tools → Client reports → Build | A clean monthly page for the client (link to send) |
| 23 | Settings | Team mode → On → Save | Login page: first login creates the admin. Team page: add people, give leads; Call list with a script |
| 24 | Settings → **Bring over** | Paste the OLD LeadEngine folder path → Check → Bring over | Your old keys (nothing overwritten) and, if you tick it, your old leads with their pictures |
| 25 | Settings → **Video settings** | Upload a 5-10 s clip of you saying hello; turn the voice on | Next “Make a video audit” starts with your clip, then “Hi Mike - I made this quick video…”, the voice reads the captions |
| 26 | Jobs → open a finished search | Look at the last log line | “Time per step: …” shows which step took the longest - send it if a search feels slow |

**If something looks wrong:** take a screenshot of the page (and of More tools → Jobs → the job) and send it.

### Previews on your own server (Contabo) — safe for MailWizz
1. DNS: add an `A` record `previews.aunseo.com` → your server IP.
2. On the server: `sudo mkdir -p /var/www/previews && sudo chown $USER /var/www/previews`
3. Add a **new** nginx file (do not touch the MailWizz/n8n files) `/etc/nginx/sites-available/previews`:
```
server {
    listen 80;
    server_name previews.aunseo.com;
    root /var/www/previews;
    index index.html;
    add_header X-Robots-Tag "noindex, nofollow" always;
    location / { try_files $uri $uri/ =404; }
}
```
   then `sudo ln -s /etc/nginx/sites-available/previews /etc/nginx/sites-enabled/ && sudo nginx -t && sudo systemctl reload nginx`
   (`nginx -t` must say *ok* before reload). HTTPS: `sudo certbot --nginx -d previews.aunseo.com`.
4. In `.env`: `VPS_TARGET=youruser@your-server-ip:/var/www/previews` and `VPS_PUBLIC_URL=https://previews.aunseo.com`
   (needs SSH key login from this PC). Settings → Publish previews to → **My own server**.
*Agar server par nginx ki jagah Apache ya kuch aur hai to pehle screenshot bhejein — main us hisaab se bataunga.*

---

## 1. One-time setup (sirf pehli dafa) — Windows, no typing needed

1. **Install Python**: go to python.org → Downloads → Python 3.12 → run it →
   **tick "Add Python to PATH"** at the bottom → Install Now.
2. **Download LeadEngine**: github.com/arslan55333/arslan553 → green **Code** button → **Download ZIP**.
   Right-click the ZIP → **Extract All** → choose `C:\LeadEngine`.
3. Open the `C:\LeadEngine\...` folder and **double-click `setup.bat`**. Wait 5–10 minutes.
   At the end it shows a check list (OK / tip / FIX).
4. **Every day**: double-click **`start.bat`** → the dashboard opens in your browser.
   Keep the black window open while you work; close it when you're done. When you close it in the middle of a job,
   the job goes on by itself about two minutes after the next start. A job that stopped has a **Run again** button.
5. Weekly: double-click **`backup.bat`**.

> **Urdu:** Sirf 2 files yaad rakhni hain: pehli dafa `setup.bat`, roz `start.bat`.
> Agar Windows "Windows protected your PC" dikhaye to **More info → Run anyway** dabao (ye aap ki apni file hai).
> Kaali window mein koi error aaye to uska text copy kar ke Claude ko bhej do.

Manual way (Mac/Linux or if you prefer typing):
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m playwright install chromium
cp .env.example .env               # Windows: copy .env.example .env
python -m leadengine doctor
python -m leadengine ui
```

**A new version later:** close LeadEngine (the black window) → open its folder → double-click **update.bat** → start it again.
It saves a backup, downloads the newest version and keeps your leads, keys and settings. If something goes wrong, the old
version comes back by itself. To go back later: `update.bat --undo` in a terminal. **Settings → Backups & newer versions** tells you when there is a newer one.

> **Urdu:** Ab har dafa naya ZIP aur naya folder banane ki zaroorat nahi. Tool band karein, `update.bat` par double-click, phir `start.bat`.

*(The old way still works: new ZIP into a new folder → `setup.bat` → Settings → **Bring over**.)*

### Keys and options: the ⚙ Settings page (no file editing)
Nothing is required to start: the scraper is free. When you need a key, open the dashboard and click
**⚙ Settings** (top right). Paste the key and click **Save**. Then click **Test** next to it; the test call is
always free. Each key also has a "get a key" link.

| Key | What it unlocks | Cost |
|---|---|---|
| Google PageSpeed | real mobile speed score for websites and ad landing pages | **free**: without a key Google blocks most checks |
| Firecrawl | reads protected / JavaScript-only websites, lists every page of a site, AI site facts (see 3c) | free plan, then paid |
| SerpAPI | Google results without captchas; used only as the captcha fallback for ad checks | 250 free / month |
| Google Places API (New) | official business data source | paid after the free credit |
| Claude / Gemini / Groq | AI-written email drafts and preview copy | pay per use (Gemini / Groq have free tiers) |
| Open PageRank | domain authority in the Local SEO score | free |
| Netlify | publish previews and reports as links | free plan |
| Outreach mailbox | save drafts to your mailbox, reply checks, opt-in sending | free |

The same page also has:
- **Proxies**: one per line, with a **Test** button. Each proxy shows ✓ or ✗ for Google.
- **Options**:
  - your agency name, email and postal address;
  - the default scan source;
  - the Google Ads check mode (**Auto** = the free browser, SerpAPI only when Google shows a captcha, and at most
    *N* SerpAPI credits per run);
  - the Firecrawl mode;
  - the AI provider.

> **Urdu:** Ab `.env` file kholne ki zarurat nahi. Sab kuch dashboard ke **⚙ Settings** page par hai. Key paste
> karo, Save karo, phir Test dabao: "key works" aa jaye to theek hai. Keys sirf aap ke PC par `.env` mein save
> hoti hain, GitHub par kabhi nahi jaati. Agar kisi key ka source scan mein grey ho, to wo key Settings mein
> add karni hai.

### Your details
On **⚙ Settings → Options**, fill in:
- your agency name, website and email;
- your name;
- your postal address (**required by US law before emailing**);
- one line about your offer.

(Advanced: the same values live in `config.toml`. What you save on the Settings page wins.)

---

## 2. Find leads (leads dhoondna)

**One ZIP:**
```bash
python -m leadengine discover "septic service" --zip 75201
```
**A whole city or many ZIPs (recommended):**
```bash
python -m leadengine scan "septic service" --city "Dallas, TX"
python -m leadengine scan "roofing" --near 75201 --radius 20
python -m leadengine scan "plumber" --zip 75201,75204,75206
```

What happens automatically: free Google Maps scan of the whole ZIP → saves every business → for the good
ones (20+ reviews, 4.0+ stars): emails, Website Score, Google Ads check → Hot / Warm / Cold labels.

> **Urdu:** `scan` beech mein band ho jaye (Ctrl+C, light chali gayi, captcha) to koi masla nahi.
> Jitna kaam ho chuka hai wo save hai. Dobara chalao: `python -m leadengine scan --resume 1`
> (job number `python -m leadengine jobs` se milega). Same search dobara chalao to cache se aata hai, free.

Which ZIPs are worth it? `python -m leadengine zips --state TX --keyword "septic service"` ranks ZIPs by
population/income and marks what you already scanned.

### Area picker + 💰 money score (Find page, Phase 1)

Type an area on **Find leads** and a card opens under it (no key, no internet needed — Census data is inside the tool):

- **One ZIP** (e.g. `77493`): people, homes, % owner-occupied, % detached houses, % built before 1980, income
  and the **💰 money score**. Below it:
  - **Also search these places by name** — the cities / towns that cover this ZIP (with how much of the ZIP each
    covers). Tick one and the tool also searches Google Maps for “plumber Katy, TX”, not only the map of the ZIP.
    **Show neighborhoods** loads neighborhoods from OpenStreetMap (free) as more tick boxes.
  - **Add nearby ZIP codes** — each with its distance, people and money score. Ticked ZIPs are searched after yours.
- **A city / county / state**: a table of the ZIPs with their money score, and **Search order**:
  *Biggest towns first* or *Best money score first* (big areas keep the best ZIPs when they are cut to “Max ZIP codes”).

**Money score (0–100)** = how good an area is for home services (plumber, roofer, HVAC, lawn care…). It mixes 5
Census numbers, each compared with all US homes: owners (they pay for repairs, renters call the landlord) 25%,
detached houses 20%, homes built before 1980 (old pipes, roofs, wiring) 25%, income 15%, home value 15%.
80+ Excellent · 60+ Good · 40+ Fair · below 40 Low. Change the weights in `config.toml` → `[area_money]`
(e.g. for dentists put `old_homes = 0`).

> **Urdu:** Ek ZIP likhen to neeche us ke towns aur aas paas ke ZIP tick box ke saath aa jate hain. Jo town tick
> karenge, tool us naam se bhi Google Maps par search karega (live test: 77493 mein “plumber Katy, TX” se 65 naye
> businesses mile). Hara 💰 number = zyada ghar walay apne ghar ke maalik + purane ghar = zyada kaam.

Command line: `python -m leadengine discover "plumber" --zip 77493 --place "Katy, TX"` (repeat `--place` for more).

---

## 2b. Your best leads: Ads finder (sab se behtar tareeqa)

Your target is businesses that **pay for Google Ads but have a weak website**. The fastest way to find them:

1. Dashboard → **Ads finder**.
2. Keyword: e.g. `dumpster rental`. Places: one per line, e.g. `New York, NY` and `Jersey City, NJ`.
3. Click **Find advertisers** and wait. It does many Google searches with pauses, so it takes a few minutes.
4. The result list shows:
   - every business paying Google: search ads, Local Services Ads and map ads;
   - how often they showed up;
   - their **landing page score**: the page their ad sends people to. A low score is an easy sell;
   - website score and label.

> **Urdu:** Ye tool khud Google par "dumpster rental", "dumpster rental near me", "emergency …" jaisi
> kai searches har area se karta hai. Jo bhi ad chala raha hai (paisa de raha hai) wo list mein aata hai.
> Phir dekhta hai ke ad jis page par bhejta hai wo kitna kharab hai: call button nahi, form nahi,
> phone par theek nahi khulta, slow hai. Yahi aap ke sab se ache clients hain.
> Agar Google captcha dikhaye to tool ruk jata hai aur "check failed" likhta hai, "no ads" nahi.

## 2c. Rank map: Google Maps par kahan dikhta hai

On a lead page click **Rank map around this business**, or go to **Rank map** and enter a keyword + ZIP.

The tool searches Google Maps from 49 spots (7×7) around the area and draws a map:
- green = the business is in the top 3 there;
- red = it is not in the top 20.

You also get a list of **who owns the area** (share of top-3 spots).

> **Urdu:** Ye wahi cheez hai jiske liye log Local Falcon jaise tools ko har mahine paise dete hain.
> Client ko ye map dikhao: "aap sirf 5 jagah top 3 mein ho, competitor 40 jagah". Ye bohat convincing hota hai.

### 📍 Rank Matrix + Underdog (lead page, Phase 3)

On **My leads → open a lead → Rank Matrix → Run** (free, about 2 minutes, your own browser):
- **Rows** = 5 keywords (the service, “emergency …”, “… company”, “best …”, “… service” — you can type your own,
  separated by commas). **Columns** = their own location, their ZIP centre and the biggest nearby towns / ZIPs
  inside their service area (3× the ZIP size, 3–12 km; same state first).
- Each cell = their position on Google Maps when someone searches from there: green #1–3 (the map pack people
  see), amber #4–10, red #11–20, — = not in the top 20. One line sums it up: “Top 3 in 11 of 25 searches …”.
- **Underdogs** = competitors in the top 3 where this lead is not, with **fewer reviews or a lower rating**
  (and not just because they are much closer to the searcher). For each one: where it beats them and **what it
  has** that we can see: main category, distance, new reviews in 90 days, photos, the service in its name, a
  website, a claimed listing, owner replies, “it beats you even right next to your own shop”.
- The result feeds the **Local SEO** offer (hot when they are top 3 in under 34 % of the searches with smaller
  competitors above them), the **competitor email** (“When I searched "plumber" in New York 10002 on Google Maps,
  X came up #1 with 33 reviews — you have 145 and showed up #5.”) and the **video** title card.

> **Urdu:** Ye sab se strong pitch hai: “aap ke 145 reviews hain, phir bhi 33 reviews wala aap se upar hai”.
> Lead page par Rank Matrix chalao, phir competitor wali email bhejo. Settings: `config.toml` → `[rank]` (matrix_…).

## 2d. Area explorer: State → County → Town → ZIP (kuch miss na ho)

Open the dashboard and click **Areas**.

1. Pick a **State** (e.g. New York). Every county is listed with:
   - how many towns and ZIPs it has;
   - how many people live there;
   - the median household income and a wealth label (**$ … $$$$**);
   - how much you already scanned for your keyword (a progress bar);
   - how many 🎯 targets it gave you.
2. Click a **county** (e.g. Nassau). Every town and city in it is listed with:
   - its ZIP codes;
   - income, home value and wealth;
   - "scanned N days ago" or "not yet".
3. **villages ▸** opens the villages and neighbourhoods inside that town (from OpenStreetMap). You can tick them too.
4. Tick towns, or use **Select: not scanned / $$$ and up**, type the keyword and click **Scan selected →**.
   The New scan page opens with those ZIPs filled in.

*Example:* keyword "junk removal", NY → Nassau → sort **Wealthiest first** → tick the $$$$ towns you haven't
scanned yet (Garden City, Manhasset …) → Scan.

> **Urdu:** Bari city (New York) mein sab already rank karte hain. Areas page se county ke andar ke chhote towns aur
> villages ek ek kar ke scan karo. "Not yet" wale towns baqi hain, progress bar batata hai kitna cover ho gaya.
> $$$$ = ameer area (zyada paise wale clients). Is ke liye koi key nahi chahiye: data free hai (US Census).

## 2e. 🎯 Lead Hunter and the lead-finding tools (sab se tez tareeqa)

### Lead Hunter: one click, one call list
Open **🎯 Hunt** (top menu, or the first card on the Dashboard).

1. Pick a **State** and a **County**. The page picks the main towns for you: the biggest ZIP of each town, ranked by
   people × wealth. Tiny villages are skipped because too few people search there.
2. Type the service (e.g. **junk removal**) and click **Hunt →**.
3. The Hunter then:
   - measures each town (1 free Google Maps search per town);
   - drops fake listings and chains;
   - keeps real businesses with **10+ reviews and 4.0★+**;
   - checks their domain and website for free;
   - checks Google Ads (free browser);
   - ranks them by a **Hunt score** (0–100).
4. Tick the best ones and click **Deep check selected →**. From each lead page you can then build the preview site,
   the audit report and the email draft.

**Hunt score:** a lead only gets onto the list if there is something to sell it.

| Signal | Points |
|---|---|
| Runs Google Ads | +30 |
| No real website | +25 |
| Weak website | +18 |
| Domain expired / for sale / site down | +20 |
| Google listing unclaimed | +12 |
| 4.3★ or more with 20+ reviews | +10 |
| Easy market | up to +10 |

A business with a good website, no ads and a healthy domain is dropped ("nothing to pitch").

*Example (real test, dumpster rental, Corona + Jackson Heights, Queens):* 7 real businesses checked, 4 leads.
- **#1 S & M Prompt Rubbish Removal (73):** runs Google Ads, no website, 5.0★ (22), easy market.
- **#2 Capital Industries (59):** runs Ads, no website.

**Key:** none. SerpAPI is used only if Google shows a captcha during the ads check (capped per run).

> **Urdu:** County chuno, service likho, Hunt dabao. 10–20 minute mein aik list milti hai: asli businesses jin ke
> reviews achay hain, jo Google Ads par paisa laga rahe hain lekin website nahi ya kamzor hai. Upar wale ko pehle call karo.

### 📈 Markets: where is it easy to rank?
For every measured town it shows a **Market Weakness Index (0–100)**:

| Label | Score | Meaning |
|---|---|---|
| **easy** | 60+ | a client can reach the top 3 soon |
| **medium** | 35+ | |
| **hard** | below 35 | |

It is built from:
- how many reviews the top 3 have;
- how many of the top 5 are fake;
- how many of the top 10 have no or a weak website;
- how many advertise.

It also shows searches per month and what the #1 spot is worth.

*Example:* Corona (11368) dumpster rental = **easy**, Queens junk removal = **hard**.

**"What wins the map pack here"** compares the listings of your own searches and tells you which signals go with a
better position in that market. Examples:
- for junk removal: the keyword in the name / category, and reviews;
- for dumpster rental: distance first.

Measure towns from **Areas** (tick towns → **Measure markets**) or let the Hunter do it. **Key:** none.

### 🚑 Rescue: dying domains and unclaimed listings
- **Domain check** (free, RDAP):
  - expired but the owner can still renew (with the date);
  - redemption / pending delete;
  - taken by a domain seller;
  - expiring soon;
  - site down.

  Pitch: *"your domain expired on …, you can still renew it until …, your Google listing sends customers to a dead page"*.
- **Unclaimed Google listing:** the claim kit is a step-by-step page **for the owner** (Google → "Own this
  business?" → verify).
- **Rescue score** ranks them. **Weekly domain monitor** alerts you when a lead's domain starts to expire.

> **Rule:** this is to help the real owner get it back. Never register a business's domain for yourself and never
> claim someone else's listing.

**Keys:**
- none for the domain check;
- Porkbun API key + secret (free) only to see if a dropped domain is available;
- SerpAPI (1 credit) only as a fallback for the Google listing check, max 20 per run.

### ⚠ Fake listing check
Every listing gets a spam score from these signs:
- cheap domain (.us, .xyz …) or a free builder site;
- the name doesn't match the domain;
- a keyword-stuffed name;
- no reviews, or a sudden burst of reviews;
- a phone or website shared with other listings;
- the same site template across many listings.

Fake listings are marked **Skip** (hide them with "hide fakes" on Leads). They also show in the pitch: *"3 of the 5
businesses above you look like fake listings — they can be reported."*

*Example:* NYC dumpster rental: Stratum Lab, Cascade Cool and Luminary Works scored 100 (fake).

**Key:** none.

### 🥇 Who owns page 1
The ads check also reads Google's first page:
- ads;
- Local Services Ads;
- the map pack;
- organic results.

It groups them by business. The pitch sentence reads like: *"on Google's first page for 'junk removal Corona NY',
<competitor> holds 3 spots (ads + the map pack + the normal results) — you don't show up at all"*.

**Key:** none (SerpAPI only on captcha).

### 🆕 Radar: companies that registered with the state this month
Open **Radar**, type the service, pick states and click Fetch. It shows new companies before they have a website or a
Google listing. **Find online** looks for their website and phone; **Add to leads** makes them normal leads.

States: New York, Colorado, Oregon, Connecticut (free state open data).

*Example:* 126 junk / hauling companies registered in NY in 30 days. Tonys Junk Removal had no website.

**Key:**
- none to fetch;
- "Find online" uses Firecrawl search (~2 credits per company), or SerpAPI (1 credit) without a Firecrawl key.

### Citation gap
On the lead page, Citations also checks the 3 businesses above it. It lists the sites they are on and your lead is
not.

*Example:* Flat Rate Junk Removal Queens is only on Yelp; its rivals are on Facebook, Instagram and MapQuest.

**Key:** Firecrawl or SerpAPI, as for Citations.

### 📇 Where is the business listed? (lead page → Citations)

- 4 to 5 free Google searches in the tool's own browser (**Look on every directory**: about 10). No key needed.
  When Google asks “are you a robot?”, the tool stops, tells you, and never works around it. Try again after an hour, or
  it uses your Firecrawl / SerpAPI key if you have one.
- It opens the listings it finds and compares them with Google: another phone, another address, two pages on one site.
- “Not found” is only said for a directory that was really searched.
- With **Look on every directory** it also looks where the three businesses above are listed.

**More tools → 🏦 Citation Bank:** every listing site the tool has seen, per town and trade, with CSV.
**Find local listing sites in a town** finds the chamber of commerce, “best of” lists and local magazines.

---

## 2f. 📇 Citation Builder: put a client on the directories

**What it does:** it makes a plan for one business, fills the forms for you, keeps the list of what is sent and what is
online, checks it again by itself, and makes a report for the client.
**What you do yourself:** press Send, solve the “I am not a robot” check, click the link in the confirmation mail, take the
phone call. No honest tool can do that part. Count 2 to 5 minutes per directory.

**1. Start.** Left menu → **📇 Citation Builder** → type the lead's name, or add a business by hand → **Start**. It searches
the web for a minute and shows the plan: 20 to 45 places for the country and the trade (US, UK, Canada, Australia, Germany).
The order: maps first, then the big directories, then the ones for the trade, then local ones. Each row says if it is free.

**2. Fill in the details once.** Name, phone and address exactly as on Google. Use **one mailbox per client** (for example
listings-katy@youragency.com), because all confirmation mails go there. Tick “The owner agreed” only when he did.

**3. Install the form filler in Chrome (one time, 1 minute).**
1. Chrome → type `chrome://extensions` in the address bar → Enter.
2. Top right: switch on **Developer mode**.
3. **Load unpacked** → choose the folder **browser-filler** inside the LeadEngine folder.
4. Click the puzzle icon at the top right of Chrome and pin **LeadEngine form filler**.

**4. Work through the plan.** Press **Open** on a row. The directory opens. Click the LeadEngine icon → **Fill this page**.
Green = filled, orange = you have to do it. Look it over, press the site's own Send button, then **I sent it** in the
filler. **Next site** opens the next one. The filler never presses Send, never types a password and never touches a robot check.

**5. After a few days.** The tool checks the plan again every week by itself (or press **Check again**). Rows change from
“Sent” to “Online” with the link. Something wrong on a listing (old phone, old address) goes to “Fix”.

**6. Report.** **Report for the client** → print as PDF, or CSV with links and logins (no passwords are kept).

*Every directory gets its own text about the business, built from the details you typed, so the same text is not copied 40 times.*

> **Urdu:** Tool form khud bhar deta hai, lekin Send, captcha aur email / phone verification aap ne khud karni hai. Har
> client ke liye alag email rakhein. Pehle Google, Apple, Bing, Yelp, Facebook, BBB karein, baqi baad mein.

---

## 3. Look at the leads (dashboard)

```bash
python -m leadengine ui
```
Your browser opens **http://127.0.0.1:8765**.

- **Leads**: filter by Hot/Warm, "Ads: Active", "max site score", "verified email", or search a name.
- Open a lead to see:
  - why it's Hot;
  - website problems, with desktop and phone screenshots;
  - ads proof;
  - emails, with a confidence score.
- **Export CSV / Excel** buttons give you a spreadsheet of the current filter.

> **Urdu:** Hot = sab se acha mauqa: achay reviews, kharab website, aur aksar Google Ads par paisa bhi
> laga rahe hain. Pehle Hot leads par kaam karo.

The labels mean:

| Label | Meaning (simple) |
|---|---|
| Hot | at least one of your offers fits it strongly (see “What to sell” below) → contact first |
| Warm | an offer fits, but not strongly yet (e.g. no recent reviews known) |
| Cold | every check ran and none of your offers fits (“no offer fits”), or low chance |
| Skip | closed, chain / franchise, fake listing, already contacted, or a modern site with nothing else to sell |

### What to sell: lead types by offer (Phase 2)

Every lead now gets the **offers that fit it**, each with its own rule (`config.toml` → `[offers]`):

| Offer | 🔥 Hot when | Warm when |
|---|---|---|
| 🌐 Website rebuild | weak site (under 50) or a hard problem (old WordPress / Joomla / Flash, no HTTPS, not mobile friendly, outdated design) **+ a Google review in the last 90 days** — no ads needed | the same without recent reviews, or a site under 65 that looks old / has no call button or quote form |
| 🆕 No website | no real website (none, only Facebook, or down) + 10+ reviews + a recent review + a phone | 5+ reviews |
| 📢 Ads waste | pays for Google Ads / LSA / Maps ads and the landing page or site scores under 60 (or no real website) | ads + a site that is not modern |
| 📍 Local SEO | good site but local SEO under 35 + a recent review | local SEO under 50 |
| 🔓 Unclaimed listing | Google listing not claimed + 10+ reviews + a recent review | listing not claimed |
| 🚩 Fake competitors | 3+ likely fake listings rank above them | 1+ fake listing above them |

On **My leads**, the **What to sell** chips show only the leads that fit one offer (hot ones first). Each card
shows its offers (red 🔥 = hot for that offer) and the lead page has a **What to sell them** box with the reason.

Which businesses get the deep checks (emails, website, ads) also changed:
- chains / franchises (e.g. Roto-Rooter) and listings that share one website are skipped **before** the checks;
- 20+ reviews, **or** a paid (sponsored) Maps listing, **or** 10+ reviews with no website / a review in the last 90 days;
- order: Maps advertisers → mid-size businesses with a website → no website → giants (400+ reviews) → sites
  already known to be modern.

> **Urdu:** Ab har lead par likha hota hai ke usay kya bechna hai — website, SEO, ads, unclaimed listing.
> Purani website + naye reviews = 🔥 Hot, chahe ads na chala raha ho. Live test (plumber 10001): pehle 5 checks
> Roto-Rooter aur bari companies par ja rahe thay (sab Skip), ab mid-size businesses par jate hain.
> privacy@ / legal@ jaise emails ab kabhi "best email" nahi bante.

---

**Not checked?** In the leads list, "not checked" means the tool hasn't looked yet. It does **not** mean "no".
To check those leads:
- tick the leads and click **Deep-check selected**, or
- open a lead and click **Check this lead**.

Either way you get emails, website score, Google Ads and local SEO.

**Clickable dashboard:** the cards (Hot leads, Running Google Ads, With email) and the pipeline boxes open the
matching leads.

**🎯 My targets** (dashboard card, or the tick box on the Leads page) shows exactly your niche. A target is a
business that:
- is running Google Ads (Active or Likely);
- has **no real website** (none, only Facebook, a directory page, or a down/parked site), **or** a weak website,
  ad landing page or local SEO (score under 50);
- is **not** a national chain or franchise (LoadUp, 1-800-GOT-JUNK, … see `leadengine/data/chains.txt`).

> **Urdu:** 🎯 My targets = wo log jo Google Ads par paisa laga rahe hain lekin website nahi hai ya bohat kamzor
> hai. Yehi aap ke best clients hain. Dashboard par card par click karo.

**Live results:** while a scan or ads sweep is running, its job page fills up as businesses are found. Each
row shows rating, website score, ads and landing-page score, so you don't wait for the whole run.

**Websites that block robots:** some sites (often Cloudflare) answer bots with "403 Forbidden". These are not
"down", so they get the grey flag **blocks bots** instead of becoming a fake Hot lead. With a Firecrawl key
they are read normally.

## 3b. Audit report (client ko bhejne wali report)

On a lead page click **Build audit report**. You get one good-looking page with:
- scores;
- the biggest problems;
- the map heatmap;
- the ads and landing-page problems;
- website screenshots;
- local SEO fixes;
- competitors;
- your preview concept.

Tick **Publish** to get an online link (needs `NETLIFY_TOKEN`). The email drafts will then include it.
To make a PDF: open the report → Ctrl+P → "Save as PDF".

> **Urdu:** Ye report email mein link ki tarah bhejo ya PDF bana kar attach karo. Isme sirf asli,
> measure ki hui cheezen hain. Koi jhoota claim nahi.

## 3c. Firecrawl: what it does for you

Firecrawl (firecrawl.dev) is a service that opens a website like a real browser, even when the site is
protected or built only with JavaScript. 1 credit is about 1 page. Add the key on **⚙ Settings**, then pick a mode:

| Mode | What happens | Credits |
|---|---|---|
| Off | never used | 0 |
| Only when a site can't be read | used only when our normal check is blocked (403) or the page is an empty JavaScript shell | ~1–3 per blocked site |
| **Smart (recommended)** | the above, plus a list of **every page** of the site for the Local SEO audit, and the same for the top 3 competitors | +1 per site, +3 competitors |
| Full | Smart, plus AI reads each shortlisted website: services, towns served, owner name, year founded, offers | +~5 per site |

What you get:
- **More emails and real website scores** for sites that used to show "website does not load".
  - Real test: `actioncarting.com` was wrongly marked down.
  - With Firecrawl it scored 79/100 (very old WordPress 3.7.1) and 4 real emails were found.
- **Pages vs competitors** (lead page → Local SEO, and in the audit report). For example: *"your site has 6 pages;
  the competitors above you average 85 (12 service pages)"*. This is a strong reason for a client to buy SEO pages.
- **Website facts** (lead page → **Read services / owner / years**, any mode):
  - services, areas served, owner name, years in business, license and offers;
  - use these for a personal first line in your email.
- A safety cap: one run never spends more than `max_per_run` credits (300 by default). Every call shows on the
  **Credits** page.
- **API version:** LeadEngine uses Firecrawl's API v2. Firecrawl switched off v1 in December 2026, so older
  copies of LeadEngine get errors from Firecrawl — use this version. After you save the key, press **Test** on
  ⚙ Settings: it shows how many credits are left.
- The Firecrawl connector inside Claude is separate. It lets Claude do research for you; LeadEngine still needs
  its own key on ⚙ Settings.

> **Urdu:** Firecrawl un websites ko bhi parh leta hai jo bots ko block karti hain ya sirf JavaScript se banti
> hain. "Smart" mode rakho: is se SEO audit mein pata chalta hai ke client ki site par kitne pages hain aur
> competitors ki site par kitne. Ye client ko dikhane ke liye bohat acha point hai.

## 3d. The lead page, section by section (premium audits)

Open any lead. Click **★ Full audit** at the top to run every check at once, or use each section's own button.

### Google reviews audit
- **What it shows:**
  - the star rating and how many 1–2★ reviews there are;
  - **negative reviews with no reply from the owner**, each with a ready reply the owner could post;
  - how many reviews come in per month and how many days since the last one;
  - what customers complain about (late / no-show, price, rude, damage, no call back …);
  - Google's own review topics, and a 0–100 reputation score.
- **Example (real test):** Royal Waste scored 43/100. It had 10+ negative reviews, 6 of them with no reply, and the
  owner replied to 0% of new reviews. Top complaint: rude staff.
- **Key:** none (free browser). If Google Maps won't show the reviews, SerpAPI is used: 2 credits, at most 10 per
  run (Settings → reviews). With an AI key you also get a 2-sentence summary.

### 💰 Money insights (estimates)
- **Ad budget wasted:** for businesses running Google Ads, what on *their* side wastes the money. Each leak has a
  typical loss:
  - no conversion tracking;
  - ads land on the homepage;
  - no tap-to-call button or no form;
  - a slow or non-mobile page;
  - no website at all.

  Example: "~35% of a $1,500/month budget ≈ $520 wasted — the ads have no website to land on."
- **Work going to competitors:** about how many people search "service + town" near them, their position in
  our search, and the calls they get now vs the #1 spot. Example: "347 searches/month, you're #16 → under
  1 call/month; #1 gets ~19 → ≈ $3,280/month".
- **Behind the top 3 on:** reviews, rating, review speed, photos, categories, website score, service pages,
  town pages, owner replies — with targets ("get about 188 more reviews", "add the category Garbage collection").
- **Key:** none. Set your assumed ad budget / job value on **⚙ Settings**. Niche averages:
  `leadengine/data/niches.csv`.

### Citations & NAP
- **What it shows:**
  - where else the business is listed: Yelp, BBB, Facebook, Yellow Pages, Angi, Nextdoor, MapQuest …;
  - which important directories are **missing**;
  - which listings show a **different phone or address** than Google.
- **Example (real test):** Royal Waste's Google address is 168-46 Douglas Ave (11433), but Yelp and the Chamber of
  Commerce still show the old 187-40 Hollis Ave (11423).
- **Key:** none (free searches in the tool's own browser). Apple Maps, Bing and a few others are listed as “check by hand”.
- To fix and build them: section 2f, Citation Builder.

### Full site audit (Ahrefs-style)
- **What it does:**
  - checks **every page** of the website: broken pages, titles (missing / duplicate / too long), meta
    descriptions, H1s, thin pages, *noindex*, canonical, alt text, schema;
  - lists the **service and town pages the 3 competitors above it have that it doesn't** — the pages you'd build.
- **Examples (real tests):**
  - Dumpster Rental Champs: 15 neighbourhood pages are set to *noindex* (hidden from Google).
  - Ant's Junk Removal: built with JavaScript; checked page by page through Firecrawl.
- **Key:** Firecrawl for the page list (1 credit per site + 1 per competitor) — or free via sitemap.xml. Pages are
  fetched free; JavaScript sites use about 1 Firecrawl credit per page (max 15).

### Website facts
- **What it shows:** services, towns served, owner name, year founded, license, offers — read from their own site by AI.
- **Key:** Firecrawl (~5 credits).

### Rank map history + weekly tracking
- **What it shows:** every rank-map run is kept; the lead page shows the history with ▲▼ changes.
- **Track weekly** re-runs the map every week (free browser). You get an alert when its map-pack share moves 10+ points.

### Agency detector
- **What it shows:** "Built / managed by an agency: Scorpion / Hibu / Thryv / *Acme Digital*" (from the code or the
  footer), or "built with Wix / GoDaddy". A business already paying an agency for a weak site is often unhappy with it.

### 🆕 New businesses
- **What it shows:** a dashboard card and a leads filter for businesses with few reviews and no website, or a website
  under a year old. New owners say yes to a first website most easily.

### Website design (preview)
See section 4: eight designs, built from the lead's own listing and from what the top businesses nearby show.

> **Urdu:** Lead page par **★ Full audit** dabao. Reviews, citations, poori website, competitors, paisa, sab ek
> saath check ho jata hai. Phir **Build preview** (pro page) aur **Build audit report** banao. Email draft khud in
> findings ko use karta hai: "6 negative reviews ka jawab nahi diya", "Yelp par purana address hai",
> "aap #16 par ho, #1 ko ~19 calls milti hain".

### Which key does what

| Feature | No key | PageSpeed | Firecrawl | SerpAPI | AI key |
|---|---|---|---|---|---|
| Google Maps scan, emails, website score | ✅ | mobile speed | protected / JavaScript sites | captcha fallback | — |
| Google Ads check (search, LSA, Maps ads, site tags, Transparency by domain **or name**) | ✅ | — | — | captcha fallback (max/run) | — |
| Area explorer, coverage, wealth | ✅ | — | — | — | — |
| Reviews audit | ✅ (browser) | — | — | fallback, 2/business | 2-line summary |
| Money insights, competitor gap, categories | ✅ | better (uses speed) | — | — | — |
| Citations / NAP | — | — | ✅ ~4 credits | ✅ 2 credits | — |
| Full site audit + content gap | ✅ (sitemap) | — | page list + JS sites | — | — |
| Website facts | — | — | ✅ ~5 credits | — | — |
| Local SEO score | ✅ | — | page counts vs competitors | — | — |
| Pro landing page | ✅ template copy | — | real services / areas | — | AI copy |
| Rank map + weekly tracking | ✅ | — | — | — | — |
| Email drafts | ✅ template | — | — | — | AI drafts |
| 🎯 Lead Hunter, Markets, "what wins here" | ✅ | — | — | captcha fallback | — |
| Domain Rescue + weekly domain monitor | ✅ (RDAP) | — | — | — | — |
| Google listing / unclaimed + claim kit | ✅ (browser) | — | — | fallback, 1/business (max 20) | — |
| Fake listing check, page-1 owners | ✅ | — | — | — | — |
| Radar (new state registrations) | ✅ fetch | — | "Find online" ~2/company | "Find online" 1/company | — |
| Citation gap vs top 3 | — | — | ✅ | ✅ | — |

Porkbun (free API key + secret, ⚙ Settings) is optional: it only tells you if a dropped domain can be bought.

## 4. 🎨 Website design for a lead (full website)

Open a lead. The four boxes at the top make everything: **Full check**, **Website design**, **Video**, **Personal page**.

- **Make it** builds the website in about 30 seconds. The tool picks a design that suits the business and is different from the last leads.
- **Choose design** shows all of them as pictures. The first five are full websites: **On the job**, **Daylight**, **Price list**,
  **Day and night** (for businesses that are open around the clock), **Word of mouth** (the headline is a real review).
  The eight one-page designs from before are still there.

**What is in it**
- The first screen: headline, call button, text button, and a **booking box** (pick the job, a day, a time from their opening hours).
- **What's going on?** The customer picks the problem and gets the likely cause, the usual price and what to do right now.
- **Prices**: usual US ranges from HomeGuide, with the source. Other countries: no prices, because we have no source we trust.
- **Do you come to me?** Type a ZIP code or a town and get an answer.
- **Reviews**: the real ones from Google, and what people mention, counted.
- **A page of its own for every service and for the towns around**, each with its own title, text and data for Google.
- On a phone, Call, Text and Book stay on the screen.

**Pictures:** first the good photos from their Google listing and their own website. When there are not enough, free stand-ins that
fit the trade. The owner sees in the notes which ones are stand-ins.

**Why these parts:** we counted 50 real plumber homepages. 6 show a price, 1 lets you pick a time, none checks the ZIP code
(docs/research-plumber-homepages.md). The yellow button **Notes for you** on the page tells the owner what the businesses above him don't have.

**Only true things:** licence, “since”, offers, stars and reviews appear only when Google or their website shows them.

**AI text (optional):** off by default. With an AI key in Settings → Keys you can let AI rewrite the text.

> **Urdu:** Website demo hai: booking form kuch bhejta nahi, sirf dikhata hai. Client han kare to photos, prices aur services asli dalni hain.

---

## 4b. 🎬 Video: the full check, told by a person

Press **Video → Long** (2 to 3 minutes) or **Short** (about 90 seconds). The first time the tool makes the full check and the
website too, so give it 8 to 12 minutes on a laptop. After that the same video takes 3 to 5 minutes.

**The story:** the real Google Maps search → where they stand and who is first → their listing (photos, category, hours, reviews,
“Claim this business”) → Yelp, Facebook, BBB and the others: found or not, same address or not → their website, scrolled, with a red
circle on every problem → the same page on a phone → loading on a slow phone next to a competitor → the blue line in Google and a
better one → a table with the three above → **the whole check list** → the new website.

It says nothing that wasn't looked up. A business without a website gets the Google part, the directories, the table and the new website.

**Long or short?** People who send such videos for a living say 60 to 120 seconds with a few clear problems works best in a cold email.
Send the short one first. The long one is for people who answered, or for the page under the video.

**The page under the video** has chapters (“number 14 on Maps”, “no page for water heaters”) to jump to, the whole list, and how to fix each point.

**Settings → Video settings:** voice (free, runs on your computer; it installs itself with the first video, also on the newest Python), your face in the corner, your own intro, long or short as standard.

You also get **thumb.gif**, a moving picture with a play button. Open **Email code for this video** on the lead page
and paste it into an HTML email (for example in MailWizz).

> **Urdu:** Pehli dafa awaz download hogi. Cold email mein chhoti video bhejein, jawab aane par lambi.

---

## 4c. 🌍 Other countries: UK, Canada, Australia, Germany (Phase 7)

**Find leads → Country.** Outside the US type a postal code (UK `M1` or `M1 1AE`, Canada `M5V`, Australia `2000`,
Germany `10115`), several codes, a town (`Manchester`, `Toronto`, `München`) or `near 2000 5 km`. Postal codes come
from GeoNames (free, CC BY). The money score is US-only for now (it uses US Census data).

Germany leads also get a printed **Letter (PDF)** with a QR code to their personal page (section 4d).

## 4d. 🧾 Personal page per lead (Phase 7)

Lead page → **Make personal page**. One link with only real data: the video, where they show on Google Maps (the
clearest smaller competitor above them + "top 3 in X of Y searches"), the problems the video checked on their live
page, their Google categories next to the top 3, the free design, and one button (your booking link from Settings →
Your details, else "reply to my email"). Germany: German page + **Letter (PDF)**.
When it is online, emails use this page as the link. Opens, "watched 25 / 50 / 90 % of the video", the booking
button and the design link show up in **Do this now**.

**🌙 Night check** (Rank Matrix card): the same Google Maps searches at 9 pm their local time, day vs night side by
side. (Whitespark's 2026 survey of local SEO experts ranks "business is open at the time of search" #5 for the map
pack - the tool measures what really happens for this lead.) The tool must be running at that time.

**👤 Find owner name**: signatures in their replies to Google reviews, UK Companies House directors (free key),
Australian ABN Lookup (free GUID; a sole trader's registered name is the owner's), their BBB profile ("Business
Management"), German Impressum (it has to name the owner / managing director). Each name shows where it came
from.

**💾 Settings → Backups & newer versions**: one backup a day (leads + keys + settings, newest 7 kept) and the newest
test versions on GitHub with a download link.

---

## 5. Email drafts (sirf drafts, kuch send nahi hota)

**The first email tells what the full check found (new, 23 Dec 2026).** When a lead has a full check, the email says how many
things were looked at, names the three points that hurt the most ("15 of your Google reviews mention water heaters, but
there's no page about it on your website"), and offers the video and the new website, without a link. The first follow-up
brings a fourth point, the second one a tip the owner can use the same day. **Contact now** runs the full check, the website and
the email one after the other. Make the short video too: the email then mentions it.


On the lead page click **Write email drafts**, or run:
```bash
python -m leadengine draft --label hot --show
```
For each lead you get:

- 3 versions of the first email:
  - **short**
  - **detailed**: their real website problems, plus the ads angle
  - **competitor**: a stronger competitor in their area
- 3 follow-ups (day 3, 7 and 14)

Every fact in the email comes from what the tool measured. Nothing is made up.

Use them in your email tool:
```bash
python -m leadengine outreach export drafts.csv         # import into Instantly / Smartlead / lemlist
python -m leadengine outreach export drafts-eml/        # .eml files: double-click opens a draft
python -m leadengine outreach push --imap               # straight into your Gmail/Outlook Drafts folder
```

> **Urdu:** Ye sirf drafts hain. Aap khud parho, edit karo aur apne email tool se bhejo.
> Har email ke neeche aap ka address aur "unsubscribe" line khud lag jati hai (US law CAN-SPAM).

When you send one yourself, mark the lead **Emailed** on its page (CRM).

The tool will then refuse to contact the same business twice, even under a different listing.

---

## 6. (Optional) Let LeadEngine send — only if you want

Sending is **off** by default. To turn it on:

1. Buy a separate domain for outreach, e.g. `getacme-web.com`. Do not use your main domain.
   Set up SPF/DKIM/DMARC and warm it up slowly.
2. Fill these in `config.toml`:
   - `[outreach]`: `sender_email`, `physical_address`
   - `[outreach.sending]`: `enabled = true`, `smtp_host`, and `allowed_from_domains = ["getacme-web.com"]`
3. Put the mailbox login (an app password) on **⚙ Settings** (Outreach mailbox user / app password).
4. On a lead page, click **Approve this one** on the draft you like.
5. Go to **Outbox**, tick the confirm box, and click **Send**.

The tool then sends **only the emails you approved**, with these limits:

- At most `max_per_day` per day (default 30).
- A pause of `min_delay_seconds` or more between emails.

Follow-ups go out by themselves on day 3, 7 and 14, but **stop as soon as the lead replies**. Run this to check replies:
```bash
python -m leadengine outreach replies
```
- A reply marks the lead as Replied.
- "Unsubscribe" adds them to the do-not-contact list.
- A bounced email is marked invalid.

> **Urdu:** Bhejna aap ki marzi hai. Tool sirf wahi email bhejta hai jo aap ne khud "Approve" ki ho,
> din mein limit ke andar, aur jo banda "unsubscribe" likhe usay dobara kabhi email nahi jati.

---

## 6b. Weekly watch: naye advertisers ka alert

Dashboard → **Alerts** → enter a keyword and places → **Save watch**.

Every week the tool runs the Ads finder again, and every business that **started** advertising becomes an
alert. You see a red number next to "Alerts" and a yellow box on the dashboard.

- It runs by itself while `start.bat` is open.
- To run it even when the dashboard is closed, double-click **`schedule.bat`** once. It checks every
  morning at 9.
- Optional: put a webhook URL on **⚙ Settings → Alert webhook URL** (n8n / Make / Zapier → WhatsApp, Slack or
  email) to get alerts on your phone.

> **Urdu:** Jo business is hafte naya naya ads chalana shuru karta hai, wo abhi abhi paisa kharch karne
> ko tayyar hai. Ye sab se garam (hot) khareedar hote hain. Inhein sab se pehle contact karo.

## 7. Keep it healthy (maintenance)

| Command | What it does |
|---|---|
| `python -m leadengine backup` | copy of your database in `data/backups/` (do this weekly) |
| `python -m leadengine prune` | removes old cache versions, makes the file smaller |
| `python -m leadengine credits` | how many paid API calls you used this month |
| `python -m leadengine doctor` | if something stops working, run this first |

> **Urdu:** Hafte mein ek dafa `backup` chala lo. Koi masla ho to pehle `doctor` chalao. Ye batata hai
> kya missing hai.

---

## Common problems (aam masail)

| Problem | Fix |
|---|---|
| "Executable doesn't exist" / browser error | `python -m playwright install chromium` |
| Google shows a captcha, scan stops | wait a bit; for big runs add residential proxies (**⚙ Settings → Proxies**), then `scan --resume <id>` |
| No emails found for a site | many small businesses only have a contact form; the phone number is still in the lead |
| Drafts say "[ADD YOUR MAILING ADDRESS…]" | fill `physical_address` in `[outreach]`, then click "Regenerate drafts" |
| Preview has no link in the email | publish it (`NETLIFY_TOKEN` + "Publish"); otherwise the screenshot is attached |
| Want to start over for one ZIP | add `--refresh` to `discover` / `scan` |
| Leads show "not checked" | tick them → **Deep-check selected** (big cities: Google shows businesses from the whole area) |
| Ads say "check failed" | Google showed a captcha or the internet dropped — wait, then **Check this lead** again |
| Rank map has no map background | the map pictures come from OpenStreetMap over the internet; the dots are still correct |
