"""Write the application message for one job with the local model, and check it.

Small models invent things, so every number and every tool or company name in the message
must appear in the candidate profile or the job text. A message that fails twice is replaced
by the fact-free template. Nothing here contacts an employer: the user copies and sends it.
"""
import re

import apply_assist
import job_judge

SITE = apply_assist.PORTFOLIO_URL
# (job wording, what to show in Turkish, link, how the message names it)
WORK = (
    (r"beauty|cosmetic|skincare|makeup", "Dolce Glow güzellik kampanyası", f"{SITE}/#work", "a beauty campaign concept (Dolce Glow)"),
    (r"fashion|apparel|clothing", "Atorie moda kampanyası", f"{SITE}/#work", "a fashion campaign concept (Atorie)"),
    (r"restaurant|hospitality|\bfood\b|beverage|coffee", "Saffron & Co. kampanyası", f"{SITE}/#work", "a food campaign concept (Saffron & Co.)"),
    (r"automotive|\bcars?\b", "Volkswagen kampanyası", f"{SITE}/#work", "an automotive campaign concept (Volkswagen)"),
    (r"creative (?:\w+ ){0,2}lead|creative director|creative producer", "kampanya fikirlerin", f"{SITE}/#work", "my campaign case studies"),
    (r"\bugc\b|\bdtc\b|\bd2c\b|direct response|paid social|meta ads|tiktok|performance|e-?commerce", "UGC ve reklam varyantların", f"{SITE}/#ugc", "my UGC ad variants"),
    (r"", "video ve AI filmlerin", f"{SITE}/#works", "my recent films and AI video work"),
)

PROMPT = """Write the message a candidate sends with a job application.

CANDIDATE PROFILE
{profile}

JOB
Title: {title}
Company: {company}
Text: {text}

Write 3 short paragraphs in plain English, 60 to 90 words in total, first person:
1. The role, and the one thing in this job the candidate already does.
2. One concrete example from the profile that proves it.
3. One sentence: works remotely from Istanbul and can start soon.
Rules: use only facts from the profile. Never turn a duty from the job text into the candidate's experience, and never claim a result was the candidate's alone when the profile says "contributed to". No numbers unless they are in the profile. No flattery, no buzzwords, no greeting, no sign-off, no links."""

SCHEMA = {"type": "object", "properties": {"message": {"type": "string"}}, "required": ["message"]}
FIGURE = re.compile(r"\d[\d.,]*(?:\s*[-–—]\s*\d[\d.,]*)?")
FLUFF = re.compile(r"\b(?:thrilled|excited|passionate|perfect fit|aligns? perfectly|delighted|esteemed|proven track record|seamless\w*|leverag\w+|I am writing to)\b", re.I)
STARTERS = {"i", "my", "in", "at", "the", "this", "that", "as", "for", "with", "while", "since", "from", "your", "you", "we", "to", "on",
            "and", "also", "both", "currently", "there", "here", "when", "working", "using", "one", "most", "recently", "beyond", "it", "a", "an",
            "based", "remote", "english", "ai", "ugc", "can"}


def portfolio_pick(job):
    title, text = str(job.get("title", "")), f"{job.get('title', '')} {job.get('description', '')}"
    for index, (pattern, label, url, phrase) in enumerate(WORK):
        where = title if "creative producer" in pattern else text
        # One passing mention of an industry in a long ad is not what the job is about.
        needed = 2 if index < 4 else 1
        if len(re.findall(pattern, where, re.I)) >= needed:
            return label, url, phrase
    raise AssertionError("the last entry matches everything")


def invented(message, profile, job):
    """Numbers and names in the message that neither the profile nor the job contains."""
    source = f"{profile} {job.get('title', '')} {job.get('company', '')} {job.get('description', '')} Istanbul Turkey Türkiye".lower()
    own = profile.lower()
    # "10–15%" is one fact: quoting only its better end would overstate it.
    figures = {re.sub(r"\s*[-–—]\s*", "-", f).strip(".,") for f in FIGURE.findall(own)}
    bad = [f for f in (re.sub(r"\s*[-–—]\s*", "-", f).strip(".,") for f in FIGURE.findall(message)) if f not in figures]
    for sentence in re.split(r"(?<=[.!?:])\s+|\n+", message):
        for position, word in enumerate(re.findall(r"[A-Za-zÀ-ž][\w&'-]*", sentence)):
            plain = re.sub(r"'s$", "", word).lower()
            if word[0].isupper() and position and plain not in STARTERS and plain not in source:
                bad.append(word)
    return bad


def acceptable(message, profile, job):
    words = len(message.split())
    return 35 <= words <= 130 and not FLUFF.search(message) and not invented(message, profile, job) and not re.search(r"https?:|\[|\{", message)


def write(job, profile, ask=job_judge.ask):
    company = str(job.get("company", "")).strip()
    _, url, phrase = portfolio_pick(job)
    prompt = PROMPT.format(profile=profile.strip()[:3000], title=job.get("title", ""), company=company,
                           text=re.sub(r"\s+", " ", str(job.get("description") or ""))[:3000])
    for temperature in (0, 0.6):
        answer = ask(prompt, SCHEMA, temperature=temperature, tokens=260)
        message = str((answer or {}).get("message", "")).strip()
        if message and acceptable(message, profile, job):
            return f"Hi {company} team,\n\n{message}\n\nYou can see {phrase} here: {url}\n\nBest,\n{apply_assist.SIGN_OFF}"
    print("  note: template used")
    return apply_assist.fallback_note(job)
