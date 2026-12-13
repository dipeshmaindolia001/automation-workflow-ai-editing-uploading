"""Targeted internet researcher & free story-image downloader for JEE/NEET/Mentskool.

Sources (all $0, no API keys required):
- Reddit JSON: r/JEENEETards, r/MEDICOreTARDS (real student questions & viral pain points)
- Google News RSS (en-IN): latest JEE Main, JEE Advanced, NEET-UG, NTA updates & topper stories
- Wikimedia Commons & Openverse APIs: royalty-free photos for `image_card` scenes
"""

from __future__ import annotations

import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import requests

HEADERS = {"User-Agent": "MentskoolCloudBot/1.0 (educational-automation; contact@mentskool.com)"}


def fetch_reddit_questions(exam: str = "Both", limit: int = 12) -> list[dict[str, str]]:
    """Fetch top recent student questions/discussions from JEE/NEET subreddits."""
    subreddits = ["JEENEETards"]
    if exam.upper() == "NEET":
        subreddits = ["MEDICOreTARDS", "JEENEETards"]

    results: list[dict[str, str]] = []
    for sub in subreddits:
        try:
            url = f"https://www.reddit.com/r/{sub}/hot.json?limit={limit}"
            resp = requests.get(url, headers=HEADERS, timeout=10)
            if not resp.ok:
                continue
            children = resp.json().get("data", {}).get("children", [])
            for ch in children:
                d = ch.get("data", {})
                if d.get("stickied") or d.get("over_18"):
                    continue
                title = str(d.get("title", "")).strip()
                selftext = str(d.get("selftext", "")).strip()[:240]
                score = int(d.get("score", 0))
                if len(title) < 15:
                    continue
                results.append(
                    {
                        "source": f"r/{sub}",
                        "title": title,
                        "snippet": selftext,
                        "score": str(score),
                        "url": f"https://reddit.com{d.get('permalink', '')}",
                    }
                )
        except Exception:
            continue
    return results[:10]


def fetch_google_news_india(exam: str = "Both", limit: int = 8) -> list[dict[str, str]]:
    """Fetch targeted Indian JEE/NEET/NTA/IIT/AIIMS news & topper stories via Google News RSS."""
    if exam.upper() == "JEE":
        q = "JEE Main OR JEE Advanced OR IIT topper strategy 2027"
    elif exam.upper() == "NEET":
        q = "NEET UG OR AIIMS OR NTA NEET strategy topper"
    else:
        q = "JEE Main OR NEET UG OR NTA IIT AIIMS aspirant"

    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(q)}&hl=en-IN&gl=IN&ceid=IN:en"
    items: list[dict[str, str]] = []
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        if not resp.ok:
            return []
        root = ET.fromstring(resp.text)
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            link = (item.findtext("link") or "").strip()
            if title:
                items.append({"source": "GoogleNews-IN", "title": title, "pub_date": pub_date, "url": link})
    except Exception:
        pass
    return items


def gather_research_context(pillar: str, exam: str) -> str:
    """Gather targeted live context for Viral / Story / Reddit pillars."""
    p_low = pillar.lower()
    if p_low not in ("viral", "story", "reddit", "custom"):
        return ""

    lines: list[str] = []
    reddit_posts = fetch_reddit_questions(exam=exam)
    if reddit_posts:
        lines.append("LIVE STUDENT QUESTIONS / PAIN POINTS (Reddit):")
        for post in reddit_posts[:5]:
            snip = f" — {post['snippet']}" if post["snippet"] else ""
            lines.append(f"- [{post['source']} | ▲{post['score']}] {post['title']}{snip}")

    news_items = fetch_google_news_india(exam=exam)
    if news_items:
        lines.append("\nLIVE INDIAN EXAM NEWS & STORIES (Google News IN):")
        for n in news_items[:5]:
            lines.append(f"- {n['title']} ({n['pub_date']})")

    return "\n".join(lines)


def _download_image(url: str, dest: Path) -> bool:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=12, stream=True)
        if not resp.ok:
            return False
        ctype = resp.headers.get("content-type", "")
        if "image" not in ctype:
            return False
        data = resp.content
        if len(data) < 12_000 or len(data) > 6_000_000:
            return False
        dest.write_bytes(data)
        return True
    except Exception:
        return False


def fetch_story_images(queries: list[str], dest_dir: Path, max_images: int = 3) -> list[Path]:
    """Download up to max_images royalty-free photos from Wikimedia Commons / Openverse."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    downloaded: list[Path] = []
    seen_urls: set[str] = set()

    for idx, raw_q in enumerate(queries):
        if len(downloaded) >= max_images:
            break
        q = re.sub(r"[^a-zA-Z0-9\s]", " ", raw_q).strip() or "university campus library study"

        # 1. Try Openverse (no key required)
        try:
            ov_resp = requests.get(
                "https://api.openverse.org/v1/images/",
                params={"q": q, "page_size": 5, "license_type": "commercial,modification"},
                headers=HEADERS,
                timeout=10,
            )
            if ov_resp.ok:
                for res in ov_resp.json().get("results", []):
                    img_url = res.get("url")
                    if not img_url or img_url in seen_urls:
                        continue
                    seen_urls.add(img_url)
                    out_p = dest_dir / f"story_{len(downloaded)}.jpg"
                    if _download_image(img_url, out_p):
                        downloaded.append(out_p)
                        break
        except Exception:
            pass

        if len(downloaded) > idx:
            continue

        # 2. Fallback: Wikimedia Commons image search
        try:
            wm_resp = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query",
                    "generator": "search",
                    "gsrsearch": f"{q} filetype:bitmap",
                    "gsrnamespace": 6,
                    "gsrlimit": 5,
                    "prop": "imageinfo",
                    "iiprop": "url|mime",
                    "iiurlwidth": 1080,
                    "format": "json",
                },
                headers=HEADERS,
                timeout=10,
            )
            if wm_resp.ok:
                pages = (wm_resp.json().get("query") or {}).get("pages", {})
                for page in pages.values():
                    info = (page.get("imageinfo") or [{}])[0]
                    img_url = info.get("thumburl") or info.get("url")
                    if not img_url or img_url in seen_urls:
                        continue
                    seen_urls.add(img_url)
                    out_p = dest_dir / f"story_{len(downloaded)}.jpg"
                    if _download_image(img_url, out_p):
                        downloaded.append(out_p)
                        break
        except Exception:
            pass

    return downloaded
