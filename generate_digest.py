#!/usr/bin/env python3
"""Generate the Claude Code Daily Digest as a JSON file for the web frontend.

Usage:
    python generate_digest.py              # Full pipeline
    python generate_digest.py --collect    # Only collect, print raw items
    python generate_digest.py --dry-run    # Collect + summarize, skip writing
"""

import argparse
import html
import json
import logging
import os
import re
import smtplib
import ssl
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import certifi

import collectors
import config
import summarizer_v2 as summarizer
from tips import get_tip_of_the_day

# Exit code for "sources fine, nothing new" — run_updates.sh sends the quiet email
QUIET_DAY_EXIT = 3

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("generate_digest")

OUTPUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
OUTPUT_PATH = os.path.join(OUTPUT_DIR, "digest.json")
SEEN_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seen_urls.json")
SEEN_TTL_DAYS = 30
KNOWLEDGE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "knowledge.json")


def _load_seen_urls():
    """Load seen URLs dict {url: first_seen_iso}, pruning entries older than SEEN_TTL_DAYS."""
    if not os.path.exists(SEEN_PATH):
        return {}
    try:
        with open(SEEN_PATH) as f:
            data = json.load(f)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=SEEN_TTL_DAYS)).isoformat()
        return {url: ts for url, ts in data.items() if ts >= cutoff}
    except Exception:
        return {}


def _save_seen_urls(seen, new_urls):
    """Add new_urls to seen dict and write to disk."""
    now = datetime.now(timezone.utc).isoformat()
    for url in new_urls:
        if url not in seen:
            seen[url] = now
    try:
        with open(SEEN_PATH, "w") as f:
            json.dump(seen, f, indent=2)
    except Exception as e:
        logger.warning(f"Could not save seen_urls: {e}")


def _load_knowledge():
    """Load the permanent knowledge archive (list of published items, never expires).

    Returns None (rather than []) when the file exists but is corrupt, so callers
    can skip the append instead of silently overwriting the archive with an empty list.
    """
    if not os.path.exists(KNOWLEDGE_PATH):
        return []
    try:
        with open(KNOWLEDGE_PATH) as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"knowledge.json is corrupt, skipping append: {e}")
        return None


def _publish_key(item):
    """Identity of a published item: its archived URL (HN items archive their permalink).

    Every Claude Release Notes entry shares one page URL, so for that page the
    entry title is part of the key — otherwise the first entry ever archived
    would block every later release.
    """
    url = item.get("permalink") or item.get("url", "")
    if url == config.CLAUDE_RELEASE_NOTES_URL:
        return f"{url}#{item.get('title', '')}"
    return url


def _release_version(item):
    """Claude Code version an item announces ("2.1.308"), or None if it is not a release.

    The same version arrives twice: as a GitHub release (tag in the URL) and as a
    changelog entry ("Claude Code 2.1.308"). Comparing versions lets it appear once.
    """
    if item.get("source") == "GitHub Releases":
        return item.get("url", "").rsplit("/", 1)[-1].lstrip("v") or None
    if item.get("source") == "Docs Changelog":
        return item.get("title", "").removeprefix("Claude Code ").strip() or None
    return None


def _is_empty_release(item):
    """True when a release's whole note is "Bug fixes and reliability improvements".

    Several versions in a row can ship with only that line, and each one became a
    near-identical feature (2.1.356 and 2.1.357, 2026-12-23). The whole note must
    match, not just contain the phrase: any extra line keeps the release.
    """
    if _release_version(item) is None:
        return False
    note = re.sub(r"^#.*$", "", item.get("content") or "", flags=re.MULTILINE)  # drop headings
    words = " ".join(re.findall(r"[a-z0-9]+", note.lower()))
    return words == "bug fixes and reliability improvements"


def _save_knowledge(items, today):
    """Append newly published items to the permanent knowledge.json archive, deduped by URL.

    Unlike seen_urls.json (30-day TTL, used for freshness filtering), this file is
    append-only and committed to git — it never expires and is never pruned.
    """
    knowledge = _load_knowledge()
    if knowledge is None:
        return  # corrupt file — leave it untouched rather than risk destroying the archive

    existing_keys = {_publish_key(entry) for entry in knowledge}
    for item in items:
        # Prefer the discussion permalink (HN carries one) over the
        # submitter-supplied external URL, so the chat bot never archives an
        # attacker-controlled domain into its set of linkable URLs. The digest
        # page keeps using item["url"] and is unaffected.
        url = item.get("permalink") or item.get("url", "")
        if not url or _publish_key(item) in existing_keys:
            continue
        content = (item.get("content") or "").strip()
        # Fall back to a truncated content snippet when no richer description exists
        description = (content[:150] + "…") if len(content) > 150 else content
        knowledge.append({
            "url": url,
            "title": item.get("title", ""),
            "description": description or item.get("title", ""),
            "source": item.get("source", ""),
            "date": today,
        })
        existing_keys.add(_publish_key(item))

    try:
        with open(KNOWLEDGE_PATH, "w") as f:
            json.dump(knowledge, f, indent=2)
    except Exception as e:
        logger.warning(f"Could not save knowledge.json: {e}")


