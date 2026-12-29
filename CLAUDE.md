# CLAUDE.md

## Brand Anchor

Before any design or copy work, read the brand guide, `BRAND.md`. It lives outside this repo; its location is in `CLAUDE.local.md` (not versioned).
All color tokens, typography, and the mathematical motif defined there are non-negotiable.
Do not derive them from this file or from memory.

---

## Project Overview

Claude Code Daily Digest — a self-updating web page that collects, summarizes, and publishes daily Claude Code updates, plus a chat assistant ("Asistente IA") that answers Claude Code questions from the accumulated archive, plus a daily email newsletter (Buttondown) that broadcasts the digest to subscribers. Runs locally with Python + Anthropic API, deploys to Vercel as a static site with one serverless function (`/api/chat`).

**Live site:** https://www.claudecodedigest.com

## Tech Stack

- **Backend:** Python 3.10+ (requests, beautifulsoup4, anthropic, python-dotenv)
- **LLM:** Anthropic Sonnet 5 (`claude-sonnet-5`) for the digest summarizer; Haiku 4.5 (`claude-haiku-4-5-20251001`) for the chat assistant — requires `ANTHROPIC_API_KEY` in `.env` (local) and as a Vercel env var (chat function)
- **Frontend:** Vanilla HTML/CSS/JS — `index.html` + chat widget (`chatbot.js`/`chatbot.css`)
- **Hosting:** Vercel static site + one Vercel Function (`api/chat.js`, Node ESM)
- **Deploy tool:** Vercel CLI installed locally via npm (`npx vercel`)
- **Newsletter:** Buttondown — native embed subscribe form (no proxy); `email_template.py` renders the email, `send_email.py` broadcasts it; `BUTTONDOWN_API_KEY` lives in the local `.env` only (send runs from the Mac, not Vercel)

## Pipeline

```
collect (10 sources) → seen-items filter → select features + news → summarize (Sonnet 5) → append New Versions (Python) → write digest.json → deploy (Vercel) → send email (Buttondown)
```

1. `collectors.py` scrapes: GitHub Releases, Anthropic Blog (direct scrape), Anthropic Engineering Blog, Claude Release Notes, Docs Changelog, Chase AI Blog, Chase AI YouTube, Tyler Germain Gists, Hacker News (Reddit r/ClaudeAI removed 2026-10-07 — its JSON API had returned 403 to unauthenticated scripts since 2026-05-13, and the RSS feed rate-limits after one request and carries no vote score)
2. `generate_digest.py` loads `seen_urls.json`, prefers unseen items, selects: 2 Chase AI + up to 3 from GitHub Releases/Gists for New Features; Anthropic Blog + Anthropic Engineering + Claude Release Notes + Docs Changelog + Hacker News for General News
3. **2 most recent** Claude Release Notes items are **pinned** — always appear first in General News regardless of LLM selection
4. `summarizer_v2.py` sends numbered items to Anthropic Sonnet 5, outputs markdown with **New Features** and **General News** only
5. `generate_digest.py` appends **New Versions** deterministically via `collectors.get_latest_github_release()` — never LLM-generated
6. `generate_digest.py` converts markdown → HTML, adds tip-of-the-day, writes `public/digest.json`
7. `generate_digest.py` saves selected feature URLs + top 5 shown news URLs to `seen_urls.json` (30-day TTL) so next run prefers fresh items
8. `generate_digest.py` appends published items to `knowledge.json` (permanent archive, deduped by URL — feeds the chat assistant)
9. `run_updates.sh` first runs `dev/test_links.mjs` (chat link rule; a failure stops the run, alerts the owner and sends subscribers the short "No digest today" email, `send_email.py --failed`), then the pipeline + `npx vercel deploy --prod --yes --scope juan-pazmino-bs-projects`
10. `run_updates.sh` then runs `send_email.py` — renders `public/digest.json` into an email-safe template and broadcasts it to Buttondown subscribers, **after** the deploy so the "read more" link points at a live site
11. **Quiet day** (every source answered, nothing new): `generate_digest.py` exits 3 → no deploy, the site keeps the last digest, and `send_email.py --quiet` sends a short "Quiet day. You're up to date." email with the tip. If a source in `config.ALWAYS_ON_SOURCES` came back empty, the day counts as broken (exit 1): no deploy, the owner is alerted and subscribers get the short "No digest today" email (`send_email.py --failed`). A crash in `generate_digest.py` does the same.

