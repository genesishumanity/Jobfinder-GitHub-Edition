"""LinkedIn runner: broad title recall, then read every listing before judging it.

LinkedIn shows a city even for fully remote roles, so dropping cards by their map
pin threw most of them away unread (2026-12-22: 46 found, 36 discarded). Now the
description is fetched first and location is decided on what the listing says.
"""
import re
import json
import os

import scrape_jobs as jobs
from final_filter import open_to_turkey

_original_search = jobs._linkedin_search
_original_relevant = jobs.linkedin_role_is_relevant

# Adjacent families the candidate explicitly accepts. Keep this broader than the
# final delivery gate: source discovery should maximize recall, while scoring,
# remote/language checks and fit thresholds provide precision later.
_ADJACENT_TITLE_RE = re.compile(
    r"\b(?:motion\s+graphics|post[- ]production|reels?|short[- ]form)\s+(?:editor|producer|artist|lead)\b"
    r"|\bvideo\s+(?:content|production)\s+(?:producer|lead|manager)\b"
    r"|\byoutube\s+(?:producer|editor|production\s+manager)\b|\bproduction\s+manager\b.*\byoutube\b"
    r"|\bai\s+(?:filmmaker|video|content\s+producer|creative\s+producer)\b",
    re.IGNORECASE,
)

# Obvious non-target families should never be rescued by the broad adjacent
# matcher. Existing config exclusions are also respected below.
_HARD_REJECT_RE = re.compile(
    r"\b(?:software|frontend|front-end|backend|back-end|full[- ]?stack|data scientist|"
    r"engineer|engineering|developer|product designer|ux|ui|graphic designer|"
    r"videographer|camera operator|medical|clinical|scientist)\b",
    re.IGNORECASE,
)


def _hourly_relevant(title, company=""):
    if _original_relevant(title, company):
        return True
    if not title or jobs.EXCLUDED_SENIORITY_RE.search(title) or _HARD_REJECT_RE.search(title):
        return False
    return bool(_ADJACENT_TITLE_RE.search(title))


RESULTS_PER_SEARCH = 20


def _hourly_search(terms, lookback_seconds, geos=None, max_results=500):
    # Two guest-result pages (20 cards) worldwide, one page for the narrower
    # regions; more than that gets rate-limited and the run takes too long.
    merged, raw = {}, 0
    for geo in jobs.LINKEDIN_GEOS if geos is None else geos:
        depth = RESULTS_PER_SEARCH if geo.get("location") == "Worldwide" else 10
        found, cards = _original_search(terms, lookback_seconds, geos=[geo], max_results=depth)
        raw += cards
        for job in found:
            merged.setdefault(job["url"], job)
    return list(merged.values()), raw


def load_rejected(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return list(json.load(handle))
    except (OSError, ValueError):
        return []


def read_then_filter(found, known):
    """Fetch descriptions (reusing ones already read), keep reachable or open roles."""
    for job in found:
        old = known.get(job.get("url"))
        if old and old.get("description"):
            job["description"] = old["description"]
            job["salary"] = job.get("salary") or old.get("salary") or "Not listed"
    jobs._enrich_linkedin_postings(found)
    return [j for j in found if jobs.is_target_location(j.get("location", "")) or open_to_turkey(j)]


def main():
    jobs.linkedin_role_is_relevant = _hourly_relevant
    path = os.path.join(jobs.OUTPUT_DIR, "linkedin_jobs.json")
    previous = jobs._load_prev_jobs(path)
    found, raw_cards = _hourly_search(jobs.LINKEDIN_SEARCH_TERMS, jobs.LINKEDIN_LOOKBACK_SECONDS)
    if raw_cards == 0:
        print(f"⛔ LinkedIn returned 0 cards (likely blocked); keeping previous {len(previous)}")
        result = previous
    else:
        # Reading takes seconds per role: skip the ones already read and rejected.
        rejected_path = os.path.join(jobs.OUTPUT_DIR, "linkedin_rejected.json")
        rejected = load_rejected(rejected_path)
        fresh = [j for j in found if j["url"] not in set(rejected)]
        result = read_then_filter(fresh, {j.get("url"): j for j in previous})
        kept = {j["url"] for j in result}
        # An unread role (failed fetch) stays eligible for the next run.
        rejected += [j["url"] for j in fresh if j["url"] not in kept and j.get("description")]
        with open(rejected_path, "w", encoding="utf-8") as handle:
            json.dump(rejected[-1500:], handle)
        print(f"📍 Found {len(found)}, read {len(fresh)}, kept {len(result)} reachable from Türkiye")
    jobs.save_linkedin_results(result)


if __name__ == "__main__":
    main()