def _safe_link(match):
    """Create safe anchor tag, rejecting dangerous URL protocols."""
    text = html.escape(match.group(1))
    url = match.group(2)
    if not re.match(r"^https?://", url):
        return text
    url = html.escape(url, quote=True)
    return f'<a href="{url}" target="_blank" rel="noopener noreferrer">{text}</a>'


def _ensure_complete_descriptions(md):
    """Clean description lines: strip trailing whitespace and bare URLs from prose."""
    # Strip any LLM-added top-level title that isn't a known section heading
    md = re.sub(r"^##\s+(?!New Features|General News|New Versions).+\n?", "", md, flags=re.MULTILINE)
    lines = md.split("\n")
    result = []
    for line in lines:
        # Description lines: indented 1–4 spaces, not a link ([...]), not empty
        if re.match(r"^ {1,4}[^\[\s]", line):
            line = line.rstrip()
            # Strip bare URLs that the LLM leaks into prose (not inside [text](url))
            if not re.search(r"\[.+\]\(.+\)", line):
                line = re.sub(r"\s+https?://\S+", "", line).rstrip()
        result.append(line)
    return "\n".join(result)


def markdown_to_html(md):
    """Convert markdown summary to branded HTML with XSS protection."""
    text = html.escape(md)
    text = text.replace("&#x27;", "'")
    text = re.sub(r"\[(.+?)\]\((.+?)\)", _safe_link, text)

    parts = re.split(r"^## (.+)$", text, flags=re.MULTILINE)

    result = []
    i = 1
    while i + 1 < len(parts):
        heading = parts[i].strip()
        content = parts[i + 1]
        i += 2
        result.append(
            f'<section class="section">'
            f'<h2 class="section-heading">{heading}</h2>'
            f'{_parse_section_items(content, heading)}'
            f'</section>'
        )

    return "".join(result)


def _parse_section_items(content, section_title):
    """Parse section content into branded item divs."""
    items = []

    if section_title == "New Versions":
        line = content.strip()
        if line:
            anchor = re.search(r'(<a\b[^>]*>.*?</a>)', line)
            if anchor:
                desc = line[:anchor.start()].strip()
                link = re.sub(r"^<a ", '<a class="item-link" ', anchor.group(1))
                item = '<div class="item">'
                if desc:
                    item += f'<div class="item-desc">{desc}</div>'
                item += link + '</div>'
            else:
                item = f'<div class="item"><div class="item-desc">{line}</div></div>'
            items.append(item)
        return "".join(items)

    for block in [b.strip() for b in re.split(r"\n\s*\n", content) if b.strip()]:
        title = desc = link_html = ""
        for line in [l.strip() for l in block.split("\n") if l.strip()]:
            m = re.match(r"^-\s+(?:\*\*)?(.+?)(?:\*\*)?\s*$", line)
            if m and not title:
                title = re.sub(r"\*\*(.+?)\*\*", r"\1", m.group(1)).strip()
            elif re.match(r"^<a\b", line) and not link_html:
                link_html = re.sub(r"^<a ", '<a class="item-link" ', line, count=1)
            elif not desc:
                desc = line

        if title or desc:
            item = '<div class="item">'
            if title:
                item += f'<div class="item-title">{title}</div>'
            if desc:
                item += f'<div class="item-desc">{desc}</div>'
            if link_html:
                item += link_html
            item += '</div>'
            items.append(item)

    return "".join(items)


def _alert_owner(subject, body):
    """Email the owner (not subscribers) that something needs a look.

    Reads GMAIL_USER + GMAIL_APP_PASSWORD from the environment (loaded by dotenv);
    if they are missing the alert is only logged.
    """
    user = os.environ.get("GMAIL_USER")
    password = (os.environ.get("GMAIL_APP_PASSWORD") or "").replace(" ", "")
    if not (user and password):
        logger.warning("Alert not emailed: GMAIL_USER / GMAIL_APP_PASSWORD missing.")
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = user
    msg["To"] = user
    msg.set_content(body)
    try:
        context = ssl.create_default_context(cafile=certifi.where())
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=context) as server:
            server.login(user, password)
            server.send_message(msg)
        logger.info("Alert emailed to the owner.")
    except Exception as e:  # an alert failure must never stop the digest
        logger.warning(f"Alert failed to send: {e}")