### Section definitions

| Section | What goes in it | Sources |
|---|---|---|
| `## New Features` | Claude Code CLI capabilities, version updates, plugin/tool guides | Chase AI Blog (2) + claude.dev (first pick) + GitHub Releases + Gists (fills to 5) |
| `## General News` | Anthropic/Claude company-level news: product launches, funding, partnerships | Claude Release Notes (2 pinned) + Anthropic Blog + Anthropic Engineering + Docs Changelog + Hacker News |
| `## New Versions` | Latest Claude Code GitHub release — deterministic Python, never LLM | GitHub Releases API |

## Key Commands

```bash
source .venv/bin/activate
python generate_digest.py              # Generate digest
python generate_digest.py --collect    # Only collect, print raw items
python generate_digest.py --dry-run    # Collect + summarize, don't write
npx vercel deploy --prod --yes --scope juan-pazmino-bs-projects  # Deploy to Vercel
./run_updates.sh                       # Full pipeline + deploy
# generate_digest.command              # macOS double-click launcher (runs full pipeline)
node dev/server.mjs                    # Local chat dev server (emulates the Vercel Function, serves public/, needs .env)
python backfill_knowledge.py           # One-off: rebuild knowledge.json from seen_urls.json (already run 2026-07-22)
python send_email.py                    # Render digest.json → email + broadcast to Buttondown (guard: double-send)
python email_template.py                # Render email_sample.html for review only (does not send)
```

## Conventions

