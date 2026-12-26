"""Bounded, free remote-first query expansion. No model calls or inferred work authorization."""
import re
from datetime import datetime, timezone

REMOTE = re.compile(r"\b(remote|work from home|work-from-home|distributed|anywhere|worldwide|global|emea|europe)\b", re.I)
LOCAL_ALIASES = re.compile(
    r"\b(london|amsterdam|germany|deutschland|hungary|magyarország|portugal|spain|españa|"
    r"berlin|munich|münchen|hamburg|frankfurt|cologne|köln|düsseldorf|stuttgart|budapest|"
    r"lisbon|lisboa|porto|madrid|barcelona|valencia|sevilla|seville|malaga|málaga|"
    r"istanbul|i̇stanbul|türkiye|turkiye|turkey)\b",
    re.I,
)
US_ONLY = re.compile(
    r"\b(?:remote\s*[-,/ ]*\s*(?:us|usa|u\.s\.|united states)\s*only|"
    r"(?:us|usa|u\.s\.|united states)\s*[-,/ ]*\s*(?:only|residents? only|candidates? only))\b",
    re.I,
)

# Role families (2026-12-19 pivot): video editor, creative/video producer and
# AI producer, full-time remote (Can lives in Istanbul but cannot take Turkish local jobs). The old creative-strategy /
# creative-director / brand-strategist families were retired on purpose; they
# were the previous (Dubai-era) mission and no longer match what is wanted.
ADJACENT_TERMS = [
    "video editor", "senior video editor", "ai video editor", "short form video editor",
    "video producer", "creative producer", "ai producer", "ai video producer",
    "ai creative producer", "post production editor",
]

# Shared title-match regex for the three approved role families. Search
# queries for LinkedIn/Indeed/Google Jobs are already narrowed to these
# terms (config.json), but those platforms' own search relevance is fuzzy
# and can surface off-mission titles anyway — this regex is the hard
# title-level check applied at delivery time to close that gap, on top of
# the soft keyword-weighted fit score.
_WORD_GAP_STEMS = {}
# Titles must name a video/creative discipline: "Generative AI Engineer" and
# "AI Lead Generation" stay out, and "copy/text/photo editor" never matches
# because "editor" only counts directly after "video".
_ROLE_TERM_PATTERNS = {
    "video editor": r"\b(?:video|film|reels?|short[- ]form)\s+edit(?:or|ors|ing)\b",
    "senior video editor": r"\bsenior\s+video\s+edit(?:or|ing)\b",
    "ai video editor": r"\bai\s+video\s+edit(?:or|ing)\b",
    "short form video editor": r"\bshort[- ]form\s+video\b",
    "video producer": r"\bvideo\s+produc(?:er|tion\s+(?:lead|manager|producer))\b",
    "creative producer": r"\b(?:creative|content|digital)\s+producer\b",
    "ai producer": r"\bai\s+produc(?:er|ing|tion)\b",
    "ai video producer": r"\bai[- ]?(?:generated\s+)?video\b",
    "ai creative producer": r"\bai\s+(?:creative|artist|filmmaker|content\s+(?:creator|producer|lead))\b",
    "post production editor": r"\bpost[- ]production\b",
    "generative ai creative": r"\b(?:generative\s+ai|gen\s?ai)\s+(?:creative|artist|video|filmmaker|content|producer)\w*",
}
# Titles accepted at delivery without adding "<title> remote" search queries.
DELIVERY_ONLY_TERMS = [
    "generative ai creative", "motion graphics editor", "video editörü", "video kurgu",
    "kreatif prodüktör", "yaratıcı yapımcı", "editor, video", "video content producer", "youtube producer", "creative lead",
    "ad video editor", "ai motion designer",
]
_EXTRA_PATTERNS = {
    "motion graphics editor": r"\bmotion\s+graphics?\s+(?:editor|artist)\b",
    "editor, video": r"\beditor\b[\s,/-]+\bvideo\b",
    "creative lead": r"\bcreative\s+(?:design\s+)?(?:team\s+)?lead\b|\blead\s+creative\b",
    "youtube producer": r"\byoutube\s+(?:video\s+)?(?:producer|editor|production\s+manager)\b|\bproduction\s+manager\b.{0,5}\byoutube\b",
    "video content producer": r"\bvideo\s+content\s+(?:producer|lead|editor|creator)\b",
    "ad video editor": r"\b(?:ads?|ugc|creative|performance|social|content)\s+(?:ads?\s+|video\s+|content\s+)?editor\b(?=.*\b(?:ads?|ugc|video|ai|creative)\b)|\b(?:ads?|ugc)\s+editor\b",
    # A plain motion designer is another craft; one who makes AI or ad videos is not.
    "ai motion designer": r"\bmotion\s+(?:graphics?\s+)?designer\b(?=.*\b(?:ai|video|ads?)\b)|\b(?:ai|video)\b[^|]*\bmotion\s+(?:graphics?\s+)?designer\b",
}
_ROLE_TERM_PATTERNS.update(_EXTRA_PATTERNS)
ROLE_TERMS = re.compile(
    "|".join(
        _ROLE_TERM_PATTERNS.get(t) or _WORD_GAP_STEMS.get(t, re.escape(t))
        for t in ADJACENT_TERMS + DELIVERY_ONLY_TERMS
    ),
    re.I,
)

