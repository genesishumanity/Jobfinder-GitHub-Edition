"""Full sweep of public company career boards (no login, no API key).

Greenhouse, Lever and Ashby publish every open role as JSON, and Workable has a
public cross-company search. The older CareerOps lane sampled a random ~9% of
the directory per run; this checks every known board and keeps only the target
roles. Boards that no longer exist are remembered and skipped.

Company directory: github.com/Feashliaa/job-board-aggregator (same as CareerOps).
"""
import argparse
import html as html_lib
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from discovery_lanes import ROLE_TERMS

DIRECTORY = "https://raw.githubusercontent.com/Feashliaa/job-board-aggregator/main/data/{}_companies.json"
BOARDS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
}
WORKERS = {"greenhouse": 10, "lever": 8, "ashby": 12}
WORKABLE = "https://jobs.workable.com/api/v1/jobs?"
WORKABLE_TERMS = ("creative producer", "video editor", "AI video", "video producer", "AI producer")
# Companies that make many video ads but are missing from the directory (each checked 2026-12-26).
EXTRA_SLUGS = {"ashby": ("aios", "uplane", "universe", "115ventures", "sintra", "headway", "Rosabella", "whiskeylibrary")}
UA = {"User-Agent": "Mozilla/5.0 (compatible; job-board-reader)", "Accept": "application/json"}
DEAD_PATH = os.path.join("output", "ats_dead_boards.json")
DEST = os.path.join("output", "ats_sweep_jobs.json")
MAX_AGE_DAYS = 45
BUDGET_SECONDS = 840  # a throttling board host must not hold up delivery


NOT_MEDIA = re.compile(r"automotive|attendant|technician|inspector|mechanic", re.I)  # car dealers' "post production"


def is_role(title):
    return bool(ROLE_TERMS.search(title or "")) and not NOT_MEDIA.search(title)


def get_json(url, timeout=20, tries=3, wait=2):
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
        time.sleep(wait * (attempt + 1))


def plain(markup):
    text = html_lib.unescape(html_lib.unescape(str(markup or "")))
    text = re.sub(r"<(?:br|/p|/li|/h\d|/div)[^>]*>", "\n", text, flags=re.I)
    return re.sub(r"[ \t\xa0]+", " ", re.sub(r"<[^>]+>", " ", text)).strip()


def iso_day(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, timezone.utc).strftime("%Y-%m-%d")
    return str(value or "")[:10]


def make(ats, company, title, location, url, posted, description, remote=None, job_type=""):
    """remote: True/False when the board states it, None when it doesn't."""
    return {
        "company": str(company or "").strip(), "title": str(title or "").strip(),
        "location": str(location or "").strip(), "url": url, "direct_url": url,
        "date_posted": iso_day(posted), "salary": "", "ats": ats,
        "description": description, "job_type": str(job_type or ""),
        "is_remote": remote, "work_arrangement": {True: "remote", False: "on-site"}.get(remote, ""),
    }


def _tag(value):
    value = str(value or "").lower().replace("_", "-")
    if "remote" in value:
        return True
    return False if ("site" in value or "hybrid" in value or "office" in value) else None


def parse_board(ats, slug, data):
    """Target-role jobs from one board response."""
    out = []
    if ats == "greenhouse":
        for j in data.get("jobs", []):
            if is_role(j.get("title", "")):
                detail = get_json(BOARDS[ats].format(slug) + f"/{j['id']}")
                out.append(make("Greenhouse", j.get("company_name") or slug, j["title"],
                                (j.get("location") or {}).get("name"), j.get("absolute_url"),
                                j.get("first_published") or j.get("updated_at"), plain(detail.get("content"))))
    elif ats == "lever":
        for j in data if isinstance(data, list) else []:
            if is_role(j.get("text", "")):
                cat = j.get("categories") or {}
                places = cat.get("allLocations") or [cat.get("location")]
                body = "\n".join([j.get("descriptionPlain") or ""]
                                 + [f"{x.get('text')}\n{plain(x.get('content'))}" for x in j.get("lists", [])]
                                 + [j.get("additionalPlain") or ""])
                out.append(make("Lever", slug, j["text"], ", ".join(p for p in places if p), j.get("hostedUrl"),
                                j.get("createdAt"), body, _tag(j.get("workplaceType")), cat.get("commitment")))
    elif ats == "ashby":
        for j in data.get("jobs", []):
            if j.get("isListed") is not False and is_role(j.get("title", "")):
                places = [j.get("location")] + [s.get("location") for s in j.get("secondaryLocations") or []]
                remote = _tag(j.get("workplaceType"))
                if remote is None and j.get("isRemote") is True:
                    remote = True
                out.append(make("Ashby", slug, j["title"], ", ".join(p for p in places if p), j.get("jobUrl"),
                                j.get("publishedAt"), j.get("descriptionPlain") or plain(j.get("descriptionHtml")),
                                remote, re.sub(r"(?<=[a-z])(?=[A-Z])", "-", j.get("employmentType") or "")))
    return out