- Config in `config.py` (UPPERCASE constants, no personal data) — includes `HN_SEARCH_URL`, `CHASE_AI_YOUTUBE_CHANNEL_ID`, and all source URLs
- Collectors return standardized items: `{title, date, content, source, url}`
- Error handling: try/except with `logging.warning`, graceful degradation
- Logging: module-based `logging.getLogger(__name__)` pattern
- Frontend: dual-theme (dark `#0A0A0B` / light `#F5F0E8`), Fraunces + IBM Plex Mono + Jost fonts; theme toggled via pill button in header, persisted in `localStorage`, applied as `data-theme` on `<html>`; CSS uses RGB tuple system (`--gold-rgb`, `--text-rgb`, `--shadow-rgb`) so all alpha variants update automatically; FOUC prevention script runs in `<head>` before CSS
- Byline "Built by Juan Pazmino B, AI Consultant" shown beneath the main title in the header; entire phrase links to `https://www.juanpazminob.com`
- Footer has dynamic "Last updated" timestamp + static legal/copyright block (14px IBM Plex Mono 300)
- Vercel CLI is local (use `npx vercel`, not `vercel`)
- `public/digest.json` is gitignored — generated artifact, not source
- `seen_urls.json` is gitignored — tracks shown item URLs with 30-day TTL; deleted manually to reset freshness
- `knowledge.json` is **committed to git** (not gitignored, unlike digest/seen files) — permanent append-only archive of every published item (`{url, title, description, source, date}`); it is the chat assistant's entire knowledge and cannot be regenerated if lost; seeded 2026-07-22 by `backfill_knowledge.py` (190 items)
- `tips.py` — `get_tip_of_the_day()` uses sequential day-number rotation (epoch 2025-01-01); tries `fetch_dynamic_tips()` from Anthropic docs first, falls back to static `TIPS` list; `fetch_dynamic_tips()` uses `separator=" "` + `re.sub` punctuation cleanup to fix space-before-period artifacts from BeautifulSoup parsing
- `summarizer_v2.py` — active summarizer; uses Anthropic Sonnet 5 via `anthropic` SDK; `PLATFORM_MAP` maps source names to display labels (e.g. "Chase AI Blog" → "Chase AI", "Hacker News" → "Hacker News", "Anthropic Engineering" → "Anthropic Engineering"); feature items are numbered 1–5; `summarize()` accepts `pinned_news_items` for mandatory General News entries; loads `ANTHROPIC_API_KEY` from `.env` via `python-dotenv`
- `summarizer.py` — legacy Ollama summarizer; kept for reference but no longer used by the pipeline
- `summarizer_v3.py` — another legacy Ollama summarizer; kept for reference but not used by the pipeline
- `generate_digest.py` — `_ensure_complete_descriptions(md)` post-processes LLM output before HTML conversion; `_load_seen_urls()` / `_save_seen_urls()` manage the freshness filter; `_prefer_unseen()` sorts item pools so unseen items come first; `markdown_to_html()` splits markdown on `## ` headings into `<section class="section">` blocks and calls `_parse_section_items()` for each; `_parse_section_items()` converts bullet items into `div.item-title` + `div.item-desc` + `a.item-link` structure — New Versions section is handled separately (plain text + inline link, no bullet format); `feature_excluded` set blocks Anthropic Blog, Anthropic Engineering, Docs Changelog, and HN from Features; `news_sources` set includes Anthropic Blog, Anthropic Engineering, Docs Changelog, and HN for General News; `official_sources` includes Anthropic Blog, Anthropic Engineering, Docs Changelog, Claude Release Notes — these get a baseline score of 50 in the two-tier sort; `_prefer_unseen()` is applied after score sort so unseen items still surface first within each tier
- `public/old/` — archived frontend snapshots (`index_v1.html`, `index_v2.html`); kept for reference, not served
- `updates.log` — generated by `run_updates.sh` (pipeline stdout), gitignored; useful for debugging scheduled runs
- `run_updates.sh` — exports `PATH` explicitly at the top (includes `/usr/local/bin` and `~/.npm-global/bin`); required because Automator apps launch with a minimal PATH that doesn't include `node`/`npx`
- Analytics: Vercel Web Analytics (`/_vercel/insights/script.js`) and Speed Insights (`/_vercel/speed-insights/script.js`) are loaded in `<head>` of `index.html`; both require activation in the Vercel dashboard (Analytics tab + Speed Insights tab) before data is collected; the `/_vercel/` paths are proxied by Vercel as same-origin so no CSP changes are needed

### Chat assistant (Asistente IA)

- `api/chat.js` — Vercel Function (Node ESM), sole holder of `ANTHROPIC_API_KEY` on the server side; streams Haiku 4.5 with the full `knowledge.json` inlined in the system prompt (`cache_control: ephemeral`); replies in the user's language; in-memory rate limit 20 req/10 min per IP; request validation (max 24 messages; 1000 chars per user message, 4000 per assistant message)
- **Links by construction**: the server marks each link that is in `knowledge.json` with control characters it first removes from the model's text; the widget builds links only from those marks and never from plain text. An unlisted link keeps its label as plain text
- `public/chatbot.js` / `chatbot.css` — floating widget cloned from the juanpazminob.com chatbot (same φ-spiral icon, same architecture: zero innerHTML, model text via `textContent` only, iOS visualViewport handling); `cb-` class prefix; visible "Asistente IA" label (EU AI Act Art. 50); reads the page's theme vars so both themes stay in sync
- `dev/test_links.mjs` — joins the real server filter and the real widget and tries to get an unlisted link through (~6 s, no API). Run it after any edit to `api/chat.js` or `public/chatbot.js`
- `dev/server.mjs` — local harness emulating the Vercel Function; `KNOWLEDGE_PATH` env var can point it at a fixture

### Newsletter (Buttondown)

