"""LinkedIn runner: broad title recall, then read every listing before judging it.

LinkedIn shows a city even for fully remote roles, so dropping cards by their map
pin threw most of them away unread (2026-12-22: 46 found, 36 discarded). Now the
description is fetched first and location is decided on what the listing says.
"""
import re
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
    # Two guest-result pages (20 cards) per term/geo; more gets rate-limited.
    return _original_search(
        terms,
        lookback_seconds,
        geos=geos,
        max_results=min(int(max_results or RESULTS_PER_SEARCH), RESULTS_PER_SEARCH),
    )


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
        result = read_then_filter(found, {j.get("url"): j for j in previous})
        print(f"📍 Read {len(found)} roles, kept {len(result)} reachable from Türkiye")
    jobs.save_linkedin_results(result)


if __name__ == "__main__":
    main()
