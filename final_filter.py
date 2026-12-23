"""Hard delivery gates for Can's remote-first, English-working search (based in Istanbul)."""
import re
import urllib.error
import urllib.request

REMOTE = re.compile(r"\b(remote|work from home|work-from-home|distributed|anywhere|worldwide|global|emea|europe)\b", re.I)
NOT_REMOTE = re.compile(
    r"\b(?:not remote|no remote|non[- ]remote|on[- ]site only|onsite only|office[- ]based only|"
    r"hybrid only|must work (?:from|in) (?:the )?office|remote work (?:is )?not (?:available|offered|permitted))\b",
    re.I,
)
# Structured classification tags (location/workplace_type/work_arrangement
# fields, not free-text description) where a bare "Hybrid"/"Onsite" already
# means the listing IS that — no "only" wording needed there, unlike prose
# where "hybrid" can show up in an unrelated, benign sense.
NOT_REMOTE_TAG = re.compile(r"\b(?:hybrid|on[- ]site|onsite|in[- ]office)\b", re.I)
US_ONLY = re.compile(
    r"\b(?:remote\s*[-,/ ]*\s*(?:us|usa|u\.s\.|united states)\s*only|"
    r"(?:us|usa|u\.s\.|united states)\s*[-,/ ]*\s*(?:only|residents? only|candidates? only)|"
    r"must be (?:based|located|resident) in (?:the )?(?:us|usa|u\.s\.|united states))\b",
    re.I,
)

US_LOCATION = re.compile(
    r"\b(?:us|usa|u\.s\.|united states|united states of america)\b",
    re.I,
)
TARGET_GEO = re.compile(
    r"\b(?:london|united kingdom|uk|amsterdam|netherlands|germany|deutschland|hungary|portugal|spain|europe|european|emea|"
    r"istanbul|i̇stanbul|türkiye|turkiye|turkey)\b",
    re.I,
)
# Can lives in Istanbul but cannot take Turkish local employment (registered
# as working abroad, no local insurance/payroll) — so Istanbul/Türkiye OFFICE or
# hybrid roles are out. Only genuinely remote roles count; "Remote - Türkiye"
# from a foreign employer/contractor setup still passes the remote check below.
# A location field naming these places is an office unless the listing itself
# is tagged remote; a stray "global" in the prose doesn't count.
OFFICE_GEO = re.compile(r"\b(?:istanbul|i̇stanbul|türkiye|turkiye|turkey|ankara|izmir|italy|italia|milan|milano|lombardy|lombardia|rome|roma|dubai|abu dhabi|sharjah|united arab emirates|uae)\b", re.I)
OPEN_GEO = re.compile(r"\b(?:worldwide|anywhere|global|emea|europe|european|international)\b", re.I)


# Google Jobs labels most listings "Anywhere"; the US restriction often lives only in the title.
US_TITLE = re.compile(r"\bremote[\s,/-]*\(?\s*(?:us|usa|u\.s\.|united states)\b|\((?:us|usa|u\.s\.)(?:[\s,/-]*only)?\)", re.I)


# What the listing itself says beats where the company put its map pin: LinkedIn
# ignores its own remote filter for guests and shows a city for fully remote roles.
_CLOSED = r"(?!\s+(?:in|within|across)\s+(?:the\s+)?(?:us\b|usa|u\.s|united|uk\b|eu\b|europe|canada|india|latin|latam|north america|australia|philippines))"
OPEN_TEXT = re.compile(
    r"\banywhere in the world\b|\b(?:work|working|remote|remotely|live|based|be) from (?:literally )?anywhere\b" + _CLOSED + r"|"
    r"\b(?:remote|location)\W{1,4}(?:fully remote\W{1,4}|remote\W{1,4})?(?:worldwide|global(?!\s+(?:team|company|workforce|organi[sz]ation|business|brand))|anywhere)\b" + _CLOSED + r"|"
    r"\bremote (?:worldwide|globally)\b|\b(?:candidates|applicants|applications|hire|hiring|talent)\b[^.\n]{0,40}\b(?:worldwide|globally|any country|around the world|all over the world)\b|"
    r"\bregardless of (?:your )?location\b|\bfrom any country\b",
    re.I,
)
STRONG_REMOTE = re.compile(
    r"\b(?:fully|100%|completely|entirely|permanently)[ -]remote\b|\b(?:is|as) (?:a )?(?:full[- ]time,? )?remote (?:role|position|job|opportunity)\b|"
    r"\bremote (?:role|position|job|opportunity)\b|\bremote[- ]first\b|\b(?:location|work ?place|work mode)\W{1,4}remote\b|"
    r"\bwork(?:ing)? (?:fully |100% )?remotely\b|\(remote\)|\bfull[- ]time,? remote\b|\bremote,? full[- ]time\b",
    re.I,
)
TURKEY = re.compile(r"istanbul|i̇stanbul|türkiye|turkiye|turkey|ankara|antalya|izmir", re.I)
TURKISH_TEXT = re.compile(r"(?<!['’])\b(?:ve|için|ile|bir|olarak|deneyim\w*|arıyoruz|aranan|nitelikler|tercihen|çalışma|ekibimiz\w*|başvuru)\b", re.I)
_REGIONS = {
    "europe": "albania|armenia|austria|belgium|bosnia|bulgaria|croatia|cyprus|czechia|czech republic|denmark|estonia|finland|france|georgia|germany|greece|hungary|ireland|italy|kosovo|latvia|lithuania|malta|moldova|montenegro|netherlands|north macedonia|norway|poland|portugal|romania|serbia|slovakia|slovenia|spain|sweden|switzerland|ukraine|united kingdom",
    "asia": "bangladesh|india|indonesia|japan|kazakhstan|malaysia|nepal|pakistan|philippines|singapore|sri lanka|thailand|vietnam",
    "mena_africa": "algeria|egypt|ghana|israel|jordan|kenya|lebanon|morocco|nigeria|qatar|saudi arabia|senegal|south africa|tunisia|united arab emirates",
    "latam": "argentina|bolivia|brazil|chile|colombia|costa rica|ecuador|el salvador|guatemala|honduras|mexico|panama|paraguay|peru|uruguay|venezuela",
}
_REGION_RE = {name: re.compile(rf"\b(?:{words})\b", re.I) for name, words in _REGIONS.items()}