- `email_template.py` — renders email-safe HTML from a `public/digest.json`-shaped dict: `render_email_html(digest)` + `get_subject_line(date_display)`. Table-based layout, inline styles, flattened **opaque light-mode** brand colors (email clients ignore CSS vars and `prefers-color-scheme`); Georgia stands in for Fraunces, Arial for Jost, Courier for IBM Plex Mono. The email is deliberately shorter than the site: **New Features** + **General News** are merged into one **News & Features** section (up to 3 features, then news up to 4 items total, official sources before Hacker News) and **New Versions** is dropped. The "News & Features" label + date live in the email header, so the merged section is rendered with `show_heading=False`. `python email_template.py` writes `email_sample.html` for visual review (gitignored, never committed).
- `send_email.py` — run by `run_updates.sh` after the deploy. `POST https://api.buttondown.com/v1/emails` (Token auth), `status: "about_to_send"` to broadcast, **plus header `X-Buttondown-Live-Dangerously: true`** (required the first time a key sends under Buttondown API version `2026-04-01`, which made `draft` the default — see Gotchas). One guard: skip if today's `date_display` is already recorded in `.email_sent.json` (gitignored double-send marker). Loads `BUTTONDOWN_API_KEY` from `.env`, never logs it; all failures log a warning and return without raising, so a Buttondown error never kills the pipeline.
- Subscribe form (`public/index.html`, `.subscribe-section`) — native `<form>` POST to `https://buttondown.com/api/emails/embed-subscribe/pazmino`; **no serverless proxy** (the embed endpoint is public, so there is no key to hide). `form-action 'self' https://buttondown.com` is added to the CSP in `vercel.json`. Double opt-in is ON in Buttondown (GDPR consent). The consent line links to `/privacy.html`.
- `public/privacy.html` — static GDPR/LOPDGDD privacy page reusing `index.html`'s design system (dual-theme, Fraunces/IBM Plex Mono/Jost, grain + vignette, theme toggle, footer + Fibonacci). Covers newsletter (email + consent), analytics, chat assistant, processors (Buttondown/Vercel/Anthropic), international transfers, retention, rights + AEPD. Contact: `info@juanpazminob.com`. Linked from the subscribe form's consent line.
- Buttondown email template = **Classic** (single title, content **left-aligned**), chosen over **Modern** (centered but renders the subject twice — its header prints newsletter-name + date as an eyebrow that duplicates our "name · date" subject). Toggle in Buttondown dashboard → Settings → Email. Accent color set to `#897246`.
- Free tier accepted — the "Powered by Buttondown" footer stays; ≤100 subscribers.

### Collector details