def main():
    parser = argparse.ArgumentParser(description="Generate Claude Code Daily Digest")
    parser.add_argument("--collect", action="store_true", help="Only collect, skip summarize")
    parser.add_argument("--dry-run", action="store_true", help="Collect + summarize, don't write")
    parser.add_argument("--alert-link-test", action="store_true",
                        help="Only email the owner that dev/test_links.mjs failed (run_updates.sh)")
    args = parser.parse_args()

    if args.alert_link_test:
        _alert_owner("Digest: link test failed, nothing published today",
                     "The chat could show a link that is not in the archive, so today's run stopped "
                     "before generating or deploying. Subscribers get a short \"No digest today\" email. "
                     "The failing text and its SEED are in updates.log. To check a fix: node dev/test_links.mjs")
        return

    logger.info("Starting Claude Code Daily Digest generation...")

    # Step 1: Collect from all sources
    logger.info("Collecting updates from all sources...")
    items = collectors.collect_all()
    logger.info(f"Total items collected: {len(items)}")

    # Always-on sources list something every day, even if already published.
    # A zero from one of them means a broken collector: alert on every run, not
    # only on empty days, so other sources' news can't hide it (it did for ten
    # days with Release Notes, Dec 2026).
    silent = [s for s in config.ALWAYS_ON_SOURCES if not any(i["source"] == s for i in items)]
    if silent:
        logger.warning(f"Silent always-on sources: {', '.join(silent)}")
        if not (args.collect or args.dry_run):
            _alert_owner(f"Digest: silent source ({', '.join(silent)})",
                         f"Today's run got 0 items from: {', '.join(silent)}.\n"
                         "These sources always list something, so the collector is probably broken "
                         "(page moved or redesigned). Check updates.log and the source URL in config.py.")

    # Releases with nothing to tell are dropped here, per source and before the
    # version matching below, so an empty GitHub note never hides a changelog entry
    # that does have content. They are not archived: if the notes are filled in
    # later, the release can still be published.
    for item in filter(_is_empty_release, items):
        logger.info(f"Release without content, dropped: {_release_version(item)} ({item['source']})")
    items = [i for i in items if not _is_empty_release(i)]

    # Never publish an item twice. Collectors like the Chase AI blog return their
    # whole index stamped with today's date, and seen_urls.json forgets after 30
    # days, so old posts came back as "new". knowledge.json never expires: any
    # item already archived there has been published before and is dropped here.
    knowledge = _load_knowledge() or []
    published = {_publish_key(entry) for entry in knowledge}
    # A version already published from either source is not published again from the other
    published_versions = {v for v in map(_release_version, knowledge) if v}
    fresh = [i for i in items
             if _publish_key(i) not in published and _release_version(i) not in published_versions]
    logger.info(f"Already published, dropped: {len(items) - len(fresh)}")
    items = fresh

    if args.collect:
        print(json.dumps(items, indent=2, default=str))
        return

    # Nothing new: never publish an empty digest; the site keeps yesterday's.
    # A quiet day (sources answered, all already published) exits QUIET_DAY_EXIT so
    # run_updates.sh sends the short "you're up to date" email. If a source that
    # always lists something came back empty, the day is broken: exit 1, "No digest today" email.
    if not items:
        if silent:
            logger.warning(f"No new items and silent sources ({', '.join(silent)}) — skipping digest and deploy, notice email only.")
            sys.exit(1)
        logger.info("Quiet day: nothing new — skipping digest and deploy, quiet email only.")
        sys.exit(QUIET_DAY_EXIT)

    # Step 2: Select feature items — Chase AI + non-GitHub, non-Chase sources
    seen_urls = _load_seen_urls()

    def _prefer_unseen(pool):
        """Sort pool so unseen items come first, seen items last."""
        return [i for i in pool if i["url"] not in seen_urls] + \
               [i for i in pool if i["url"] in seen_urls]

    chase_sources = {"Chase AI Blog", "Chase AI YouTube"}
    feature_excluded = chase_sources | {"Anthropic Blog", "Anthropic Engineering", "Claude Release Notes", "Docs Changelog", "Hacker News"}
    chase_items = _prefer_unseen([i for i in items if i["source"] in chase_sources])
    other_items = _prefer_unseen([i for i in items if i["source"] not in feature_excluded])
    n_chase = min(2, len(chase_items))
    n_other = min(5 - n_chase, len(other_items))
    selected = chase_items[:n_chase] + other_items[:n_other]
    # Backfill if short
    if len(selected) < 5:
        remaining = 5 - len(selected)
        used = selected[:]
        extra = [i for i in chase_items + other_items if i not in used]
        selected = (selected + extra[:remaining])[:5]
    logger.info(f"Selected {len(selected)} feature items: {n_chase} Chase AI, {n_other} other")

    # Step 2b: Build General News items — only Anthropic Blog + Docs Changelog, never repeat features
    news_sources = {"Anthropic Blog", "Anthropic Engineering", "Docs Changelog", "Claude Release Notes", "Hacker News"}
    selected_urls = {i["url"] for i in selected}
    # Same day: a version already in New Features (GitHub release) skips its changelog entry
    selected_versions = {v for v in map(_release_version, selected) if v}
    news_items = [i for i in items if i["source"] in news_sources and i["url"] not in selected_urls
                  and _release_version(i) not in selected_versions]

    # Pin the 2 most recent Claude Release Notes entries — always shown first in General News
    release_notes_items = [i for i in news_items if i["source"] == "Claude Release Notes"]
    pinned_news = release_notes_items[:2]
    optional_news_pool = [i for i in news_items if i not in pinned_news]
    # Two-tier sort: posts from the last 12 hours (fresh) always surface above older
    # posts, so today's stories aren't buried by yesterday's viral content.
    # Within each tier, rank by engagement score so the most-upvoted rises to the top.
    # Official sources (no score field) get a baseline of 50 to stay competitive.
    official_sources = {"Anthropic Blog", "Anthropic Engineering", "Docs Changelog", "Claude Release Notes"}
    fresh_cutoff = datetime.now(timezone.utc) - timedelta(hours=12)

    def _news_sort_key(item):
        try:
            is_fresh = datetime.fromisoformat(item["date"]) >= fresh_cutoff
        except Exception:
            is_fresh = False
        score = item.get("score", 50 if item["source"] in official_sources else 0)
        return (1 if is_fresh else 0, score)

    optional_news_pool.sort(key=_news_sort_key, reverse=True)
    optional_news = _prefer_unseen(optional_news_pool)
    logger.info(f"General News pool: {len(news_items)} items ({len(pinned_news)} pinned)")

    # Step 3: Summarize with Ollama
    logger.info("Summarizing with LLM model...")
    summary = summarizer.summarize(items, feature_items=selected, news_items=optional_news, pinned_news_items=pinned_news)
    logger.info("Summary generated.")

    # Step 3b: Append New Versions section (deterministic, not LLM-generated)
    latest = collectors.get_latest_github_release()
    if latest and latest["version"]:
        summary += f"\n\n## New Versions\n\nThe latest version of Claude Code is: {latest['version']} [GitHub Releases]({latest['url']})"
    else:
        summary += "\n\n## New Versions\n\nVersion data unavailable."

    # Step 4: Get tip of the day
    tip = get_tip_of_the_day()

    # Step 5: Build digest JSON
    now = datetime.now(timezone.utc)
    digest = {
        "generated_at": now.isoformat(),
        "date_display": now.strftime("%B %d, %Y"),
        "summary_html": markdown_to_html(_ensure_complete_descriptions(summary)),
        "tip": {"command": tip["command"], "description": tip["description"]},
        "item_count": len(items),
    }

    if args.dry_run:
        print(json.dumps(digest, indent=2))
        logger.info("Dry run — not writing file.")
        return

    # Step 6: Write to public/digest.json
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(digest, f, indent=2)

    logger.info(f"Digest written to {OUTPUT_PATH}")
    logger.info(f"Items: {len(items)}, Tip: {tip['command']}")

    # Step 7: Save seen URLs so next run prefers fresh content (features + top news shown to LLM)
    shown_news = pinned_news + optional_news[:5]
    _save_seen_urls(seen_urls, [i["url"] for i in selected + shown_news])

    # Step 8: Archive published items to the permanent knowledge base
    _save_knowledge(selected + shown_news, now.strftime("%Y-%m-%d"))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        logger.exception("Digest generation crashed")
        if len(sys.argv) == 1:  # the daily run, not a manual --collect or --dry-run
            _alert_owner("Digest: generation crashed, nothing published today",
                         f"Today's run stopped with {type(e).__name__}. Nothing was deployed and subscribers "
                         "get a short \"No digest today\" email. The full error is in updates.log.")
        sys.exit(1)
