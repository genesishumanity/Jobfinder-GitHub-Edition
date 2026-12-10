"""Free, key-less job boards: Remote OK, Remotive, We Work Remotely, Himalayas, Jobicy.

All three are genuinely free (no signup, no API key) and remote-native, so
there is no IP-block risk the way there is with Glassdoor/Google Jobs
scraping. Output is normalized into the same job schema the rest of
JobFinder uses (title/company/location/url/direct_url/date_posted/salary/
ats/description/is_remote) so it flows through the existing
final_filter.py + telegram_notify.py pipeline unchanged.

Himalayas: the `/jobs/api/search?q=...&country=TR` endpoint does filter (re-verified
2026-09-27, unlike the 2026-09-14 finding for the old feed params): it returns roles
open to Turkey-based candidates, worldwide ones included. It answers an empty or
throttled search with 404, which is treated as "no rows". Jobicy's tag feed is small
but free; both are kept to a handful of requests per run.

Respect each API's own terms: Remotive asks for at most ~4 requests/day and
attribution; Remote OK asks for attribution; WWR is a public RSS feed. This
script is called by .github/workflows/remote_boards_watch.yml on a schedule
sized accordingly.
"""
import argparse
import json
import os
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from discovery_lanes import ROLE_TERMS
from final_filter import eligible_location
import video_mission

REMOTE_OK_API = "https://remoteok.com/api"
REMOTIVE_API = "https://remotive.com/api/remote-jobs"
WWR_RSS = "https://weworkremotely.com/remote-jobs.rss"
HIMALAYAS_SEARCH = "https://himalayas.app/jobs/api/search?country=TR&q="
HIMALAYAS_TERMS = ("creative director", "creative lead", "creative strategist", "brand strategist", "AI creative")
JOBICY_API = "https://jobicy.com/api/v2/remote-jobs?count=100&tag="
JOBICY_TAGS = ("creative", "creative director", "brand")
USER_AGENT = "JobFinderBot/1.0 (+https://github.com/genesishumanity/Jobfinder-GitHub-Edition)"


def _fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"  WARNING: fetch failed for {url}: {type(exc).__name__}: {exc}")
        return None


