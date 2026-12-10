"""Can's Istanbul editing mission. Make location eligibility evidence-based."""
import html
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

NAME = "istanbul_video"
ROOT = Path(__file__).resolve().parent

TERMS = (
    "video editor", "video content editor", "video producer", "creative producer",
    "post production editor", "motion designer", "ai video designer", "ai video editor", "ai video creator",
    "video editörü", "video kurgu", "kurgu editörü", "video yapımcısı", "creative video producer",
    "short-form content producer", "motion graphics designer", "ai creator",
)
QUERIES = (
    "video editor remote", "video content editor remote", "creative producer remote",
    "video producer remote", "video editörü uzaktan", "video kurgu uzaktan",
)
ROTATING = (
    ("motion graphics designer remote", "ai video designer remote"),
    ("short-form video editor remote", "real estate video editor remote"),
    ("post production editor remote", "video producer freelance"),
)

ROLE = re.compile(
    r"\b(?:video\s+(?:(?:content|advertising|ad)\s+)?(?:edit(?:or|ing|oru)|producer|kurg[uü]|yapimcisi)|"
    r"creative\s+(?:video\s+|content\s+)?producer|"
    r"post[- ]production\s+(?:editor|producer)|"
    r"motion(?:\s+graphics?)?\s+designer|(?:gen(?:erative)?\s+)?ai\s+(?:video\s+(?:designer|creator)|creator\s*/\s*editor)|"
    r"short[- ]form\s+content\s+producer|kurgu\s+editoru)\b"
)
OFF_MISSION = re.compile(r"\b(?:intern(?:ship)?|stajyer|software engineer|camera operator only)\b")
TURKEY = re.compile(r"\b(?:turkey|turkiye|istanbul|ankara|izmir|antalya|bursa)\b")
GLOBAL = re.compile(r"\b(?:worldwide|anywhere|work from anywhere|global remote|remote global|all countries|any country)\b")
GLOBAL_PROSE = re.compile(
    r"\b(?:work (?:remotely )?from anywhere|(?:remote|hiring|candidates|open to applicants)"
    r"\s*(?:[-:/,]\s*)?(?:from\s+)?(?:worldwide|anywhere|globally)|"
    r"(?:globally|worldwide)\s+(?:remote|applications accepted)|any country|all countries)\b"
)
REMOTE = re.compile(r"\b(?:remote|uzaktan|evden|work[- ]from[- ]home|home[- ]office|wfh|distributed)\b")
NO_REMOTE = re.compile(
    r"\b(?:hybrid|hibrit|on[- ]?site|onsite|in[- ]office|ofisten|yuz yuze)\b"
)
NO_REMOTE_PROSE = re.compile(
    r"\b(?:not remote|no remote|remote work is not (?:available|permitted)|"
    r"(?:this (?:role|position) is|role is)\s+(?:hybrid|on[- ]?site|office[- ]based)|"
    r"(?:hybrid|on[- ]?site|office[- ]based) (?:only|role)|must work (?:from|in) the office|"
    r"\d+\s*days?\s*(?:(?:a|per)\s*week\s*)?(?:in (?:the )?office|on[- ]?site))\b"
)
REMOTE_PROSE = re.compile(
    r"\b(?:(?:this|the) (?:role|job|position) is (?:fully )?remote|"
    r"fully remote|100\s*%?\s*remote|remote (?:role|position|contract|work|from|first)|"
    r"can work remotely|remote working|working remotely|"
    r"uzaktan (?:calis\w*|tam zamanli)|tamamen uzaktan|home[- ]office|work[- ]from[- ]home)\b"
)
FOREIGN_GEO = re.compile(
    r"\b(?:european union|eu|eea|europe|uk|united kingdom|england|united states|u\.s\.a?\.?|us|usa|"
    r"canada|mexico|latin america|latam|australia|new zealand|dubai|uae|united arab emirates|"
    r"egypt|cairo|saudi arabia|india|pakistan|philippines|south africa|"
    r"germany|netherlands|spain|portugal|france|italy|poland|ukraine|romania|brazil)\b"
)
GEO_PREFIX = re.compile(
    r"\b(?:eligible (?:countries|locations)|locations?|(?:work|working) location|countries(?: eligible)?|"
    r"where you(?:'ll| will) work|job location)\s*:\s*|"
    r"\b(?:must (?:currently )?(?:be (?:based|located|resident)|reside|live)|"
    r"hiring|only (?:hiring|accepting applicants)|(?:applicants?|candidates?) (?:based|located)|"
    r"open to (?:applicants?|candidates?)|you(?: are| must be) (?:based|located)|"
    r"(?:remote role|remote position|this role|this position) (?:is )?(?:based|located)|remote)\s+(?:in|from)\s+(?:the\s+)?"
)
GEO_SUFFIX = re.compile(
    r"\b(?:authorized|authorised|right) to work in (?:the )?(?:us|u\.s\.?|usa|united states|uk|united kingdom|eu|european union|canada)\b|"
    r"\b(?:us|u\.s\.?|usa|united states|uk|united kingdom|eu|european union|eea|canada|australia|"
    r"egypt|india|philippines|portugal|spain|south africa)\s+(?:only|residents only|candidates only)\b"
)
BLOCK_TURKEY = re.compile(r"\b(?:exclud(?:e[sd]?|ing)|except|not available in)\s+(?:the country of )?(?:turkey|turkiye)\b")
REGION_SCOPE = re.compile(r"\b(?:anywhere|worldwide)\s+(?:in|within)\s+([^\n.;]+)")
TR_CODE = re.compile(r"(?:^|[,;])\s*tr\s*(?=$|[,;])")


