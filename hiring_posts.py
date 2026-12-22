"""Find LinkedIn "we're hiring" posts (not job ads) for video / creative / AI-producer roles.

Many teams hire through LinkedIn posts that never become a job listing, and
LinkedIn itself can't be searched without a login. A web-search provider can:
  * Brave Search API (BRAVE_API_KEY, free ~2000 queries/month), or
  * SerpApi Google (SERPAPI_API_KEY, shared with the Google Jobs watcher;
    skipped when the account is nearly out of searches).
Each hit is filtered on its snippet, deduplicated by URL and sent to Telegram
as a short link card. Nothing is applied to automatically.
"""
import hashlib
import html as html_lib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import telegram_notify as tn

SEEN_PATH = os.path.join("output", "hiring_posts_seen.json")
MAX_PER_RUN = 8
SERPAPI_RESERVE = 15  # leave searches for the Google Jobs watcher

QUERIES = [
    'site:linkedin.com/posts hiring "video editor" remote',
    'site:linkedin.com/posts hiring ("creative producer" OR "AI producer" OR "AI video") remote',
    'site:linkedin.com/posts hiring ("video editor" OR "creative producer") (worldwide OR anywhere OR "work from anywhere")',
]

HIRING = re.compile(r"\b(?:we(?:'|’)?re hiring|we are hiring|now hiring|is hiring|hiring(?: a| an| for)?|open (?:role|position)|join (?:us|our team)|looking for (?:a|an))\b", re.I)
ROLE = re.compile(r"\b(?:video editor|video producer|creative producer|ai producer|ai video|short[- ]form video|post[- ]production|motion designer|ai (?:creative|filmmaker))\b", re.I)
REMOTE = re.compile(r"\b(?:remote|worldwide|anywhere|work from home|global|distributed)\b", re.I)
LI_POST = re.compile(r"^https?://(?:[a-z]{2,3}\.)?linkedin\.com/(?:posts|feed/update|pulse)/", re.I)


def _get(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.load(response)


def search_brave(query, key):
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode(
        {"q": query, "count": 20, "freshness": "pw"})
    data = _get(url, {"X-Subscription-Token": key, "Accept": "application/json"})
    return [{"url": r.get("url", ""), "title": r.get("title", ""), "snippet": r.get("description", "")}
            for r in (data.get("web") or {}).get("results", [])]


def serpapi_left(key):
    try:
        data = _get("https://serpapi.com/account.json?" + urllib.parse.urlencode({"api_key": key}))
        return int(data.get("total_searches_left", data.get("plan_searches_left", 0)))
    except Exception:
        return 0


def search_serpapi(query, key):
    url = "https://serpapi.com/search.json?" + urllib.parse.urlencode(
        {"engine": "google", "q": query, "num": 20, "tbs": "qdr:w", "api_key": key})
    data = _get(url)
    return [{"url": r.get("link", ""), "title": r.get("title", ""), "snippet": r.get("snippet", "")}
            for r in data.get("organic_results", [])]


def post_text(url):
    """Full text of a public post (search snippets cut off the country rules)."""
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/126 Safari/537.36"})
        with urllib.request.urlopen(request, timeout=20) as response:
            page = response.read(1_500_000).decode("utf-8", "replace")
    except Exception:
        return ""
    found = []
    body = re.search(r'"articleBody":("(?:[^"\\]|\\.)*")', page)
    if body:
        try:
            found.append(json.loads(body.group(1)))
        except ValueError:
            pass
    meta = re.search(r'property="og:description" content="([^"]*)"', page)
    if meta:
        found.append(html_lib.unescape(meta.group(1)))
    return max(found, key=len, default="")


def acceptable(hit):
    """True when a hiring post is a genuine role that says it is open to Türkiye."""
    if not LI_POST.search(hit["url"]):
        return False
    body = f"{hit['snippet']}\n{hit.get('text', '')}"
    text = f"{hit['title']} {body}"
    if not (HIRING.search(text) and ROLE.search(text) and REMOTE.search(text)):
        return False
    job = {"title": hit["title"], "description": body, "location": ""}
    return tn.precision_blocked(job) is None


def card(hit):
    esc = lambda v: html_lib.escape(str(v or ""), quote=True)
    snippet = re.sub(r"\s+", " ", hit["snippet"]).strip()[:260]
    title = re.sub(r"\s*\|\s*LinkedIn\s*$", "", hit["title"]).strip()[:120]
    return (f"📣 <b>LinkedIn paylaşımı</b> — {esc(title)}\n"
            f"{esc(snippet)}\n"
            f'👉 <a href="{esc(hit["url"])}">Paylaşımı aç</a> · yorum/DM ile ulaş')


def load_seen():
    try:
        with open(SEEN_PATH, encoding="utf-8") as handle:
            return set(json.load(handle).get("ids", []))
    except (OSError, ValueError):
        return set()


def save_seen(seen):
    os.makedirs("output", exist_ok=True)
    with open(SEEN_PATH, "w", encoding="utf-8") as handle:
        json.dump({"ids": sorted(seen)[-2000:], "updated": datetime.now(timezone.utc).isoformat()}, handle)


def post_id(url):
    return hashlib.sha1(url.split("?")[0].rstrip("/").lower().encode()).hexdigest()[:12]


def collect():
    brave = os.environ.get("BRAVE_API_KEY", "").strip()
    serp = os.environ.get("SERPAPI_API_KEY", "").strip()
    queries = QUERIES
    if brave:
        provider = lambda q: search_brave(q, brave)
    elif serp and serpapi_left(serp) > SERPAPI_RESERVE:
        provider, queries = (lambda q: search_serpapi(q, serp)), QUERIES[:2]
    else:
        print("Hiring posts: no search provider available (set BRAVE_API_KEY, or SerpApi has no spare searches).")
        return []
    hits = []
    for query in queries:
        try:
            hits.extend(provider(query))
        except Exception as exc:
            print(f"  WARNING: search failed: {type(exc).__name__}")
    return hits


def main():
    seen = load_seen()
    sent = checked = read = 0
    for hit in collect():
        pid = post_id(hit["url"]) if hit["url"] else ""
        if not pid or pid in seen:
            continue
        checked += 1
        if not LI_POST.search(hit["url"]):
            continue
        hit["text"] = post_text(hit["url"])
        read += bool(hit["text"])
        if not acceptable(hit):
            continue
        if sent >= MAX_PER_RUN:
            break
        if tn.send(card(hit), html=True):
            sent += 1
            seen.add(pid)
    save_seen(seen)
    print(f"Hiring posts: {checked} new hit(s) checked, {read} read in full, {sent} sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
