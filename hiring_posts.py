"""Find LinkedIn "we're hiring" posts (not job ads) for video / creative / AI-producer roles.

Many teams hire through LinkedIn posts that never become a job listing, and
LinkedIn itself can't be searched without a login. A web-search provider can:
  * Exa's free hosted search (no key; limited, so a refusal is normal), plus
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
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import telegram_notify as tn

SEEN_PATH = os.path.join("output", "hiring_posts_seen.json")
MAX_PER_RUN = 8
SERPAPI_RESERVE = 15  # leave searches for the Google Jobs watcher

QUERIES = [
    'site:linkedin.com/posts hiring "video editor" remote',
    'site:linkedin.com/posts hiring ("creative producer" OR "AI producer" OR "AI video") remote',
    'site:linkedin.com/posts hiring ("video editor" OR "creative producer") (worldwide OR anywhere OR "work from anywhere")',
]

EXA_URL = "https://mcp.exa.ai/mcp"
EXA_MAX_AGE_DAYS = 21
EXA_QUERIES = [
    "site:linkedin.com/posts we're hiring full-time video editor remote work from anywhere",
    "site:linkedin.com/posts we're hiring full-time creative producer remote work from anywhere",
    "site:linkedin.com/posts hiring AI video creator full-time 100% remote worldwide",
    "site:linkedin.com/posts creative agency founder hiring remote video editor full-time send portfolio email",
    "site:linkedin.com/posts hiring AI creative producer remote full-time ad agency",
]

FREELANCE = re.compile(r"\bfreelanc|#freelanc", re.I)
FULL_TIME = re.compile(r"\bfull[- ]?time\b", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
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


def parse_exa(text, now=None):
    """Exa answers with `Title: / URL: / Published: / Highlights:` blocks; keep the recent ones."""
    oldest = ((now or datetime.now(timezone.utc)) - timedelta(days=EXA_MAX_AGE_DAYS)).date().isoformat()
    hits = []
    for block in re.split(r"\n(?=Title: )", "\n" + text.strip()):
        head, _, body = block.strip().partition("Highlights:")
        fields = dict(re.findall(r"^(Title|URL|Published): *(.*)$", head, re.M))
        if fields.get("URL") and fields.get("Published", "")[:10] >= oldest:
            body = body.split("\n---\n", 1)[-1].strip().removesuffix("---").strip()
            hits.append({"url": fields["URL"], "title": fields.get("Title", ""), "snippet": body})
    return hits


def search_exa(query):
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "web_search_exa", "arguments": {"query": query, "numResults": 15}}}
    request = urllib.request.Request(EXA_URL, json.dumps(body).encode(), {
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read().decode("utf-8", "replace")
    lines = [line[5:] for line in raw.splitlines() if line.startswith("data:")] or [raw]
    answer = json.loads(lines[-1])
    result = answer.get("result") or {}
    text = "\n".join(part.get("text", "") for part in result.get("content", []))
    if "error" in answer or result.get("isError") or "Title: " not in text:
        raise RuntimeError("Exa refused the search")
    return parse_exa(text)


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
    if FREELANCE.search(text) and not FULL_TIME.search(text):
        return False
    job = {"title": hit["title"], "description": body, "location": ""}
    return tn.precision_blocked(job) is None and not tn.required_years_blocked(job)


def card(hit):
    esc = lambda v: html_lib.escape(str(v or ""), quote=True)
    snippet = re.sub(r"\s+", " ", hit["snippet"]).strip()[:260]
    title = re.sub(r"\s*\|\s*LinkedIn\s*$", "", hit["title"]).strip()[:120]
    address = EMAIL.search(f"{hit.get('text', '')} {hit['snippet']}")
    contact = f"\n📧 {esc(address.group(0).rstrip('.'))}" if address else ""
    return (f"📣 <b>LinkedIn paylaşımı</b> — {esc(title)}\n"
            f"{esc(snippet)}\n"
            f'👉 <a href="{esc(hit["url"])}">Paylaşımı aç</a> · yorum/DM ile ulaş{contact}')


def load_seen():
    try:
        with open(SEEN_PATH, encoding="utf-8") as handle:
            return set(json.load(handle).get("ids", []))
    except (OSError, ValueError):
        return set()


def save_seen(seen):
    os.makedirs("output", exist_ok=True)
    with open(SEEN_PATH, "w", encoding="utf-8") as handle:
        json.dump({"ids": sorted(seen), "updated": datetime.now(timezone.utc).isoformat()}, handle)


def post_id(url):
    return hashlib.sha1(url.split("?")[0].rstrip("/").lower().encode()).hexdigest()[:12]


def role_id(hit):
    """Same title and author: a founder and the company often share one job in two posts."""
    return hashlib.sha1(re.sub(r"\W+", " ", hit["title"].lower()).strip().encode()).hexdigest()[:12]


def collect():
    brave = os.environ.get("BRAVE_API_KEY", "").strip()
    serp = os.environ.get("SERPAPI_API_KEY", "").strip()
    hits, queries = [], QUERIES
    for query in EXA_QUERIES:
        try:
            hits.extend(search_exa(query))
        except Exception as exc:
            print(f"  Exa: {type(exc).__name__}, moving on")
        time.sleep(3)
    print(f"  Exa: {len(hits)} recent post(s)")
    if brave:
        provider = lambda q: search_brave(q, brave)
    elif serp and serpapi_left(serp) > SERPAPI_RESERVE:
        provider, queries = (lambda q: search_serpapi(q, serp)), QUERIES[:2]
    else:
        print("Hiring posts: no search provider available (set BRAVE_API_KEY, or SerpApi has no spare searches).")
        return hits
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
        if not pid or pid in seen or role_id(hit) in seen:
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
            seen.update((pid, role_id(hit)))
    save_seen(seen)
    print(f"Hiring posts: {checked} new hit(s) checked, {read} read in full, {sent} sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
