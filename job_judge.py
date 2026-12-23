"""Judge one job against the candidate with a free open model running on the workflow's own machine.

The model (Qwen, served by Ollama on localhost) needs no key and has no quota, and the
candidate profile never leaves the runner. It decides what kind of employer and work a job
is; whether the job is open to Türkiye stays with the rules in telegram_notify.py, because
small models answer that question too kindly.
"""
import json
import os
import re
import urllib.request

MODEL = os.environ.get("JUDGE_MODEL", "qwen3.5:4b")
URL = os.environ.get("JUDGE_URL", "http://127.0.0.1:11434") + "/api/chat"
TIMEOUT_SECONDS = 240

GOAL = """Wants ONE full-time, fully remote job with a company outside Turkey, working from Istanbul, starting soon.
Best: advertising agencies and brands that make ads. Roles: video editor, creative producer, creative lead, AI creative, AI producer, AI video editor.
Not: videographer, freelance or part-time gigs, personal YouTube channels or influencers, AI-training or data-labelling gigs, game producer, pure designer, engineer, Turkish employers."""

PROMPT = """You decide whether ONE job is worth sending to ONE candidate. Be strict: most jobs are not.

CANDIDATE
{profile}
{goal}

JOB
Title: {title}
Company: {company}
Location field: {location}
Type: {job_type}
Text: {text}

Answer in JSON, in this order:
- "employer": one of "agency" (makes ads/content for clients), "brand" (sells its own product or service), "creator" (a YouTube channel, influencer or person), "gig_platform" (AI training, data labelling, freelancer marketplace), "other"
- "daily_work": max 12 words, English
- "can_work_from_turkey": "yes" if the text or location field says worldwide/anywhere/EMEA/Turkey; "no" if it is limited to other countries, needs an office, or needs a work permit; else "unclear"
- "full_time": "yes", "no" or "unclear"
- "role_match": 0-10, how close the daily work is to the candidate's wanted roles
- "missing": the most important must-have the CANDIDATE profile does not show, max 12 words, or "none"
- "missing_is_key": true if the ad demands proven experience that the profile does not show: a specific industry (mobile games, finance), big brands, years, or leading a team of editors or designers. false if it is only a tool, a nice-to-have or something quickly learned
- "skill_match": 0-10, does the candidate meet the must-have requirements (years in this exact kind of work, team lead experience, tools, languages); 4 or less when a key must-have is missing
- "reason": one short, simple Turkish sentence speaking to the candidate as "sen": what this company makes, and which concrete part of the job suits you. Name facts from the job text, no praise. Example: "Şirket kozmetik markalarına reklam videosu yapıyor, senden Premiere Pro ile günlük Meta reklamı kurgulaman isteniyor.\""""

SCHEMA = {
    "type": "object",
    "properties": {
        "employer": {"type": "string", "enum": ["agency", "brand", "creator", "gig_platform", "other"]},
        "daily_work": {"type": "string"},
        "can_work_from_turkey": {"type": "string", "enum": ["yes", "no", "unclear"]},
        "full_time": {"type": "string", "enum": ["yes", "no", "unclear"]},
        "role_match": {"type": "integer"},
        "missing": {"type": "string"},
        "missing_is_key": {"type": "boolean"},
        "skill_match": {"type": "integer"},
        "reason": {"type": "string"},
    },
}
SCHEMA["required"] = list(SCHEMA["properties"])
MIN_ROLE, MIN_SKILL = 7, 6


REQUIREMENTS = re.compile(
    r"must[- ]have|requirements|qualifications|what we(?:'|’)?(?:re| are) looking for|you(?:'|’)ll fit|you might be|who you are|about you|what you bring|your (?:profile|experience)", re.I)


def excerpt(description):
    """The start of the ad and its requirements: long ads hide the must-haves near the end."""
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", str(description or "")))
    if len(text) <= 4200:
        return text
    found = [m.start() for m in REQUIREMENTS.finditer(text) if m.start() > 1500]
    start = found[0] if found else len(text) - 2600
    return f"{text[:1500]} [...] {text[start:start + 2600]}"


def ask(prompt, schema, temperature=0, tokens=320):
    """The model's JSON answer, or None when it could not answer."""
    body = {"model": MODEL, "stream": False, "think": False, "format": schema, "keep_alive": "30m",
            "options": {"temperature": temperature, "num_ctx": 4096, "num_predict": tokens},
            "messages": [{"role": "user", "content": prompt}]}
    request = urllib.request.Request(URL, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(json.load(response)["message"]["content"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"  WARNING: no answer ({type(exc).__name__})")
        return None


def judge(job, profile):
    """The model's verdict as a dict, or None when it could not answer."""
    verdict = ask(PROMPT.format(
        profile=profile.strip()[:3000], goal=GOAL, title=job.get("title", ""), company=job.get("company", ""),
        location=str(job.get("location", ""))[:200], job_type=job.get("job_type") or "not stated",
        text=excerpt(job.get("description"))), SCHEMA)
    try:
        return {**verdict, "role_match": int(verdict["role_match"]), "skill_match": int(verdict["skill_match"])}
    except (KeyError, TypeError, ValueError):
        return None


def warning(verdict):
    """What the candidate should check before applying. Not a reason to drop the job: on real
    ads the small model called almost every gap a key one (2026-12-23)."""
    missing = str(verdict.get("missing") or "").strip()
    return missing if verdict.get("missing_is_key") and missing.lower() not in ("", "none", "yok") else ""


def suits(verdict):
    return (verdict["employer"] not in ("creator", "gig_platform") and verdict["can_work_from_turkey"] != "no"
            and verdict["full_time"] != "no" and verdict["role_match"] >= MIN_ROLE and verdict["skill_match"] >= MIN_SKILL)


def points(verdict):
    """0-100. Role fit weighs most, then whether the candidate would pass the requirements."""
    bonus = 5 * (verdict["employer"] == "agency") + 5 * (verdict["full_time"] == "yes")
    return min(100, verdict["role_match"] * 5 + verdict["skill_match"] * 4 + bonus)
