"""Summarize collected updates using Anthropic Sonnet 5 (model set in config.ANTHROPIC_MODEL)."""

import logging
import os
import re

import anthropic
from dotenv import load_dotenv

import config

load_dotenv()

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """Write structured markdown. Group items by category. Do not add a title or heading. Do not ask questions.
For each item use EXACTLY this format:

- **Short Descriptive Title**
  One-line description of what this is about.
  [Read on Platform](url)

Rules:
- Title: MUST be wrapped in **double asterisks** — e.g. **Short Descriptive Title** — 3–6 words describing the content, never the source/platform name, version numbers, or release names
- Description: exactly one sentence, no source name, no copying raw content
- Link: use "Watch on Platform" for YouTube, "Read on Platform" for everything else
- Blank line between items. Use ## for category headings only."""

PLATFORM_MAP = {
    "Chase AI Blog": "Chase AI",
    "Chase AI YouTube": "YouTube",
    "GitHub Releases": "GitHub",
    "Anthropic Blog": "Anthropic",
    "Anthropic Engineering": "Anthropic Engineering",
    "Docs Changelog": "Anthropic Docs",
    "Claude Release Notes": "Anthropic",
    "Tyler Germain Gists": "GitHub",
    "Hacker News": "Hacker News",
    "claude.dev": "claude.dev",
}


def _format_item(item):
    platform = PLATFORM_MAP.get(item["source"], item["source"])
    content = item.get("content", "").strip()
    content_hint = f" | content: {content[:300]}" if content else ""
    return f"- {item['title'][:120]} | {item['url']} | platform: {platform}{content_hint}"


def _name_link_sources(summary, items):
    """Replace the model's generic "Read/Watch on Platform" with the real source.

    The prompt's format example says "Platform" and the model copies it
    literally, so the source name is filled in here, deterministically, from
    each link's URL. Links whose URL is not among the inputs are left as is.
    """
    platform_by_url = {i["url"]: PLATFORM_MAP.get(i["source"], i["source"]) for i in items}

    def _swap(m):
        platform = platform_by_url.get(m.group(2))
        return f"[{m.group(1)} on {platform}]({m.group(2)})" if platform else m.group(0)

    return re.sub(r"\[(Read|Watch) on [^\]]*\]\(([^)\s]+)\)", _swap, summary)


def summarize(items, feature_items=None, news_items=None, pinned_news_items=None):
    """Send collected items to Anthropic Sonnet 5 for summarization.

    feature_items: pre-selected list of exactly 5 items for New Features.
    news_items: optional news pool (Anthropic Blog + Docs Changelog).
    pinned_news_items: items always included in General News regardless of LLM selection.
    items: all collected items (fallback).
    """
    if not items and not feature_items:
        return "No new Claude Code updates found today."

    # Build feature section input (numbered to ensure all are rendered). An empty
    # list means no features today: do not fall back to `items`, or news items get
    # written up twice, once as features and once as news.
    feature_pool = feature_items if feature_items is not None else items
    feature_parts = [f"{n}. {_format_item(i)}" for n, i in enumerate(feature_pool[:5], 1)]
    feature_text = "\n".join(feature_parts)

    # Build General News input
    pinned_pool = pinned_news_items or []
    news_pool = news_items if news_items is not None else []
    pinned_parts = [_format_item(i) for i in pinned_pool]
    optional_parts = [_format_item(i) for i in news_pool[:5]]
    pinned_text = "\n".join(pinned_parts) if pinned_parts else ""
    news_text = "\n".join(optional_parts) if optional_parts else "(no news items available today)"

    if feature_parts:
        features_brief = (
            f"Write a newsletter with two sections in this exact order: New Features, General News.\n\n"
            f"## New Features\n"
            f"Write exactly one entry per numbered item below — all {len(feature_parts)}, in order:\n{feature_text}\n\n"
        )
    else:
        features_brief = (
            "Write a newsletter with one section: General News. "
            "There are no new features today: do not write a New Features section.\n\n"
        )

    user_content = (
        features_brief
        + f"## General News\n"
        + (f"Always include these pinned items first:\n{pinned_text}\n\n" if pinned_text else "")
        + f"Then include up to 4 additional items from below. These are Anthropic/Claude company-level "
        f"announcements — model releases, funding, partnerships, industry news:\n{news_text}\n\n"
        f"For every item follow the 3-line format from the system prompt exactly. "
        f"The title MUST use **double asterisks** and describe the specific content — "
        f"NEVER use a version number or release tag as the title. "
        f"For GitHub release items, read the 'content:' field and name the single most notable feature or fix "
        f"(e.g. **Session Header Added for API Requests**, **VCS Directory Exclusions in Config**). "
        f"Use the 'platform:' label in each item to build the link text."
    )

    try:
        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        response = client.messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=2048,
            # Sonnet 5 runs adaptive thinking by default; disable it so the
            # full token budget goes to the summary and content[0] stays text
            thinking={"type": "disabled"},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_content}],
        )
        all_items = list(items or []) + list(feature_items or []) + list(news_items or []) + list(pinned_news_items or [])
        summary = _name_link_sources(response.content[0].text, all_items)
        logger.info(f"Anthropic summarization complete ({len(summary)} chars)")
        return summary
    except Exception as e:
        # No summary, no edition: the run stops before writing or archiving anything
        logger.error(f"Anthropic summarization failed: {e}")
        raise
