import merge_state
import outreach as o

JOB = {"title": "Lead Video Editor", "company": "Acme", "location": "Avrupa geneli, Türkiye'yi sor",
       "description": "Reports to: Alex, our founder. See https://acme.com/jobs"}
NOTE = "Hi Acme team,\n\nI edit branded films.\n\nBest,\nCan Öncül"


def row(first, title, status="valid", confidence=95):
    return {"first_name": first, "last_name": "X", "position": title, "value": f"{first.lower()}@acme.com",
            "confidence": confidence, "verification": {"status": status}}


def test_picks_the_manager_and_a_recruiter():
    data = {"organization": "Acme Inc", "emails": [row("Eve", "CEO"), row("Ann", "Head of Creative"), row("Bob", "Talent Partner"),
                                                   row("Cy", "Sales Manager"), row("Di", "Video Lead", "invalid")]}
    assert [p["first"] for p in o.people("Acme", data)] == ["Ann", "Bob"]
    assert o.people("Acme", {**data, "organization": "Other Co"}) == []


def test_website_first_then_listing_then_hunter_then_general():
    hunter = lambda c, k: {"organization": "Acme", "emails": [row("Ann", "Head of Creative")]}
    first = lambda job, site: [p["email"] for p in o.contacts(job, "k", hunter, lambda url: site)]
    assert first(JOB, "jobs@acme.com hello@acme.com support@acme.com x@other.com") == ["jobs@acme.com"]
    assert first(JOB, "alex@acme.com hello@acme.com") == ["alex@acme.com"]  # named in the listing
    assert first(JOB, "maria@acme.com hello@acme.com") == ["ann@acme.com"]  # nobody we can place
    assert first({**JOB, "description": JOB["description"] + " Send your CV to kim@acme.com"}, "hello@acme.com") == ["kim@acme.com"]
    assert [p["email"] for p in o.contacts(JOB, "k", lambda c, k: {}, lambda url: "hello@acme.com")] == ["hello@acme.com"]


class Box:
    def __init__(self, cv=b"pdf"):
        self.file, self.made = cv, []

    def cv(self):
        return self.file

    def draft(self, to, subject, text, cv):
        self.made.append((to, subject, text))
        return True


def test_drafts_once_per_company_and_logs_nobody(monkeypatch, capsys):
    for name in ("HUNTER_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"):
        monkeypatch.setenv(name, "x")
    box, state = Box(), {}
    find = lambda job, key: [{"first": "Ann", "name": "Ann X", "title": "Head of Creative", "email": "ann@acme.com"}]
    text = o.prepare(JOB, NOTE, state, box, find)
    assert "Ann X" in text and box.made[0][0] == "ann@acme.com"
    letter = box.made[0][2]
    assert letter.startswith("Hi Ann,") and "Head of Creative" in letter and "based in Türkiye?" in letter and "Acme team" not in letter
    assert o.prepare(JOB, NOTE, state, box, find) == "" and len(box.made) == 1
    assert "nn" not in str(state) and "Ann" not in capsys.readouterr().out
    assert merge_state.merge({"contacted": {"a": True}}, {"contacted": {"b": True}})["contacted"] == {"a": True, "b": True}


def test_off_without_keys_and_says_when_the_cv_is_missing(monkeypatch):
    for name in ("HUNTER_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    assert o.prepare(JOB, NOTE, {}, Box()) == ""
    for name in ("HUNTER_API_KEY", "GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"):
        monkeypatch.setenv(name, "x")
    assert "CV" in o.prepare(JOB, NOTE, {}, Box(None), lambda j, k: [])
