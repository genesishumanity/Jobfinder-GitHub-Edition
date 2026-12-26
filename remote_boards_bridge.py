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
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from discovery_lanes import ROLE_TERMS
from final_filter import eligible_location

REMOTE_OK_API = "https://remoteok.com/api"
REMOTIVE_API = "https://remotive.com/api/remote-jobs"
WWR_FEEDS = tuple("https://weworkremotely.com/" + path for path in (
    "remote-jobs.rss",  # newest 100 only; the category feeds go further back
    "categories/remote-sales-and-marketing-jobs.rss", "categories/remote-design-jobs.rss",
    "categories/all-other-remote-jobs.rss"))
DJINNI = "https://djinni.co/jobs/rss/?"
DJINNI_SEARCHES = ("primary_keyword=Video+Editor", "all_keywords=Higgsfield", "all_keywords=Creative+Producer", "all_keywords=AI+video")
DJINNI_MAX_PAGES = 40
# The form says full-time, the text says a gig or a YouTube channel's own editor.
DJINNI_SKIP = re.compile(r"freelance consult|potential full[- ]time|\b\d[\d,.]*\s?[km]?\+?\s+subscribers\b", re.I)
HIMALAYAS_SEARCH = "https://himalayas.app/jobs/api/search?country=TR&q="
HIMALAYAS_TERMS = ("video editor", "video producer", "creative producer", "AI video", "AI producer", "short form video", "filmmaker", "youtube editor", "video content", "creative lead", "AI creative")
JOBICY_API = "https://jobicy.com/api/v2/remote-jobs?count=100&tag="
JOBICY_TAGS = ("video", "video editor", "creative", "ai")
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
    return bool(ROLE_TERMS.search(str(title or "")))