def clean(value):
    if isinstance(value, (list, tuple, set)):
        value = ", ".join(map(str, value))
    value = html.unescape(str(value or ""))
    value = re.sub(r"</(?:p|div|li|h[1-6])>|<br\s*/?>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    value = unicodedata.normalize("NFKD", value.casefold().replace("ı", "i"))
    return "".join(c for c in value if not unicodedata.combining(c))


def enabled(config):
    return config.get("profile", {}).get("mission") == NAME


@lru_cache(maxsize=1)
def configured():
    try:
        return enabled(json.loads((ROOT / "config.json").read_text(encoding="utf-8-sig")))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def role_matches(title):
    title = clean(title)
    return bool(ROLE.search(title)) and not OFF_MISSION.search(title)


def location_decision(job):
    """Return turkey/worldwide only with proof. Keep uncertain roles out of alerts."""
    location = clean(job.get("location"))
    allowed = clean(job.get("eligible_locations") or job.get("countries"))
    mode = " ".join(clean(job.get(k)) for k in ("work_arrangement", "workplace_type"))
    title = clean(job.get("title"))
    description = clean(job.get("description"))
    declared = " ".join((location, mode, title))
    text = "\n".join((location, allowed, title, description))

    if NO_REMOTE.search(declared) or NO_REMOTE_PROSE.search(description):
        return "not_remote"
    if BLOCK_TURKEY.search(text) or GEO_SUFFIX.search(text):
        return "country_restricted"
    for scope in REGION_SCOPE.findall(text):
        if FOREIGN_GEO.search(scope) and not TURKEY.search(scope):
            return "country_restricted"
    allowed_turkey = bool(TURKEY.search(allowed) or TR_CODE.search(allowed))
    explicit_turkey = bool(TURKEY.search(location + " " + title) or TR_CODE.search(location) or allowed_turkey)
    for match in GEO_PREFIX.finditer(description):
        # The rest of this eligibility clause, not mentions of offices/markets elsewhere.
        rest = description[match.end():match.end()+245]
        clause = re.split(r"[\r\n;!?]|\.(?=\s)|\s+(?:job type|employment type|department|salary|working hours)\s*:", rest, maxsplit=1)[0]
        has_turkey = bool(TURKEY.search(clause))
        if FOREIGN_GEO.search(clause) and not (has_turkey or GLOBAL.search(clause)):
            return "country_restricted"
        explicit_turkey |= has_turkey

    # A structured country allowlist is stronger than a mirror's generic tag.
    if allowed and not (allowed_turkey or GLOBAL.search(allowed)):
        return "country_restricted"
    # No office-only job sneaks through because it mentions a global team.
    remote_signal = bool(
        job.get("is_remote") is True or job.get("remote") is True or REMOTE.search(declared)
        or GLOBAL.search(location) or GLOBAL_PROSE.search(description)
        or REMOTE_PROSE.search(description)
    )
    if not remote_signal:
        return "location_unverified"
    if explicit_turkey:
        return "turkey"
    # Structured named foreign country narrows a vague remote label. Do not
    # promote based on a description that merely talks about global clients.
    if FOREIGN_GEO.search(location) and not GLOBAL.search(location + " " + allowed):
        return "country_restricted"
    # Google Jobs sometimes generates "Anywhere" without eligibility proof.
    source = clean(job.get("ats") or job.get("source")).replace(" ", "")
    geo_location = "" if source == "googlejobs" and location.strip() == "anywhere" else location
    if GLOBAL.search(geo_location + " " + allowed) or GLOBAL_PROSE.search(description):
        return "worldwide"
    return "location_unverified"


def candidate_score(job):
    words = clean(" ".join(str(job.get(key, "")) for key in ("title", "description", "location")))
    score = 59
    for pattern, weight in (
        (r"\bpremiere(?: pro)?\b|\bafter effects\b|\bcapcut\b", 9),
        (r"\bshort[- ]form\b|\breels?\b|\btiktok\b|branded video", 8),
        (r"\breal estate\b|\bproperty\b|\bemlak\b", 8),
        (r"\bcontract(?:or)?\b|\bfreelance\b|\bpart[- ]time\b|\bproje bazli\b", 7),
        (r"\bmotion graphics\b|\bai video\b|\bkling\b|\bhiggsfield\b", 5),
        (r"\b(?:cet|cest|gmt|uk hours|european working hours|dubai hours)\b", 4),
    ):
        if re.search(pattern, words):
            score += weight
    return min(100, score + (4 if location_decision(job) == "turkey" else 0))


def application_url_key(url):
    """Stable keys across ATS apply links and ordinary tracking parameters."""
    try:
        p = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    host = (p.hostname or "").casefold()
    if p.scheme not in ("http", "https") or not host:
        return ""
    path = p.path.casefold().rstrip("/")
    if host.endswith(".linkedin.com") or host == "linkedin.com":
        match = re.fullmatch(r"/jobs/view/(?:.*-)?(\d+)", path)
        if match:
            return f"linkedin:{match[1]}"
    if host == "apply.workable.com":
        match = re.search(r"/j/([a-z0-9]+)(?:/|$)", path)
        if match:
            return f"workable:{match[1]}"
    if host in ("jobs.ashbyhq.com", "jobs.lever.co"):
        match = re.search(r"/([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})(?:/|$)", path)
        if match:
            return f"{host}:{match[1]}"
    query = [(k, v) for k, v in parse_qsl(p.query)
             if not k.lower().startswith("utm_") and k.lower() not in ("ref", "source", "trk")]
    return urlunsplit(("https", host.removeprefix("www."), p.path.rstrip("/"), urlencode(sorted(query)), ""))


def _applied_values(value):
    if isinstance(value, dict):
        value = value.get("urls")
    if not isinstance(value, list) or not all(isinstance(url, str) for url in value):
        raise ValueError("Expected a list of application URLs")
    return value


def applied_keys(path, environment_value):
    local = []
    if path.is_file():
        local = _applied_values(json.loads(path.read_text(encoding="utf-8-sig")))
    shared = _applied_values(json.loads(environment_value)) if environment_value else []
    return {key for url in local + shared if (key := application_url_key(url))}


def already_applied(job, keys):
    return any(application_url_key(job.get(field)) in keys for field in ("direct_url", "url"))