def sweep(ats, dead, limit=0):
    known = [s for s in get_json(DIRECTORY.format(ats)) if isinstance(s, str)]
    slugs = [s for s in dict.fromkeys([*EXTRA_SLUGS.get(ats, ()), *known]) if s not in dead]
    random.shuffle(slugs)  # if time runs out, a different part is skipped next run
    slugs = slugs[:limit] if limit else slugs
    deadline = time.monotonic() + BUDGET_SECONDS
    stats, jobs, gone = Counter(boards=len(slugs)), [], []

    def one(slug):
        if time.monotonic() > deadline:
            return slug, [], "skipped_time"
        try:
            return slug, parse_board(ats, slug, get_json(BOARDS[ats].format(urllib.parse.quote(slug)))), None
        except urllib.error.HTTPError as exc:
            return slug, [], exc.code
        except Exception as exc:
            return slug, [], type(exc).__name__

    with ThreadPoolExecutor(WORKERS[ats]) as pool:
        for slug, found, error in pool.map(one, slugs):
            jobs.extend(found)
            if error:
                stats[f"err_{error}"] += 1
                if error == 404:
                    gone.append(slug)
            else:
                stats["ok"] += 1
    stats["role_matches"] = len(jobs)
    print(f"  {ats}: {dict(stats)}", flush=True)
    return jobs, gone, stats


def workable():
    jobs, seen = [], set()
    for term in WORKABLE_TERMS:
        token = ""
        for _ in range(5):
            query = {"query": term, "workplace": "remote", "limit": 20}
            if token:
                query["pageToken"] = token
            try:
                time.sleep(8)  # the public search throttles bursts
                data = get_json(WORKABLE + urllib.parse.urlencode(query), tries=4, wait=25)
            except Exception as exc:
                print(f"  WARNING: workable '{term}': {type(exc).__name__} {getattr(exc, 'code', '')}")
                break
            for j in data.get("jobs", []):
                if j.get("id") in seen or not is_role(j.get("title", "")):
                    continue
                seen.add(j.get("id"))
                body = "\n".join(plain(j.get(k)) for k in ("description", "requirementsSection", "benefitsSection"))
                jobs.append(make("Workable", (j.get("company") or {}).get("title"), j["title"],
                                 ", ".join(p for p in j.get("locations") or [] if p != "TELECOMMUTE"), j.get("url"), j.get("created"), body,
                                 _tag(j.get("workplace")), j.get("employmentType")))
            token = data.get("nextPageToken")
            if not token:
                break
    print(f"  workable: {len(jobs)} role matches", flush=True)
    return jobs


def fresh(job, today=None):
    try:
        posted = datetime.strptime(job["date_posted"], "%Y-%m-%d").date()
    except ValueError:
        return True
    return posted >= (today or datetime.now(timezone.utc).date()) - timedelta(days=MAX_AGE_DAYS)


def merge(jobs):
    """One card per role: the same job is often posted once per country."""
    from final_filter import TURKEY
    groups = {}
    for job in jobs:
        if job["url"] and fresh(job):
            groups.setdefault((job["company"].casefold(), job["title"].casefold()), []).append(job)
    merged = []
    for rows in groups.values():
        rows.sort(key=lambda j: (not TURKEY.search(j["location"]), j["is_remote"] is not True, j["url"]))
        places = list(dict.fromkeys(j["location"] for j in rows if j["location"]))
        merged.append({**rows[0], "location": ", ".join(places), "key_location": "ats"})
    return merged


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ats", default="greenhouse,lever,ashby,workable")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--dest", default=DEST)
    args = parser.parse_args()
    try:
        with open(DEAD_PATH, encoding="utf-8") as handle:
            dead = json.load(handle)
    except (OSError, ValueError):
        dead = {}
    names = args.ats.split(",")
    jobs, health = [], {}
    with ThreadPoolExecutor(4) as pool:
        futures = {n: pool.submit(sweep, n, set(dead.get(n, [])), args.limit) for n in names if n in BOARDS}
        extra = pool.submit(workable) if "workable" in names else None
        for name, future in futures.items():
            try:
                found, gone, stats = future.result()
            except Exception as exc:
                print(f"::warning::{name} sweep failed: {type(exc).__name__}: {exc}")
                health[name] = {"failed": type(exc).__name__}
                continue
            jobs += found
            health[name] = dict(stats)
            # A mass 404 means the API moved, not that every company closed.
            if len(gone) < stats["boards"] * 0.8:
                dead[name] = sorted(set(dead.get(name, [])) | set(gone))
        if extra:
            found = extra.result()
            jobs += found
            health["workable"] = {"role_matches": len(found)}
    unique = merge(jobs)
    os.makedirs("output", exist_ok=True)
    with open(args.dest, "w", encoding="utf-8") as handle:
        json.dump({"scraped_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                   "total": len(unique), "source_health": health, "jobs": unique, "new_jobs": unique}, handle, ensure_ascii=False, indent=1)
    if not args.limit:
        with open(DEAD_PATH, "w", encoding="utf-8") as handle:
            json.dump(dead, handle)
    print(f"ATS sweep: {len(jobs)} role matches, {len(unique)} distinct from the last {MAX_AGE_DAYS} days")
    if not any(h.get("ok") for h in health.values()):
        print("::warning::ATS sweep reached no company boards; treat this run as degraded.")


if __name__ == "__main__":
    main()