# Office or hybrid work described in prose, often next to a "work from anywhere"
# perk that only covers a few weeks a year (Surfshark, 2026-12-22).
HYBRID_TEXT = re.compile(
    r"\bremote days? (?:per|a|each) week\b|\bdays? (?:per|a|each|/) ?week (?:in|at|from) (?:the|our) (?:\w+ )?office\b|"
    r"\b(?:in|at|from) (?:the|our) (?:\w+ )?office (?:\w+ ){0,3}days?\b|\bhybrid (?:work|role|position|model|schedule|setup)\w*\b|"
    # "one work-from-home day each week plus 20 extra remote days" (Orbio World, 2026-12-23)
    r"\b(?:work[- ]from[- ]home|wfh|home[- ]office) days? (?:per|a|each|every|/) ?(?:week|month)\b|"
    r"\b\d+ (?:\w+ )?(?:remote|wfh|work[- ]from[- ](?:home|anywhere)) (?:days|weeks)\b|"
    r"\b\d+ (?:days|weeks) (?:(?:a|per|each) year )?(?:of )?(?:remote work|work(?:ing)?[- ]from[- ]anywhere)\b",
    re.I,
)


# "5+ years of professional video editing", "at least 5 years' experience"; "2-5 years" asks for 2.
REQUIRED_YEARS = re.compile(
    r"\b(\d{1,2})\s*(?:\+|(?:-|–|to)\s*\d{1,2}\+?)?\s*(?:years?|yrs?)\b['’]?\s*(?:\+\s*)?(?:of\s+)?(?:[\w/&,-]+\s+){0,5}?"
    r"(?:experience|editing|leadership|producing|production|working|managing|leading)\b", re.I)
OWN_HISTORY = re.compile(r"\b(?:we|our|we've|company|founded|agency|over the (?:last|past))\b[^.\n]{0,40}$|\b(?:nice to have|bonus|preferred|a plus)\b[^.\n]{0,40}$", re.I)


def required_years(job):
    """The most years of experience the listing asks for, 0 when it names none."""
    text = re.sub(r"<[^>]+>", " ", str(job.get("description", "")))
    return max((int(m.group(1)) for m in REQUIRED_YEARS.finditer(text)
                if int(m.group(1)) <= 20 and not OWN_HISTORY.search(text[max(0, m.start() - 60):m.start()])), default=0)


def countries_in(text):
    return {m.lower() for rx in _REGION_RE.values() for m in rx.findall(str(text or ""))}


def multi_country(location):
    """Same remote role advertised in 4+ countries on 2+ continents. Not proof that
    Türkiye is accepted; it only counts when Türkiye is named or the text is open."""
    hits = {name: {m.lower() for m in rx.findall(str(location or ""))} for name, rx in _REGION_RE.items()}
    return sum(map(len, hits.values())) >= 4 and sum(bool(v) for v in hits.values()) >= 2


def says_remote(job):
    return job.get("is_remote") is True or bool(
        STRONG_REMOTE.search(f"{job.get('title', '')}\n{job.get('description', '')}")
        or OPEN_TEXT.search(f"{job.get('title', '')}\n{job.get('description', '')}"))


