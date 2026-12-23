"""Prepare personal e-mails to the people who hire for a job, as Gmail drafts.

Order: the company website (a hiring address, or a person the listing names), an address in the
listing or LinkedIn post itself, then Hunter (free plan: 50 credits a month) for the likely manager
and a recruiter, and only then the website's general address. LinkedIn profiles are not read: that
needs a login. A draft with the CV goes to the candidate's own Gmail. Nothing is sent.
Logs and the repo are public, so no name or address is ever printed or stored.
"""
import hashlib
import html
import imaplib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from email import message_from_bytes, policy
from email.message import EmailMessage

import apply_assist

API = "https://api.hunter.io/v2/domain-search"
LEAD = r"\b(?:head|director|lead|manager|vp|vice president|chief|cmo)\b"
CRAFT = r"creative|video|content|brand|social|marketing|growth|design|production"
RECRUITER = r"talent|recruit|people|human resources|\bhr\b|hiring"
HIRING_BOX = re.compile(r"^(?:jobs?|careers?|hiring|hr|talent|recruit\w*|people|work|join\w*)$")
GENERAL_BOX = re.compile(r"^(?:hello|hi|hey|contact|info|team|office|studio|bonjour|hola)$")
PAGES = ("", "/careers", "/contact", "/about", "/pages/contact", "/pages/contact-us", "/contact-us", "/jobs")
FOUNDER = r"founder|\bceo\b|\bowner\b|chief executive"


def _plain(name):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\b(?:inc|ltd|llc|gmbh|games|agency|studios?|group|the)\b", "", str(name).lower()))


def same_company(asked, found):
    a, b = _plain(asked), _plain(found)
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a))))


def fetch(company, key):
    query = urllib.parse.urlencode({"company": company, "type": "personal", "limit": 10, "api_key": key,
                                    "department": "executive,hr,marketing,design,communication,management"})
    try:
        with urllib.request.urlopen(f"{API}?{query}", timeout=20) as response:
            return json.load(response).get("data") or {}
    except urllib.error.HTTPError as exc:
        print(f"  contacts: HTTP {exc.code}" + (" (monthly credits used up)" if exc.code == 429 else ""))
    except (OSError, ValueError) as exc:
        print(f"  contacts: {type(exc).__name__}")
    return {}


def people(company, data):
    """At most two reachable people: the likely manager of the role, then a recruiter."""
    if not same_company(company, data.get("organization")):
        return []
    managers, recruiters = [], []
    for row in data.get("emails") or []:
        status = (row.get("verification") or {}).get("status")
        sure = status == "valid" or (status != "invalid" and int(row.get("confidence") or 0) >= 90)
        title = str(row.get("position_raw") or row.get("position") or "").lower()
        if not (sure and row.get("first_name") and row.get("value") and title):
            continue
        if re.search(RECRUITER, title):
            recruiters.append((0, row))
        elif re.search(CRAFT, title) and re.search(LEAD, title):
            managers.append((0 if re.search(r"creative|video|content", title) else 1, row))
        elif re.search(FOUNDER, title):
            managers.append((2, row))
    best = [min(group, key=lambda pair: pair[0])[1] for group in (managers, recruiters) if group]
    return [{"first": r["first_name"], "name": f"{r['first_name']} {r.get('last_name') or ''}".strip(),
             "title": str(r.get("position_raw") or r.get("position")), "email": r["value"]} for r in best]


def letter(person, job, note):
    """The job's application message, addressed to one person."""
    body = re.sub(r"^Hi .*?,\n\n", "", note, count=1)
    if not person["title"]:
        opening = f"I'm applying for the {job['title']} role at {job['company']}."
    elif re.search(RECRUITER, person["title"], re.I):
        opening = f"I'm applying for the {job['title']} role at {job['company']} and wanted to reach you directly."
    else:
        opening = f"I'm applying for the {job['title']} role at {job['company']}. I'm writing to you because it looks close to your work as {person['title']}."
    ask = "Is the role open to someone based in Türkiye?\n\n" if "sor" in str(job.get("location", "")) else ""
    head, sep, tail = body.rpartition("Best,")
    body = f"{head}{ask}{sep}{tail}" if sep else body
    return f"Hi {person['first'] or job['company'] + ' team'},\n\n{opening}\n\n{body}\n"


