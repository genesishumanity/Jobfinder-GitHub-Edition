"""Remote creative roles open to Türkiye, read from freehire's public job API.

freehire collects postings from company career boards and says when each one was
last seen open, so dead and recycled listings can be dropped. The API needs no key
for personal, non-commercial use. Listings are read fresh by daily_pick.py and are not
stored in this repository.
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import telegram_notify as tn
from final_filter import OPEN_PLACE, TURKEY, countries_in, language_blocked, open_to_turkey

API = "https://freehire.me/api/v1/agent/jobs/search?"
UA = {"User-Agent": "personal-job-search/1.0", "Accept": "application/json"}
QUERIES = ("video editor", "video producer", "creative producer", "creative lead", "ai video",
           "ai creative", "ai producer", "content producer", "performance creative", "motion designer")
# These have their own watcher here.
SKIP_SOURCES = {"linkedin", "himalayas", "weworkremotely", "remotive"}
MAX_AGE_DAYS = 45
LAST_SEEN_DAYS = 14

ROLE = re.compile(
    r"\b(?:video|film|reels?|short[- ]form|youtube)\b.{0,25}\b(?:editor|producer|lead|creator)\b|\beditor\b.{0,6}\bvideo\b|"
    r"\b(?:creative|content|ai|post)\s+producer\b|\bcreative\b.{0,16}\bproducer\b|\bcreative\s+(?:design\s+)?(?:team\s+)?lead\b|\blead\s+creative\b|"
    r"\bai\s+(?:creative|artist|filmmaker|video)\b|\bcreative\s+director\b|\bpost[- ]production\b|\bfilmmaker\b", re.I)
SKIP_TITLE = re.compile(
    r"\b(?:videographer|copy\w*|designer|engineer|developer|strategist(?!.*producer)|game|ugc|intern(?:ship)?|junior|assistant|coordinator|"
    r"director of|account|sales|marketing manager|mandarin|marathi|tamil|kannada|hindi|telugu)\b", re.I)
# A place in the location field that leaves Türkiye out ("Latin America (Remote)").
OTHER_REGION = re.compile(r"latin america|latam|north america|asia|apac|africa|united states|usa?\b|canada|india|philippines|australia", re.I)
# Europe-wide hiring often takes a contractor in Istanbul, but not always: the card says so.
EUROPE = re.compile(r"\b(?:based |located )?(?:anywhere|remote(?:ly)?) (?:in|within|across) europe\b|\bacross europe\b", re.I)
EU_PERMIT = re.compile(r"\b(?:eu|european union|eea) (?:citizen\w*|passport|work permit|residen\w+)|right to work in (?:the )?(?:eu\b|european)", re.I)
WORLDWIDE_COUNTRIES = 120  # freehire lists this many only for a posting open everywhere
# Jobgether opens every posting with the places it accepts; that list beats the prose below it.
ACCEPTED = re.compile(r"the offer is available from: *([^\n.]{0,400})", re.I)
ACCEPTED_TR = re.compile(r"\bemea\b|\bmiddle east\b|\bworldwide\b|\banywhere\b|\bturkey\b|t[uü]rkiye", re.I)
BASED_ELSEWHERE = re.compile(r"\bbased in (?:latam|latin america|the philippines|india|the us\b|asia)", re.I)


def fetch(query, offset=0):
    url = API + urllib.parse.urlencode({
        "q": query, "work_mode": "remote", "countries": "tr", "posted_within_days": MAX_AGE_DAYS,
        "limit": 100, "offset": offset, "description_format": "text"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as response:
                return json.load(response).get("data") or []
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503) or attempt == 2:
                print(f"  WARNING: freehire HTTP {exc.code} for {query!r}")
                return []
            time.sleep(int(exc.headers.get("Retry-After") or 10 * (attempt + 1)))
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            print(f"  WARNING: freehire {type(exc).__name__} for {query!r}")
            time.sleep(3)
    return []


def days_old(value, now=None):
    try:
        then = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return 9999
    return ((now or datetime.now(timezone.utc)) - then) / timedelta(days=1)


def reachable(row):
    """The employer names Türkiye, says 'anywhere', or hires across Europe/EMEA/worldwide."""
    place = str(row.get("location") or "")
    text = str(row.get("description") or "")
    if TURKEY.search(place):
        return True
    accepted = ACCEPTED.search(text)
    if accepted and not ACCEPTED_TR.search(accepted.group(1)):
        return False
    if BASED_ELSEWHERE.search(text):
        return False
    if open_to_turkey(to_job(row, False)):
        return not (OTHER_REGION.search(place) or countries_in(place)) or bool(OPEN_PLACE.search(place))
    if OPEN_PLACE.search(place) or europe_wide(row):
        return True
    return place.strip().lower() in ("", "remote") and len(row.get("countries") or []) >= WORLDWIDE_COUNTRIES


def europe_wide(row):
    place, text = str(row.get("location") or ""), str(row.get("description") or "")
    named = re.fullmatch(r"\W*(?:remote\W*)?europe(?:\W*remote)?\W*", place, re.I)
    stated = place.strip().lower() in ("", "remote") and EUROPE.search(text)
    return bool((named or stated) and "tr" in (row.get("countries") or []) and not EU_PERMIT.search(text))


def to_job(row, turkey_ok=True):
    extra = row.get("enrichment") or {}
    low, high = extra.get("salary_min"), extra.get("salary_max")
    pay = ""
    if low or high:
        pay = f"{low or high:,}-{high or low:,} {extra.get('salary_currency') or ''}/{extra.get('salary_period') or 'year'}"
    link = row.get("apply_url") or row.get("url") or f"https://freehire.me/jobs/{row['public_slug']}"
    return {
        "company": str(row.get("company") or "").strip(), "title": str(row.get("title") or "").strip(),
        "location": "Avrupa geneli, Türkiye'yi sor" if europe_wide(row) else str(row.get("location") or "") or "Remote", "url": link, "direct_url": link,
        "date_posted": str(row.get("posted_at") or "")[:10], "salary": pay,
        "job_type": extra.get("employment_type") or row.get("employment_type") or "",
        "ats": f"freehire / {row.get('source') or 'company'}", "description": str(row.get("description") or "")[:6000],
        "is_remote": True, "turkey_ok": turkey_ok, "key_location": "ats",
        "verified_live": True,  # freehire saw it open within LAST_SEEN_DAYS
    }


def wanted(row, now=None):
    title = str(row.get("title") or "")
    if row.get("closed_at") or row.get("source") in SKIP_SOURCES or not ROLE.search(title) or SKIP_TITLE.search(title):
        return False
    if days_old(row.get("posted_at"), now) > MAX_AGE_DAYS or days_old(row.get("last_seen_at"), now) > LAST_SEEN_DAYS:
        return False
    if not reachable(row):
        return False
    job = to_job(row)
    return not (tn.precision_blocked(job) or tn.gig_marketplace_blocked(job) or tn.domain_blocked(job) or language_blocked(job))


def rank(row):
    """Türkiye named first, then agencies, then the newest."""
    agency = (row.get("enrichment") or {}).get("company_type") == "agency" or re.search(
        r"\b(?:ad|ads|advertising|marketing|creative) agency\b", str(row.get("description") or ""), re.I)
    return bool(TURKEY.search(str(row.get("location") or ""))), bool(agency), str(row.get("posted_at") or "")


def collect():
    """Every suitable role open right now, best first."""
    rows = {}
    with ThreadPoolExecutor(3) as pool:  # well under the API's 300 requests a minute
        for page in pool.map(lambda args: fetch(*args), [(q, offset) for offset in (0, 100) for q in QUERIES]):
            rows.update({row["public_slug"]: row for row in page if row.get("public_slug")})
    if not rows:
        print("::warning::freehire returned nothing")
    good = sorted((row for row in rows.values() if wanted(row)), key=rank, reverse=True)
    print(f"freehire: {len(rows)} read, {len(good)} suitable")
    return [to_job(row) for row in good]


if __name__ == "__main__":
    for found in collect():
        print("  +", found["title"], "|", found["company"], "|", found["location"][:60], "|", found["salary"], "|", found["date_posted"])