def _fetch_text(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        print(f"  WARNING: fetch failed for {url}: {type(exc).__name__}: {exc}")
        return None


def role_matches(title):
    return video_mission.role_matches(title) if video_mission.configured() else bool(ROLE_TERMS.search(str(title or "")))


def geo_ok(location_text):
    # Delegate to final_filter's eligible_location — one geography/remote
    # source of truth instead of a second, drifting copy here. As of
    # 2026-09-15, no explicit UK/EU geography proof is required (any remote
    # role is fine, including US-based ones); only an explicit onsite/hybrid
    # tag or an explicit US-only restriction rejects.
    if video_mission.configured():
        # Keep uncertain candidates for review; Telegram still requires proof.
        return video_mission.location_decision({"location": location_text, "is_remote": True}) != "not_remote"
    return eligible_location({"location": str(location_text or "")})


def default_remote_location():
    return "Remote" if video_mission.configured() else "Worldwide"


def fetch_remoteok():
    raw = _fetch_json(REMOTE_OK_API)
    if not isinstance(raw, list) or len(raw) < 2:
        # <2 because RemoteOK's first array element is always a legal notice,
        # not a job — an empty/near-empty response here despite no HTTP/JSON
        # error is the same "green but silently empty" failure mode as
        # Glassdoor/Google Jobs, just without an exception to catch.
        print(f"  WARNING: RemoteOK returned {len(raw) if isinstance(raw, list) else 'non-list'} rows — likely IP-blocked from this runner, not a real empty feed.")
        return []
    print(f"  RemoteOK: {len(raw)} raw rows fetched")
    jobs = []
    for row in raw:
        if not isinstance(row, dict) or not row.get("id") or not row.get("position"):
            continue
        title = str(row.get("position", ""))
        location = str(row.get("location", "") or default_remote_location())
        if not role_matches(title) or not geo_ok(location):
            continue
        jobs.append({
            "company": str(row.get("company", "")).strip(),
            "title": title.strip(),
            "location": location.strip() or default_remote_location(),
            "url": str(row.get("url", "")).strip(),
            "direct_url": str(row.get("apply_url") or row.get("url", "")).strip(),
            "date_posted": str(row.get("date", ""))[:10],
            "salary": _remoteok_salary(row),
            "ats": "RemoteOK",
            "description": str(row.get("description", ""))[:4000],
            "is_remote": True,
        })
    return jobs


def _remoteok_salary(row):
    lo, hi = row.get("salary_min"), row.get("salary_max")
    if lo and hi:
        return f"${lo:,}-${hi:,}"
    return ""


def fetch_remotive():
    # As of 2026-09-14 Remotive's `search`/`category` query params return the
    # same fixed sample regardless of value (their free tier appears to have
    # been throttled down to a token listing). One plain request + client-side
    # filtering, same as RemoteOK, rather than one request per role term —
    # also keeps us well under Remotive's own "max ~4 requests/day" guidance.
    raw = _fetch_json(REMOTIVE_API)
    if not isinstance(raw, dict) or not raw.get("jobs"):
        print(f"  WARNING: Remotive returned no jobs — likely IP-blocked from this runner, not a real empty feed.")
        return []
    print(f"  Remotive: {len(raw.get('jobs', []))} raw rows fetched")
    jobs = []
    for row in raw.get("jobs", []):
        if not isinstance(row, dict):
            continue
        title = str(row.get("title", ""))
        location = str(row.get("candidate_required_location", "") or default_remote_location())
        if not role_matches(title) or not geo_ok(location):
            continue
        jobs.append({
            "company": str(row.get("company_name", "")).strip(),
            "title": title.strip(),
            "location": location.strip(),
            "url": str(row.get("url", "")).strip(),
            "direct_url": str(row.get("url", "")).strip(),
            "date_posted": str(row.get("publication_date", ""))[:10],
            "salary": str(row.get("salary", "")).strip(),
            "ats": "Remotive",
            "description": str(row.get("description", ""))[:4000],
            "is_remote": True,
        })
    return jobs


def fetch_wwr():
    xml_text = _fetch_text(WWR_RSS)
    if not xml_text or len(xml_text) < 1000:
        print(f"  WARNING: WWR RSS came back {'empty' if not xml_text else f'only {len(xml_text)} bytes'} — likely IP-blocked from this runner, not a real empty feed.")
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        print(f"  WARNING: WWR RSS parse failed: {exc}")
        return []
    items = root.findall(".//item")
    print(f"  WWR: {len(items)} raw rows fetched")
    jobs = []
    for item in items:
        raw_title = str(item.findtext("title", "") or "")
        # WWR titles are "Company: Position".
        company, _, title = raw_title.partition(": ")
        if not title:
            title, company = raw_title, ""
        region = str(item.findtext("region", "") or "")
        country = str(item.findtext("country", "") or "")
        location = ", ".join(part for part in (country, region) if part) or default_remote_location()
        link = str(item.findtext("link", "") or "").strip()
        if not link or not role_matches(title) or not geo_ok(location):
            continue
        jobs.append({
            "company": company.strip(),
            "title": title.strip(),
            "location": location,
            "url": link,
            "direct_url": link,
            "date_posted": str(item.findtext("pubDate", "") or "")[:16],
            "salary": "",
            "ats": "WeWorkRemotely",
            "description": str(item.findtext("description", "") or "")[:4000],
            "is_remote": True,
        })
    return jobs


def fetch_himalayas():
    import time
    import urllib.parse
    jobs = []
    now = time.time()
    terms = ("video editor", "creative producer", "video producer", "motion designer", "AI video") if video_mission.configured() else HIMALAYAS_TERMS
    for term in terms:
        raw = _fetch_json(HIMALAYAS_SEARCH + urllib.parse.quote(term))
        if not isinstance(raw, dict):
            continue
        for row in raw.get("jobs") or []:
            title = str(row.get("title", ""))
            if (row.get("expiryDate") or now + 1) < now or not role_matches(title):
                continue
            restrictions = row.get("locationRestrictions") or []
            location = ", ".join(restrictions) or default_remote_location()
            salary = ""
            if row.get("minSalary"):
                salary = f"{row.get('minSalary')}-{row.get('maxSalary')} {row.get('currency') or ''}".strip()
            posted = row.get("pubDate")
            jobs.append({
                "company": str(row.get("companyName", "")).strip(),
                "title": title.strip(),
                "location": location,
                "url": str(row.get("guid") or row.get("applicationLink") or "").strip(),
                "direct_url": str(row.get("applicationLink") or row.get("guid") or "").strip(),
                "date_posted": datetime.fromtimestamp(posted, timezone.utc).strftime("%Y-%m-%d") if posted else "",
                "salary": salary,
                "ats": "Himalayas",
                # This feed is explicitly queried with country=TR.
                "eligible_locations": restrictions or ["Turkey"],
                "description": str(row.get("description", ""))[:4000],
                # country=TR already limits results to roles open to Turkey-based candidates.
                "is_remote": True,
            })
    print(f"  Himalayas: {len(jobs)} matched")
    return jobs


def fetch_jobicy():
    import html
    import urllib.parse
    jobs = []
    tags = ("video", "video editor", "creative producer") if video_mission.configured() else JOBICY_TAGS
    for tag in tags:
        raw = _fetch_json(JOBICY_API + urllib.parse.quote(tag))
        if not isinstance(raw, dict):
            continue
        for row in raw.get("jobs") or []:
            title = html.unescape(str(row.get("jobTitle", "")))
            location = str(row.get("jobGeo", "") or default_remote_location())
            if not role_matches(title) or not geo_ok(location):
                continue
            salary = ""
            if row.get("salaryMin"):
                salary = f"{row.get('salaryMin')}-{row.get('salaryMax')} {row.get('salaryCurrency') or ''}".strip()
            jobs.append({
                "company": str(row.get("companyName", "")).strip(),
                "title": title.strip(),
                "location": location,
                "url": str(row.get("url", "")).strip(),
                "direct_url": str(row.get("url", "")).strip(),
                "date_posted": str(row.get("pubDate", ""))[:10],
                "salary": salary,
                "ats": "Jobicy",
                "description": str(row.get("jobDescription", ""))[:4000],
                "is_remote": True,
            })
    print(f"  Jobicy: {len(jobs)} matched")
    return jobs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dest_json")
    args = parser.parse_args()

    remoteok_jobs = fetch_remoteok()
    remotive_jobs = fetch_remotive()
    wwr_jobs = fetch_wwr()
    himalayas_jobs = fetch_himalayas()
    jobicy_jobs = fetch_jobicy()
    jobs_by_url = {}
    for job in remoteok_jobs + remotive_jobs + wwr_jobs + himalayas_jobs + jobicy_jobs:
        if job["url"]:
            jobs_by_url[job["url"]] = job
    jobs = list(jobs_by_url.values())

    previous = {}
    try:
        with open(args.dest_json, encoding="utf-8") as handle:
            previous = json.load(handle)
    except (OSError, json.JSONDecodeError):
        pass
    previous_urls = {str(j.get("url", "")) for j in previous.get("jobs", []) if isinstance(j, dict)}
    new_jobs = [j for j in jobs if j["url"] not in previous_urls]

    payload = {
        "scraped_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "total": len(jobs),
        "new_count": len(new_jobs),
        "source_health": {
            "remoteok_matched": len(remoteok_jobs),
            "remotive_matched": len(remotive_jobs),
            "wwr_matched": len(wwr_jobs),
            "himalayas_matched": len(himalayas_jobs),
            "jobicy_matched": len(jobicy_jobs),
        },
        "jobs": jobs,
        "new_jobs": new_jobs,
    }
    os.makedirs(os.path.dirname(args.dest_json) or ".", exist_ok=True)
    with open(args.dest_json, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)

    try:
        from scrape_jobs import _merge_into_all_jobs
        _merge_into_all_jobs(jobs)
    except Exception as exc:
        print(f"WARNING: all_jobs merge failed: {type(exc).__name__}: {exc}")

    print(json.dumps({
        "remoteok_matched": len(remoteok_jobs),
        "remotive_matched": len(remotive_jobs),
        "wwr_matched": len(wwr_jobs),
        "himalayas_matched": len(himalayas_jobs),
        "jobicy_matched": len(jobicy_jobs),
        "matched": len(jobs),
        "new": len(new_jobs),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