def geo_ok(location_text):
    # Delegate to final_filter's eligible_location — one geography/remote
    # source of truth instead of a second, drifting copy here. As of
    # 2026-09-15, no explicit UK/EU geography proof is required (any remote
    # role is fine, including US-based ones); only an explicit onsite/hybrid
    # tag or an explicit US-only restriction rejects.
    # These boards list remote jobs only, so a country list that happens to name
    # Turkey/Italy/UAE must not be mistaken for an office location.
    return eligible_location({"location": str(location_text or ""), "is_remote": True})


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
        location = str(row.get("location", "") or "Worldwide")
        if not role_matches(title) or not geo_ok(location):
            continue
        jobs.append({
            "company": str(row.get("company", "")).strip(),
            "title": title.strip(),
            "location": location.strip() or "Worldwide",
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
        location = str(row.get("candidate_required_location", "") or "Worldwide")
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
    jobs = {}
    for feed in WWR_FEEDS:
        for job in _wwr_feed(feed):
            jobs.setdefault(job["url"], job)
    return list(jobs.values())


def djinni_job(url, page):
    """Job from a Djinni page; None unless full-time and open to every country."""
    from ats_sweep import plain
    places = [plain(p) for p in re.findall(r'class="location-text">(.*?)</span>', page, re.S)]
    if "Worldwide" not in places or not re.search(r"Employment:\s*Full-?time", page, re.I):
        return None
    data = None
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            found = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(found, dict) and found.get("@type") == "JobPosting":
            data = found
    if not data:
        return None
    if str(data.get("validThrough") or "9999")[:10] < datetime.now(timezone.utc).strftime("%Y-%m-%d"):
        return None
    if DJINNI_SKIP.search(str(data.get("description"))):
        return None
    # Only the pay this job states: the page also shows the average of similar jobs.
    pay = ((data.get("baseSalary") or {}).get("value") or {}) if isinstance(data.get("baseSalary"), dict) else {}
    low, high = pay.get("minValue"), pay.get("maxValue")
    stretch = re.search(r"Considering up to \$(\d+)", page)
    if high and stretch:
        high = max(high, int(stretch.group(1)))
    years = re.search(r"(\d+)\s+years?\s+of\s+experience", plain(page))
    text = plain(data.get("description"))
    if years:
        text += f"\n\nRequired: {years.group(1)}+ years of experience"
    return {
        "company": str((data.get("hiringOrganization") or {}).get("name") or "").strip(),
        "title": str(data.get("title") or "").strip(),
        "location": "Worldwide", "url": url, "direct_url": url,
        "date_posted": str(data.get("datePosted") or "")[:10],
        "salary": f"${low or high}-{high or low}/ay" if low or high else "",
        "job_type": "Full-time", "ats": "Djinni", "description": text[:12000], "is_remote": True,
    }


def fetch_djinni():
    import time
    links = {}
    for search in DJINNI_SEARCHES:
        try:
            root = ET.fromstring(_fetch_text(DJINNI + search) or "")
        except ET.ParseError:
            print(f"  WARNING: Djinni feed unreadable: {search}")
            continue
        for item in root.findall(".//item"):
            if role_matches(item.findtext("title")):
                links[str(item.findtext("link") or "").strip()] = True
    jobs = []
    for url in list(links)[:DJINNI_MAX_PAGES]:
        time.sleep(1)
        job = djinni_job(url, _fetch_text(url) or "") if url.startswith("https://djinni.co/jobs/") else None
        if job:
            jobs.append(job)
    print(f"  Djinni: {len(links)} role matches, {len(jobs)} worldwide full-time")
    return jobs


def _wwr_feed(feed):
    xml_text = _fetch_text(feed)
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
        location = ", ".join(part for part in (country, region) if part) or "Worldwide"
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
    for term in HIMALAYAS_TERMS:
        raw = _fetch_json(HIMALAYAS_SEARCH + urllib.parse.quote(term))
        if not isinstance(raw, dict):
            continue
        for row in raw.get("jobs") or []:
            title = str(row.get("title", ""))
            if (row.get("expiryDate") or now + 1) < now or not role_matches(title):
                continue
            location = ", ".join(row.get("locationRestrictions") or []) or "Worldwide"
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
                "job_type": str(row.get("employmentType") or ""),
                "turkey_ok": True,
                "ats": "Himalayas",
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
    for tag in JOBICY_TAGS:
        raw = _fetch_json(JOBICY_API + urllib.parse.quote(tag))
        if not isinstance(raw, dict):
            continue
        for row in raw.get("jobs") or []:
            title = html.unescape(str(row.get("jobTitle", "")))
            location = str(row.get("jobGeo", "") or "Worldwide")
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


YTJOBS = "https://app.ytjobs.co/api/jobs"
YT_FULL_TIME, YT_VIDEO_EDITING, YT_THUMBNAIL = "3", "1", "3"
YT_TITLE = re.compile(r"produc|video|editor|post[- ]production|shorts|short[- ]form|creative director", re.I)
YT_SKIP = re.compile(r"script ?writer|thumbnail|strategist|launch|clipper|minecraft|roblox|revenue share|channel manager|on-camera|host\b|onlyfans", re.I)
YT_MAX_NEW = 6        # per run, best first, so a backlog never floods Telegram
YT_MIN_YEARLY = 15000  # stated top pay below this is not a living wage
YT_MAX_AGE_DAYS = 35


def yt_candidate(row):
    """Full-time, remote, no country set by the employer, in the target craft."""
    title = str(row.get("jobTitle", ""))
    place = row.get("locationDetails") or {}
    top = row.get("maxSalary") or row.get("minSalary")
    return (str(row.get("jobType")) == YT_FULL_TIME and row.get("locationType") == "Remote"
            and not place.get("countryName") and not row.get("location")
            and str(row.get("functionalArea")) != YT_THUMBNAIL
            and bool(str(row.get("functionalArea")) == YT_VIDEO_EDITING or YT_TITLE.search(title))
            and not YT_SKIP.search(title) and not (top and float(top) < YT_MIN_YEARLY))


def yt_rank(row):
    """Editor/producer/AI roles before creative directors, then stated pay, then the newest."""
    title = str(row.get("jobTitle", ""))
    return (bool(re.search(r"\bai\b|produc|editor", title, re.I)),
            float(row.get("maxSalary") or row.get("minSalary") or 0), int(row["id"]))


def yt_job(row, detail):
    from ats_sweep import plain
    low, high = row.get("minSalary"), row.get("maxSalary")
    month, day, year = str(detail.get("createdAt", "")).split("/")
    return {
        "company": str((row.get("company") or {}).get("name", "")).strip(),
        "title": str(row.get("jobTitle", "")).strip(),
        "location": "Remote",
        "url": f"https://ytjobs.co/job/{row['id']}",
        "direct_url": f"https://ytjobs.co/job/{row['id']}",
        "date_posted": f"{year}-{month}-{day}",
        "salary": f"${low or high:,}-{high or low:,}/yıl" if low or high else "",
        "job_type": "Full-time",
        "turkey_ok": True,
        "ats": "YT Jobs",
        "description": plain(detail.get("htmlContent"))[:6000],
        "is_remote": True,
    }


def use_ytjobs():
    from telegram_notify import CONFIG_PATH, load_json
    return bool(load_json(CONFIG_PATH, {}).get("ytjobs"))


def fetch_ytjobs(previous):
    """YouTube channels hiring their own editors/producers. Returns the still-open
    known roles plus at most YT_MAX_NEW unseen ones."""
    from telegram_notify import domain_blocked, off_mission_role, on_camera_gig_blocked, precision_blocked
    rows, page, last = [], 1, 1
    while page <= last and page <= 10:
        raw = _fetch_json(f"{YTJOBS}?limit=100&page={page}")
        if not isinstance(raw, dict):
            break
        rows += raw.get("data") or []
        last = (raw.get("meta") or {}).get("last_page") or 1
        page += 1
    known = {j["url"]: j for j in previous if j.get("ats") == "YT Jobs"}
    if not rows:  # an outage must not make every known role look new next time
        return list(known.values())
    wanted = sorted(filter(yt_candidate, rows), key=yt_rank, reverse=True)
    jobs, new = [], 0
    for row in wanted:
        url = f"https://ytjobs.co/job/{row['id']}"
        if url in known:
            jobs.append(known[url])
            continue
        if new >= YT_MAX_NEW:
            continue
        detail = _fetch_json(f"{YTJOBS}/{row['id']}")
        if not isinstance(detail, dict):
            continue
        try:
            job = yt_job(row, detail)
            age = (datetime.now(timezone.utc).date() - datetime.fromisoformat(job["date_posted"]).date()).days
        except (KeyError, TypeError, ValueError):
            continue
        if age > YT_MAX_AGE_DAYS or precision_blocked(job) or domain_blocked(job) or off_mission_role(job) or on_camera_gig_blocked(job):
            continue
        jobs.append(job)
        new += 1
    print(f"  YT Jobs: {len(rows)} open, {len(wanted)} wanted, {new} new this run")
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
    djinni_jobs = fetch_djinni()
    previous = {}
    try:
        with open(args.dest_json, encoding="utf-8") as handle:
            previous = json.load(handle)
    except (OSError, json.JSONDecodeError):
        pass
    # Personal YouTube channels: off unless config.json asks for them.
    yt_jobs = fetch_ytjobs([j for j in previous.get("jobs", []) if isinstance(j, dict)]) if use_ytjobs() else []
    jobs_by_url = {}
    for job in remoteok_jobs + remotive_jobs + wwr_jobs + himalayas_jobs + jobicy_jobs + djinni_jobs + yt_jobs:
        if job["url"]:
            jobs_by_url[job["url"]] = job
    jobs = list(jobs_by_url.values())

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
            "djinni_matched": len(djinni_jobs),
            "ytjobs_matched": len(yt_jobs),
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
        "djinni_matched": len(djinni_jobs),
        "matched": len(jobs),
        "new": len(new_jobs),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