def open_to_turkey(job):
    """Positive evidence that someone living in Türkiye can take this remote role."""
    location = str(job.get("location", ""))
    if OPEN_TEXT.search(f"{job.get('title', '')}\n{job.get('description', '')}"):
        # "We hire globally" at a company with a London office says nothing unless the job is remote.
        text = f"{job.get('title', '')}\n{location}\n{job.get('work_arrangement', '')}\n{job.get('description', '')}"
        return job.get("is_remote") is True or not countries_in(location) or bool(
            re.search(r"\bremote|\banywhere\b|\bdistributed team|\bwork from home", text, re.I))
    return says_remote(job) and bool(TURKEY.search(location))


# A bare "Anywhere" is not here on purpose: Google Jobs prints it on US-only roles.
OPEN_PLACE = re.compile(r"\b(?:worldwide|global|emea|anywhere in the world|middle east|mena)\b", re.I)


def turkey_evidence(job):
    """No card without proof: the text or location is open, or the source itself
    says so (turkey_ok: a board's own Türkiye filter / no country set by the employer)."""
    place = f"{job.get('location', '')} {job.get('work_arrangement', '')}"
    return bool(job.get("turkey_ok") or open_to_turkey(job) or OPEN_PLACE.search(place)
                or TURKEY.search(place) and REMOTE.search(place))


def non_latin(job):
    """Listing written in Cyrillic/Arabic etc.: expects a speaker without saying so."""
    letters = [c for c in str(job.get("description", "")) if c.isalpha()]
    return len(letters) > 100 and sum(ord(c) > 0x36F for c in letters) > 0.3 * len(letters)


def turkish_local(job):
    """A listing written in Turkish is a local employer (local payroll: not possible)."""
    return len(TURKISH_TEXT.findall(str(job.get("description", "")))) >= 8


LOCAL_LANGUAGE_REQUIRED = re.compile(
    r"\b(?:native|fluent|professional|working|full|business|c1|c2)\s+"
    r"(?:german|deutsch|dutch|nederlands|hungarian|magyar|portuguese|português|spanish|español|french|français)\b|"
    r"\b(?:german|deutsch|dutch|nederlands|hungarian|magyar|portuguese|português|spanish|español|french|français)\s+"
    r"(?:required|mandatory|essential|is required|is mandatory|c1|c2)\b",
    re.I,
)

# Some boards publish the whole listing in German without ever saying
# "German required". Those used to slip through the explicit-requirement gate
# above. Keep this detector conservative: strong German phrases win immediately;
# otherwise require a clear German-vs-English stop-word majority in a
# reasonably-sized listing.
_GERMAN_JOB_PHRASES = (
    "wir suchen", "deine aufgaben", "ihre aufgaben", "dein profil", "ihr profil",
    "was wir bieten", "das bieten wir", "du bringst", "sie bringen", "bewirb dich",
    "jetzt bewerben", "berufserfahrung", "abgeschlossenes studium", "kenntnisse in",
    "verantwortlich für", "unser team", "unser unternehmen", "deine rolle",
)
_GERMAN_WORDS = {
    "aber", "als", "auch", "auf", "aus", "bei", "bist", "das", "dein", "deine",
    "dem", "den", "der", "des", "die", "du", "durch", "ein", "eine", "einen",
    "einer", "für", "im", "in", "ist", "mit", "nach", "oder", "sich", "sie",
    "sind", "sowie", "und", "unser", "unsere", "von", "vor", "wir", "wird",
    "zu", "zum", "zur", "über",
}
_ENGLISH_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "is", "of", "on", "or", "our", "that", "the", "this", "to", "we", "will",
    "with", "you", "your",
}


def _looks_german(text):
    lowered = str(text or "").casefold()
    if not lowered:
        return False

    phrase_hits = sum(1 for phrase in _GERMAN_JOB_PHRASES if phrase in lowered)
    if phrase_hits >= 2:
        return True

    words = re.findall(r"[a-zà-ÿ]+", lowered)
    if len(words) < 20:
        return False

    german_hits = sum(1 for word in words if word in _GERMAN_WORDS)
    english_hits = sum(1 for word in words if word in _ENGLISH_WORDS)
    umlaut_hits = sum(lowered.count(char) for char in "äöüß")

    return (
        german_hits >= 10 and german_hits >= max(english_hits * 1.25, 10)
    ) or (
        german_hits >= 7 and umlaut_hits >= 3 and german_hits > english_hits
    )