def domain_of(job, key):
    """The company's own domain: a link in the listing, else Hunter's free company search."""
    company = str(job.get("company", ""))
    for host in re.findall(r"https?://(?:www\.)?([a-z0-9.-]+\.[a-z]{2,})", str(job.get("description", "")).lower()):
        if len(_plain(company)) >= 4 and _plain(host.rsplit(".", 1)[0]).startswith(_plain(company)):
            return host
    if not key:
        return ""
    body = json.dumps({"organization": {"name": [company]}, "limit": 3}).encode()
    request = urllib.request.Request(f"https://api.hunter.io/v2/discover?api_key={urllib.parse.quote(key)}", body, {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            rows = json.load(response).get("data") or []
    except (OSError, ValueError) as exc:
        print(f"  contacts: company search {type(exc).__name__}")
        return ""
    # Two companies can share a name, so only a single match is trusted.
    domains = {row.get("domain") for row in rows if same_company(company, row.get("organization")) and row.get("domain")}
    return domains.pop() if len(domains) == 1 else ""


def page(url):
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=10) as response:
            return html.unescape(response.read(2_000_000).decode("utf-8", "replace"))
    except (OSError, ValueError):
        return ""


def on_website(job, domain, read=page):
    """(people to write to, general address) published on the company's own site."""
    if not domain:
        return [], []
    text = " ".join(read(f"https://{domain}{path}") for path in PAGES)
    direct, general = {}, {}
    for address in {a.lower().strip(".") for a in apply_assist.EMAIL_RE.findall(text)}:
        box, host = address.split("@")
        if host != domain and not host.endswith("." + domain):
            continue
        if HIRING_BOX.match(box):
            direct[address] = {"first": "", "name": "İşe alım adresi", "title": "", "email": address}
        elif len(box) > 2 and box.isalpha() and not GENERAL_BOX.match(box) and re.search(rf"\b{box.title()}\b", str(job.get("description", ""))):
            direct[address] = {"first": box.title(), "name": box.title(), "title": "", "email": address}
        elif GENERAL_BOX.match(box):
            general[address] = {"first": "", "name": "Genel adres", "title": "", "email": address}
    return [direct[a] for a in sorted(direct)][:2], [general[a] for a in sorted(general)][:1]


def contacts(job, key, get=fetch, read=page):
    direct, general = on_website(job, domain_of(job, key), read)
    if direct:
        return direct
    listed = apply_assist.email_apply(job)
    if listed:
        return [{"first": "", "name": "İlandaki adres", "title": "", "email": listed}]
    company = str(job.get("company", "")).strip()
    return (people(company, get(company, key)) if key else []) or general


class Mailbox:
    """The candidate's Gmail over IMAP: read the CV they mailed to themselves, add drafts."""

    def __init__(self, address, password):
        self.address = address
        self.imap = imaplib.IMAP4_SSL("imap.gmail.com", timeout=30)
        self.imap.login(address, password.replace(" ", ""))
        folders = [line.decode() for line in self.imap.list()[1] if line]
        self.drafts, self.all = (next(re.search(r'"([^"]+)"\s*$', f).group(1) for f in folders if flag in f)
                                 for flag in ("\\Drafts", "\\All"))

    def cv(self):
        self.imap.select(f'"{self.all}"', readonly=True)
        found = self.imap.search(None, "X-GM-RAW", '"from:me to:me subject:CV filename:pdf"')[1][0].split()
        if not found:
            return None
        message = message_from_bytes(self.imap.fetch(found[-1], "(BODY.PEEK[])")[1][0][1], policy=policy.default)
        for part in message.iter_attachments():
            if (part.get_filename() or "").lower().endswith(".pdf"):
                return part.get_payload(decode=True)
        return None

    def draft(self, to, subject, text, cv):
        message = EmailMessage()
        message["From"], message["To"], message["Subject"] = self.address, to, subject
        message.set_content(text)
        message.add_attachment(cv, maintype="application", subtype="pdf", filename="Can_Oncul_CV.pdf")
        return self.imap.append(f'"{self.drafts}"', "\\Draft", None, message.as_bytes())[0] == "OK"


def company_id(company):
    return hashlib.sha256(_plain(company).encode()).hexdigest()[:16]


def prepare(job, note, state, box=None, find=contacts):
    """Put drafts for this job in Gmail. Returns the Telegram text, or '' when there is nothing to say."""
    key = os.environ.get("HUNTER_API_KEY", "").strip()
    user, password = (os.environ.get(n, "").strip() for n in ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"))
    done = state.setdefault("contacted", {})
    company = str(job.get("company", "")).strip()
    if not user or not password or not company or company_id(company) in done:
        return ""
    try:
        box = box or Mailbox(user, password)
        cv = box.cv()
        if not cv:
            print("  contacts: no CV found in the mailbox")
            return "📎 Mail taslağı hazırlayamadım: Gmail'inde CV yok. Kendine konusu \"CV\" olan, PDF ekli bir mail at."
        made = [p for p in find(job, key) if box.draft(p["email"], f"{job['title']} - {apply_assist.SIGN_OFF}", letter(p, job, note), cv)]
    except (imaplib.IMAP4.error, OSError, StopIteration, AttributeError) as exc:
        print(f"  contacts: mailbox problem ({type(exc).__name__})")
        return ""
    print(f"  contacts: {len(made)} draft(s)")
    if not made:
        return ""
    done[company_id(company)] = True
    names = "\n".join("• " + html.escape(p["name"] + (f" ({p['title']})" if p["title"] else "")) for p in made)
    return f"📧 <b>{html.escape(company)}</b> için Gmail'inde {len(made)} taslak hazır. Oku, sonra gönder:\n{names}"
