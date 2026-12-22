import json

import ats_sweep as a
import final_filter as f
import telegram_notify as t


def job(**kw):
    return {"title": "Video Editor", "company": "Acme", "location": "", "description": "", "is_remote": True, **kw}


def test_same_role_in_many_countries_becomes_one_card_led_by_turkey():
    rows = [a.make("Workable", "Homa", "Creative Producer", place, f"https://jobs.workable.com/{i}", "", "d", True, "Full-time")
            for i, place in enumerate(["Spain", "Turkey", "Poland"])]
    merged = a.merge(rows)
    assert len(merged) == 1 and merged[0]["location"].startswith("Turkey")
    assert merged[0]["url"].endswith("/1")
    # key must not change when a country is added, or the role is re-sent
    assert t.role_key(merged[0]) == t.role_key({**merged[0], "location": "Turkey, Spain"})
    assert t.precision_blocked(merged[0]) is None and not t.untrusted_source(merged[0])
    assert t.international_remote_status(merged[0]).startswith("✅")


def test_contract_label_with_full_time_text_passes_but_gigs_do_not():
    everywhere = "Romania, India, Ukraine, Philippines"
    assert t.precision_blocked(job(location=everywhere, job_type="Contract", description="Fully remote, full-time")) is None
    assert t.precision_blocked(job(location=everywhere, job_type="Contract", description="Fully remote")) == "not_full_time"
    assert t.precision_blocked(job(location=everywhere, job_type="Part-time", description="full-time later")) == "not_full_time"
    assert t.precision_blocked(job(title="Freelance Video Editor", location="Worldwide", description="full-time")) == "not_full_time"
    assert t.precision_blocked(job(location="Worldwide", description="Freelance role, on a contract basis, could become full-time")) == "not_full_time"


def test_company_facts_about_the_us_do_not_block_but_person_rules_do():
    assert t.precision_blocked(job(location="Worldwide", description="We are a US-based company with US clients.")) is None
    assert t.precision_blocked(job(location="Anywhere", description="Candidates must be based in the United States.")) == "us_only"
    assert t.precision_blocked(job(location="Anywhere", description="Work from anywhere in the US.")) == "us_only"


def test_description_beats_the_map_pin():
    pin = job(location="Lisbon, Portugal", is_remote=None, description="Work from anywhere in the world.")
    assert t.precision_blocked(pin) is None and t.target_location_allowed(pin) and t.remote_plausible(pin)
    assert t.precision_blocked({**pin, "description": "Work from anywhere in Europe."}) == "country_restricted"
    assert t.precision_blocked({**pin, "description": "100 million downloads worldwide."}) == "country_restricted"


def test_turkiye_needs_remote_wording_and_a_foreign_employer():
    remote = job(location="Türkiye", is_remote=None, description="This is a fully remote role.")
    assert t.target_location_allowed(remote) and t.precision_blocked(remote) is None
    assert not t.target_location_allowed({**remote, "description": "Join our Istanbul studio."})
    local = "Ekibimiz için deneyimli bir editör arıyoruz ve uzaktan çalışma ile bir ekip olarak başvuru. Remote role."
    assert t.precision_blocked({**remote, "description": local}) == "local_employment"


def test_multi_country_needs_two_continents():
    assert f.multi_country("Lithuania, Spain, Poland, Philippines")
    assert not f.multi_country("Brazil, Argentina, Mexico, Chile")
    assert not f.multi_country("France, Italy, United Kingdom, Spain")


def test_ai_veto_blocks_even_with_zero_min_fit(monkeypatch):
    import gemini_scorer

    def fake(j):
        j["ai_open_from_turkey"] = False
        return 90.0
    monkeypatch.setattr(gemini_scorer, "score_job", fake)
    vague = job(location="Remote", description="x" * 400)
    t.fit(vague)
    assert vague.get("ai_blocked")
    named = job(location="Turkey", description="x" * 400)
    t.fit(named)
    assert not named.get("ai_blocked")


def test_parse_ashby_and_lever():
    ashby = a.parse_board("ashby", "acme", {"jobs": [
        {"title": "Video Editor", "workplaceType": "Remote", "employmentType": "FullTime", "location": "Remote",
         "jobUrl": "https://jobs.ashbyhq.com/acme/1", "publishedAt": "2026-12-01T00:00:00Z", "descriptionPlain": "d"},
        {"title": "Accountant", "location": "NYC"}]})
    assert [j["job_type"] for j in ashby] == ["Full-Time"] and ashby[0]["is_remote"] is True
    lever = a.parse_board("lever", "acme", [{"text": "Creative Producer", "categories": {"location": "Berlin", "commitment": "Full-time"},
                                             "workplaceType": "hybrid", "hostedUrl": "https://jobs.lever.co/acme/1", "createdAt": 1765000000000}])
    assert lever[0]["is_remote"] is False and not t.remote_plausible(lever[0])


def test_real_misses_from_the_first_sweep():
    ruby = job(location="Ukraine, Albania, Turkey, Serbia", job_type="Full-Time", key_location="ats", url="https://ruby.example/jobs/1",
               description="Applicants from any country are welcome. Flexible Independent Contractor Agreement.")
    assert t.precision_blocked(ruby) is None and not t.untrusted_source(ruby)
    assert t.precision_blocked(job(location="Remote", description="Шукаємо монтажера відео до нашої команди. " * 6)) == "language_required"
    english = "You've built things we've shipped and they've grown; I've seen what you've made and we've loved it, you've got taste, we've got work, you've fun."
    assert not f.turkish_local(job(description=english))
    assert not a.is_role("Lot Attendant - Post Production") and a.is_role("Post Production Producer")