FALSE_NEGATIVE_EXCLUDES = {
    "customer success", "project coordinator", "account director", "account lead",
    "client partner", "brand manager", "campaign manager",
}

# Keep every hourly board scan small. One rotating adjacent family is added per
# hour so coverage grows through the day without hammering public endpoints.
CORE_REMOTE_TERMS = [
    "video editor remote",
    "senior video editor remote",
    "ai video editor remote",
    "short form video editor remote",
    "video producer remote",
    "creative producer remote",
    "ai producer remote",
    "ai video producer remote",
    "ai creative producer remote",
    "post production editor remote",
]
# Query-diversity variants of the approved roles (not new roles — each
# phrase still matches ROLE_TERMS, so nothing extra gets past the hard
# delivery gate; this just changes what each platform's search relevance
# surfaces per hour). One group active per hourly slot.
ROTATING_REMOTE_TERM_GROUPS = [
    ["social video editor remote", "ai filmmaker remote"],
    ["video editor full time remote", "generative ai video remote"],
    ["content producer video remote", "reels editor remote"],
    ["motion graphics editor remote", "ai content producer remote"],
]


# No local geos: Can cannot take Turkish local employment, so only global /
# regional remote lanes are searched (2026-12-19).
LOCAL_GEOS = {"linkedin": [], "indeed": [], "google_jobs": []}


def _is_local_geo(geo):
    return False


def target_location(location):
    """Remote-first seed selection; reject only an explicit US-only label."""
    text = str(location or "")
    return bool(REMOTE.search(text) or LOCAL_ALIASES.search(text)) and not US_ONLY.search(text)


def _append_geo(config, source, geo):
    locations = config.setdefault("locations", {}).setdefault(source, [])
    signature = tuple(sorted((str(k), str(v).lower()) for k, v in geo.items()))
    existing = {
        tuple(sorted((str(k), str(v).lower()) for k, v in item.items()))
        for item in locations if isinstance(item, dict)
    }
    if signature not in existing:
        locations.append(geo)


def _append_terms(config, source, terms):
    current = config.setdefault("search_terms", {}).setdefault(source, [])
    merged = []
    seen = set()
    for term in list(current) + list(terms):
        value = str(term)
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            merged.append(value)
    config["search_terms"][source] = merged


def _prepare_remote_first(config):
    """Repair known source/config drift and widen discovery without paid APIs."""
    locations = config.setdefault("locations", {})

    # python-jobspy accepts UK / United Kingdom, not the legacy GB alias.
    for source in ("indeed", "google_jobs"):
        for geo in locations.get(source, []):
            if isinstance(geo, dict) and str(geo.get("country", "")).strip().lower() == "gb":
                geo["country"] = "UK"

    # Keep discovery restricted to the configured UK/European locations.

    target = config.setdefault("target_geography", {})
    target["require_remote"] = True
    target["exclude_us"] = True
    target_locations = target.setdefault("locations", [])
    for item in ():
        if item not in target_locations:
            target_locations.append(item)

    terms = config.setdefault("location_filter", {}).setdefault("terms", [])
    for item in ():
        if item not in terms:
            terms.append(item)

    # Repair role families that had previously been accidentally blacklisted.
    keywords = config.setdefault("keywords", {})
    excludes = keywords.setdefault("exclude", [])
    keywords["exclude"] = [x for x in excludes if str(x).casefold() not in FALSE_NEGATIVE_EXCLUDES]
    includes = keywords.setdefault("include", [])
    keywords["include"] = list(dict.fromkeys(includes + ADJACENT_TERMS))

    # Keep the complete intent available when discovery lanes are disabled (and
    # for tests/manual runs). The enabled production path below replaces these
    # with a much smaller rotating set before scraper constants are initialized.
    if config.get("discovery_lanes", {}).get("append_remote_terms", True):
        remote_adjacent = [f"{term} remote" for term in ADJACENT_TERMS]
        for source in ("linkedin", "indeed", "glassdoor", "google_jobs", "ziprecruiter"):
            _append_terms(config, source, remote_adjacent)

    # (No local geos: remote-only search.)
    for source, geos in LOCAL_GEOS.items():
        for geo in geos:
            _append_geo(config, source, geo)

    profile = config.setdefault("profile", {})
    profile.setdefault("subtitle", "Remote worldwide · Video / Creative / AI Producer")
    return config


