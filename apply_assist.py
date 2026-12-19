"""Application helpers: e-mail-apply detection and a short application note.

The note is written from the CANDIDATE_PROFILE secret only (never from facts
stored in the repo) and never invents experience, numbers or employers. When
Gemini or the profile is unavailable, a generic fact-free template is used.
Nothing here sends anything: the user reviews and sends.
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

PORTFOLIO_URL = "https://cnonclstudio.com"
SIGN_OFF = "Can Öncül"

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Addresses that are never an application inbox.
EMAIL_SKIP = re.compile(r"(?:no-?reply|donotreply|privacy|legal|support|press|billing|abuse|unsubscribe|@example\.)", re.I)
APPLY_CONTEXT = re.compile(r"\b(?:apply|application|send|submit|email|e-mail|resume|cv|portfolio|reel|contact)\b", re.I)


def email_apply(job):
    """Return an application e-mail address found in the listing text, else ''."""
    text = " ".join(str(job.get(k, "")) for k in ("description", "apply_email"))
    for match in EMAIL_RE.finditer(text):
        address = match.group(0).strip(".,;:)")
        if EMAIL_SKIP.search(address):
            continue
        window = text[max(0, match.start() - 140): match.start()]
        if APPLY_CONTEXT.search(window):
            return address
    return ""


def fallback_note(job):
    company = str(job.get("company", "")).strip() or "there"
    title = str(job.get("title", "")).strip() or "open"
    return (
        f"Hi {company} team,\n\n"
        f"I'm interested in the {title} role. I edit and produce short-form, branded and "
        f"AI-assisted video end to end, and I work remotely with international teams. "
        f"My reel and recent work: {PORTFOLIO_URL}\n\n"
        f"Happy to share samples relevant to your content. Thanks for your time.\n{SIGN_OFF}"
    )


_PROMPT = """Write a short job application message (max 90 words, plain text, no markdown) from the candidate below to the hiring team.

Rules:
- Use ONLY facts that appear in the CANDIDATE PROFILE. Do not invent employers, numbers, tools, results or experience.
- Match the message to the job: mention 1-2 profile facts that are genuinely relevant to this listing.
- Start with "Hi {company} team,". End with the reel link {portfolio} and the name {name}.
- No flattery, no placeholders, no salary talk, no claims about the company you can't verify.

CANDIDATE PROFILE:
{profile}

JOB:
Title: {title}
Company: {company}
Description:
{description}
"""

# Circuit breaker like gemini_scorer: stop calling after a quota/overload answer.
_UNAVAILABLE = False


def draft_note(job):
    """Application note for a job: Gemini from CANDIDATE_PROFILE, else the template."""
    global _UNAVAILABLE
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    profile = os.environ.get("CANDIDATE_PROFILE", "").strip()
    if not api_key or not profile or _UNAVAILABLE:
        return fallback_note(job)
    import gemini_scorer  # reuse the model/URL configuration

    prompt = _PROMPT.format(
        company=str(job.get("company", "")).strip() or "the",
        portfolio=PORTFOLIO_URL, name=SIGN_OFF,
        profile=profile[:4000], title=str(job.get("title", "")),
        description=str(job.get("description", ""))[:5000],
    )
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "maxOutputTokens": 400},
    }).encode("utf-8")
    request = urllib.request.Request(
        f"{gemini_scorer.GEMINI_URL}?key={api_key}", data=body,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8", errors="replace"))
        text = payload["candidates"][0]["content"]["parts"][0]["text"].strip()
        if 40 <= len(text) <= 900 and PORTFOLIO_URL.split("//")[1] in text:
            return text
    except urllib.error.HTTPError as exc:
        if exc.code in (429, 503):
            _UNAVAILABLE = True
        print(f"  WARNING: note drafting failed (HTTP {exc.code}); using template")
    except Exception as exc:  # network/parse problems must never block delivery
        print(f"  WARNING: note drafting failed ({type(exc).__name__}); using template")
    return fallback_note(job)


def mailto_link(address, job, note):
    subject = f"Application: {str(job.get('title', '')).strip()}"
    return "mailto:" + urllib.parse.quote(address) + "?" + urllib.parse.urlencode(
        {"subject": subject, "body": note}, quote_via=urllib.parse.quote)