| Collector | Source | Notes |
|---|---|---|
| `collect_anthropic_blog()` | `anthropic.com/news` (direct scrape) | Uses semantic `<time>` + heading/`<span>`/`img[alt]` elements; accepts any internal path with a `<time>` element (not just `/news/`); no keyword filter — all items on the page are included; sorted by date desc; top 10 |
| `collect_anthropic_engineering()` | `anthropic.com/engineering` (direct scrape) | No dates on listing page — all items assigned today's date; `seen_urls.json` prevents repeats across runs; top 8 posts; General News only; scored as `official_sources` (baseline 50) |
| `collect_claude_release_notes()` | `claude.com/changelog` (the old support.claude.com page redirects here since 2026-12-04) | one `article[data-post]` per entry: `postDate` span = date, `h2 a` = title + own URL, `summary` = content; top 7 entries; 2 most recent always pinned in General News |
| `collect_changelog()` | Raw `CHANGELOG.md` from GitHub | Parses `## X.Y.Z` blocks; top 5 versions; each version gets unique URL anchor (`#X-Y-Z`) |
| `collect_chase_ai()` | `chaseai.io/blog` | Uses `img[alt]` for clean article title (avoids tag-noise from `get_text()`) |
| `collect_chase_ai_youtube()` | YouTube channel Atom RSS feed | Uses hardcoded `CHASE_AI_YOUTUBE_CHANNEL_ID` from config; falls back to page scrape if missing |
| `collect_claude_dev()` | `claude.dev/rss.xml` (blog of Anthropic's developers) | Real `pubDate`; last `CLAUDE_DEV_LOOKBACK_DAYS` (7) only; listed before GitHub in `collect_all()` so it heads the Features "other" pool; link reads "Read on claude.dev" |
| `collect_github_releases()` | GitHub API | Date-filtered by `LOOKBACK_HOURS`; release body (up to 2000 chars) passed as `content` to LLM for New Features; also used for New Versions (deterministic) |
| `collect_tylergermain_gists()` | `gist.github.com/tylergermain` | Keyword-filtered |
| `collect_hacker_news()` | Algolia HN search API (`hn.algolia.com`) | `LOOKBACK_HOURS * 2` cutoff; min 5 points; skips raw GitHub issue URLs; General News only |

### Item format (LLM output, all sections except New Versions)

```
- **Short Descriptive Title**
  One-line description.
  [Read on Platform](url)
```

- Title: 3–6 words describing content, never the source/platform name
- Link text: "Watch on Platform" for YouTube, "Read on Platform" for everything else (e.g. Watch on YouTube, Read on GitHub, Read on Anthropic)

### Frontend visual hierarchy (dark mode defaults — light mode inverts via `[data-theme="light"]`)

| Tier | Element | Size | Color | Font |
|---|---|---|---|---|
| Section heading | `h2.section-heading` | 14px | `var(--gold)` (#B89350) | IBM Plex Mono 400 uppercase |
| Article title | `.item-title` | 24px | `var(--gold-hi)` | Fraunces 300 |
| Description | `.item-desc` | 18px | `var(--muted)` | Jost 300 |
| Read link | `.item-link` | 14px | `var(--gold)` | Jost italic 200 |

## Rules

- **Never add `Co-Authored-By` lines to git commits.** Vercel Hobby plan rejects pushes that contain co-author trailers, which breaks the deployment pipeline.
- All Playwright screenshots must be saved to the `screenshots_playwright/` folder, not the project root.
- `vercel.json` sets `"deploymentEnabled": false` — this disables Vercel's GitHub auto-deploy, which would overwrite the generated `digest.json` with an empty/stale version on every push. Deploy manually via `npx vercel deploy --prod --yes --scope juan-pazmino-bs-projects` or `./run_updates.sh`.

## Gotchas

- **CSP blocks external images and scripts** — `vercel.json` sets `img-src 'self'` and `script-src 'self' 'unsafe-inline'`; any `<img>` or `<script src>` pointing to an external domain silently fails. Exception: `/_vercel/` paths (analytics, speed insights) are proxied same-origin by Vercel and work without CSP changes. Update headers in `vercel.json` before adding any other external resources.
- **A summarizer failure stops the edition** — if the Anthropic API call fails, `summarizer_v2.py` logs it and re-raises: nothing is written, archived or deployed, the owner is alerted and subscribers get the "No digest today" email. The news stays new for the next run.
- **Only top 5 optional news items reach the LLM** — `optional_parts = news_pool[:5]` in `summarizer_v2.py`; items ranked 6+ are never summarized regardless of score, making the two-tier sort in `generate_digest.py` load-bearing.
- **`LOOKBACK_HOURS` is asymmetric** — GitHub Releases uses exactly `LOOKBACK_HOURS` (24h); HN uses `LOOKBACK_HOURS * 2` (48h). Changing the value in `config.py` does not affect all sources equally.
- **Vercel CLI requires `--scope` in non-interactive mode** — always include `--scope juan-pazmino-bs-projects`; omitting it causes a new project to be created instead of deploying to `claude-code-digest`. `.vercel/project.json` is committed (whitelisted in `.gitignore`) so the correct project link is always present.
- **Chat knowledge is frozen at deploy time** — `vercel.json` `functions.includeFiles` bundles `knowledge.json` into `api/chat.js`; the URL allow-list loads at cold start, so new knowledge only reaches the chat after the next deploy (the daily `run_updates.sh` deploy covers this).
- **`.vercelignore` patterns are anchored to root** (`/package.json`, `/package-lock.json`) — anchoring is required so `api/package.json` still deploys; un-anchoring them silently breaks the function's dependency install.
- **Widget z-index must stay above 20** — `.page` in `index.html` has `z-index: 20`; the chat bubble/panel use 30/31. Cloning z-values from the juanpazminob.com widget (18/19) puts the page on top of the chat.
- **Preview deployments are behind Vercel Authentication** — anonymous curls to a preview URL get 401; test the chat function on the production domain instead.
- **`run_updates.sh` deploys the whole working tree** — `npx vercel deploy` publishes `public/` + `api/` from disk, including *uncommitted* changes, and then `send_email.py` broadcasts whatever template is on disk. A scheduled run mid-edit can push work-in-progress live and email a half-finished template. Git can lag behind production; commit before (or right after) a run.
- **Newsletter first send needs `X-Buttondown-Live-Dangerously: true`** — Buttondown API version `2026-04-01` made `draft` the default; without the header a first `about_to_send` returns `400 sending_requires_confirmation` and `send_email.py`'s try/except silently skips (no email goes out). The header is harmless on later sends, so it is always included.
- **Newsletter double-send marker keys on `date_display`** — `send_email.py` won't resend if `.email_sent.json` already holds today's `date_display`. To force a resend (e.g. testing a template change on the same day), delete `.email_sent.json` — or bypass the guards with a one-off script that calls `render_email_html` + posts directly.
- **Buttondown wraps our HTML** — the email body is embedded inside Buttondown's own template, whose outer container controls alignment (Classic = left, Modern = centered). Our table-level `align="center"` cannot override it. The subject H1 and the "Powered by Buttondown" footer are Buttondown chrome, not in `email_template.py`.

## Important Notes

- `ANTHROPIC_API_KEY` must be set in `.env` — see `.env.example`; the pipeline will fail without it
- Scheduled via a macOS **LaunchDaemon** (since 2026-12-29) — a system service that runs as a normal user, never as root, even when nobody is logged in to that account. It calls `daily.py` at 12:00, at boot and every 30 minutes; `daily.py` launches `run_updates.sh` only if it is past 12:00, today's email has not gone out (`.email_sent.json`) and today has not been attempted yet (`.last_attempt.log`): one attempt per day. It replaced a LaunchAgent, which only runs inside a login session: after a reboot into another account, the noon run never happened. Keep the project out of Desktop, Documents and Downloads: macOS (TCC) protects them from background jobs. Pipeline output stays in `updates.log`; a non-empty `.launchd.log` means a launch-level failure. Service name, health check, installer and rollback are in `CLAUDE.local.md`.
- The summarizer prompt explicitly separates features vs news — if categorization is wrong, adjust the prompt in `summarizer_v2.py`
- GitHub Releases body content (up to 2000 chars) is passed to the LLM; the prompt instructs the LLM to name the most notable feature/fix, never the version number
- Releases whose whole note is "Bug fixes and reliability improvements" are dropped before selection (`_is_empty_release()`), logged in `updates.log` and never archived in `knowledge.json`
- General News deduplication is enforced in `generate_digest.py` by `selected_urls` set — items in Features never appear in News
- If the site shows stale content, delete `seen_urls.json` to reset the freshness filter — the next run will re-evaluate all items
- `anthropic.com/news` scraper uses semantic elements (`<time>`, heading, last `<span>`) to avoid fragile hashed CSS class names — but may need updating if Anthropic restructures the page
- `support.claude.com` release notes is the authoritative source for Claude.ai product features (Cowork, Dispatch, memory, etc.) that don't appear on the main Anthropic blog
