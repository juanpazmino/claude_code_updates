<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.jpg">
  <img src="docs/readme/banner-light.jpg" alt="Claude Code Daily Digest. What changed in Claude Code, every day at noon.">
</picture>

Claude Code ships almost daily, and the news lands in ten different places. This project reads them all, keeps what is new, and publishes it as one page and one email.

Online since March 2026. Nobody writes it by hand.

### [Read today's digest →](https://www.claudecodedigest.com/)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/site-dark.jpg">
  <img src="docs/readme/site-light.jpg" alt="The digest page for December 18, 2026, with that day's new features">
</picture>

## Three ways to read it

| | |
|---|---|
| **The page** | New features, general news, the latest version and a tip of the day. Every item links to its source. |
| **The email** | A shorter cut: up to four items, sent after the page is live. On a day with nothing new, it says so in a few lines. |
| **The assistant** | Ask about Claude Code in your language. It answers from what the digest has published so far. |

<table>
  <tr>
    <td width="58%" valign="top"><img src="docs/readme/email.jpg" alt="The daily email with four items"></td>
    <td width="42%" valign="top"><img src="docs/readme/chat.jpg" alt="The assistant's welcome screen"></td>
  </tr>
</table>

## How it works

```mermaid
flowchart LR
    A[Collect from<br>10 sources] --> C{Anything new?}
    C -- yes --> D[Claude Sonnet 5<br>writes the summary]
    D --> E[Page on Vercel]
    E --> F[Email]
    C -- no --> G{Did the key<br>sources answer?}
    G -- yes --> H[Quiet-day email]
    G -- no --> I[Short notice goes out,<br>I get an alert]
    D --> K[(Archive)]
    K --> L[Assistant<br>Claude Haiku 4.5]
    %% Invisible boxes: they keep GitHub's zoom buttons off the last column
    F & L & H & I ~~~ Y[" "] ~~~ Z[" "]
    style Y fill:none,stroke:none
    style Z fill:none,stroke:none
```

A scheduled job on a Mac runs the whole pipeline at noon, Barcelona time. No framework, no database: Python scripts, one HTML page, one serverless function and a JSON archive.

## The decisions behind it

Calling a model is the easy part. Most of the work went into what happens around it.

- **A quiet day is not a broken day.** Three sources always list something. If one comes back empty, a scraper has probably broken: I get an alert, and readers never get a false "nothing new today".
- **Nothing is published twice.** Every candidate is checked against the full archive, not just last week's.
- **Empty releases are left out.** If the whole note says "Bug fixes and reliability improvements", there is nothing to tell you.
- **The model does not choose the version number.** Plain code reads it from the releases, because a fact should not depend on a summary.
- **The assistant cannot send you to an invented link.** Code checks every URL against the archive before it reaches the screen.
- **Scraped text is data, not instructions.** Titles from the open web are cleaned before the assistant reads them, and it is told never to obey them.

## Sources

**Official:** [Claude Code releases](https://github.com/anthropics/claude-code/releases) · [Claude Code changelog](https://code.claude.com/docs/en/changelog) · [Claude release notes](https://claude.com/changelog) · [Anthropic news](https://www.anthropic.com/news) · [Anthropic engineering](https://www.anthropic.com/engineering) · [claude.dev](https://claude.dev/)

**Community:** [Chase AI blog](https://www.chaseai.io/blog) · [Chase AI on YouTube](https://www.youtube.com/@Chase-H-AI/videos) · [Tyler Germain's gists](https://gist.github.com/tylergermain) · [Hacker News](https://news.ycombinator.com/)

## Inside the repo

| File | What it does |
|---|---|
| `collectors.py` | One collector per source |
| `generate_digest.py` | Runs the pipeline and decides what is new |
| `summarizer_v2.py` | Writes the summaries with Claude |
| `email_template.py` · `send_email.py` | Build and send the email through Buttondown |
| `api/chat.js` | The assistant |
| `public/` | The page |
| `run_updates.sh` | The daily run: generate, deploy, send |

<details>
<summary>Commands for local work</summary>

<br>

Needs Python 3.10+ and an Anthropic API key in `.env` (see `.env.example`).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python generate_digest.py --collect    # list what is new, no model call
python generate_digest.py --dry-run    # collect and summarize, publish nothing
```

`run_updates.sh` is the production run: it deploys the site and emails the subscribers.

</details>

## Who builds this

**Juan Pazmino B**, AI Consultant in Barcelona. I help teams put AI to work on the tasks that eat their week, and this digest is one of mine. More at [juanpazminob.com](https://juanpazminob.com).

## Rights

The code is here to be read, not reused. If you want to use a part of it, write to info@juanpazminob.com.

Titles and linked content belong to their authors. That includes the entries in `knowledge.json`.

This is an independent project, not affiliated with or endorsed by Anthropic. "Claude" and "Claude Code" are trademarks of Anthropic, PBC.

*© 2026 Juan Pazmino B. All rights reserved.*