def _bounded_geos(config, slot):
    """Always scan global Remote plus one rotating region instead of every geo."""
    locations = config.setdefault("locations", {})

    indeed = [g for g in locations.get("indeed", []) if isinstance(g, dict)]
    worldwide = next((g for g in indeed if str(g.get("country", "")).casefold() == "worldwide"), None)
    regional = [
        g for g in indeed
        if str(g.get("location", "")).casefold() == "remote"
        and str(g.get("country", "")).casefold() != "worldwide"
    ]
    picked = []
    if worldwide:
        picked.append(worldwide)
    if regional:
        picked.append(regional[slot % len(regional)])
    picked += [g for g in indeed if _is_local_geo(g) and g not in picked]
    if picked:
        locations["indeed"] = picked

    linkedin = [g for g in locations.get("linkedin", []) if isinstance(g, dict)]
    global_remote = next((g for g in linkedin if str(g.get("location", "")).casefold() == "remote"), None)
    li_regional = [g for g in linkedin if g is not global_remote and not _is_local_geo(g)]
    picked = []
    if global_remote:
        picked.append(global_remote)
    if li_regional:
        picked.append(li_regional[slot % len(li_regional)])
    picked += [g for g in linkedin if _is_local_geo(g)]
    if picked:
        locations["linkedin"] = picked


def expand_config(config, jobs=(), slot=None):
    """Repair remote discovery and rotate bounded query/geo lanes hourly."""
    config = _prepare_remote_first(config)
    slot = int(datetime.now(timezone.utc).timestamp() // 3600) if slot is None else slot
    settings = config.get("discovery_lanes", {})
    if not settings.get("enabled"):
        return config

    seeds = [
        j for j in jobs
        if target_location(j.get("location", ""))
        and re.search(r"creative|brand strateg|campaign strateg|concept|innovation|technologist|ai", str(j.get("title", "")), re.I)
    ]
    text = " ".join(str(j.get("description", "")) for j in seeds).lower()
    phrases = settings.get("description_phrases", [])
    evidenced = [
        p for p in phrases
        if p.lower().removesuffix(" remote").removesuffix(" creative").removesuffix(" strategist") in text
    ]
    # The focused mode deliberately adds no inferred/company expansion.
    extra = []

    # Cap the active query set. This replaces the large cumulative lists created
    # above, preventing hundreds of JobSpy/LinkedIn calls in a single hour.
    rotating = ROTATING_REMOTE_TERM_GROUPS[slot % len(ROTATING_REMOTE_TERM_GROUPS)]
    active_terms = list(dict.fromkeys(CORE_REMOTE_TERMS + rotating + extra))
    for source in ("linkedin", "indeed", "glassdoor", "google_jobs", "ziprecruiter"):
        config.setdefault("search_terms", {})[source] = active_terms.copy()

    _bounded_geos(config, slot)

    import query_metrics
    query_metrics.EXPERIMENTS.update(extra)

    # Explicit Google queries otherwise bypass search_terms entirely. Keep only
    # a bounded rotating set instead of the old city × title matrix.
    queries = config.setdefault("google_jobs", {}).setdefault("queries", [])
    config["google_jobs"]["queries"] = [
        f"{term} jobs" for term in active_terms[:10]
    ]

    print("Discovery lanes:", {
        "extra_queries": extra,
        "seed_count": len(seeds),
        "description_evidence": evidenced,
        "slot": slot,
        "mode": "remote-first-bounded",
        "active_terms": len(active_terms),
        "linkedin_geos": len(config.get("locations", {}).get("linkedin", [])),
        "indeed_geos": len(config.get("locations", {}).get("indeed", [])),
    })
    return config