def eligible_location(job):
    location_text = " ".join(str(job.get(key, "")) for key in ("location", "workplace_type", "work_arrangement"))
    text = " ".join([location_text, str(job.get("remote", "")), str(job.get("description", ""))])
    # No explicit UK/Europe geography proof required (dropped 2026-09-15) —
    # any country/region is fine, including the US, as long as it's genuinely
    # remote and not restricted to residents of somewhere Can isn't. The
    # earlier hard TARGET_GEO requirement was blocking too much real volume;
    # reject only explicit exclusionary signals below, not the absence of a
    # UK/EU city name.
    if US_ONLY.search(text) or US_TITLE.search(str(job.get("title", ""))):
        return False
    if OFFICE_GEO.search(location_text) and not (says_remote(job) or REMOTE.search(location_text)):
        return False
    if NOT_REMOTE.search(text):
        return False
    if NOT_REMOTE_TAG.search(location_text):
        return False
    # A remote role whose only stated geography is the US can't be taken from Italy.
    location_only = str(job.get("location", ""))
    if US_LOCATION.search(location_only) and not (OPEN_GEO.search(text) or TARGET_GEO.search(location_only) or open_to_turkey(job)):
        return False
    # Require remote evidence in the listing text, OR let an explicit approved
    # city/country in the location field itself stand in for it — a listing
    # based in London/Berlin/Madrid etc. shouldn't be dropped just because the
    # word "remote" never appears, as long as it isn't flagged onsite-only above.
    return (
        job.get("is_remote") is True
        or bool(REMOTE.search(text))
        or bool(TARGET_GEO.search(location_text))
    )


_LOCAL_LANGUAGE_PHRASES = {
    "spanish": (
        "buscamos", "requisitos", "funciones", "qué ofrecemos", "se requiere",
        "experiencia en", "incorporación", "salario bruto", "nuestro equipo",
    ),
    "hungarian": (
        "feladatok", "elvárások", "munkavégzés helye", "amit kínálunk",
        "jelentkezés", "tapasztalat", "munkaviszony", "csapatunk",
    ),
    "portuguese": (
        "procuramos", "requisitos", "responsabilidades", "o que oferecemos",
        "experiência", "candidatura", "nossa equipa", "salário",
    ),
    "dutch": (
        "wij zoeken", "jouw verantwoordelijkheden", "wat bieden wij",
        "werkervaring", "solliciteer", "ons team", "salaris",
    ),
    "french": (
        "nous recherchons", "vos missions", "profil recherché",
        "ce que nous offrons", "expérience", "postulez", "notre équipe",
    ),
}

def _looks_local_language(text):
    lowered = str(text or "").casefold()
    if not lowered:
        return False
    for phrases in _LOCAL_LANGUAGE_PHRASES.values():
        if sum(1 for phrase in phrases if phrase in lowered) >= 3:
            return True
    return False

def language_blocked(job):
    text = " ".join(str(job.get(key, "")) for key in ("title", "description", "requirements"))
    return (
        bool(LOCAL_LANGUAGE_REQUIRED.search(text))
        or _looks_german(text)
        or _looks_local_language(text)
    )


# Job boards (Indeed especially) rarely 404 an expired listing — they serve
# a normal 200 OK page saying the posting is gone, so a status-only check
# missed this entirely. Found live 2026-09-17: Can reported most Indeed
# links "don't open"; auditing real delivered URLs directly from this
# environment showed Indeed 401s every direct request regardless of
# headers (bot/IP-reputation gate, not a per-listing signal — can't be used
# to judge individual links), but the more common real-world case is a
# same-domain viewer that resolves fine yet shows this expired-posting text.
# Keyed on the exact "no longer available" phrasing job boards actually use
# (EN/DE, since de.indeed.com is in rotation) — deliberately not on generic
# words like "expired" that a live posting's own body text could contain.
DEAD_LISTING_TEXT = re.compile(
    r"this job (?:posting )?(?:is no longer available|has expired)|"
    r"job no longer available|"
    r"no longer accepting applications|"
    r"this position has been filled|"
    r"this job is closed|"
    r"diese stellenanzeige ist nicht mehr verfügbar|"
    r"diese position (?:ist|wurde) (?:bereits )?besetzt",
    re.I,
)


def dead_link(job):
    url = str(job.get("direct_url") or job.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return True
    request = urllib.request.Request(url, method="GET", headers={"User-Agent": "Mozilla/5.0 JobFinder link check"})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            if response.status in (404, 410):
                return True
            if response.status == 200:
                body = response.read(200_000).decode("utf-8", errors="replace")
                return bool(DEAD_LISTING_TEXT.search(body))
            return False
    except urllib.error.HTTPError as exc:
        return exc.code in (404, 410)
    except Exception:
        # Network/rate-limit uncertainty (including bot-detection 401/403
        # that blocks our own request regardless of the listing's real
        # state) is not proof of a dead listing.
        return False
