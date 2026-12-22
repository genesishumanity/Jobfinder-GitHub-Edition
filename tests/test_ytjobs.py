import remote_boards_bridge as r
import telegram_notify as t


def row(**kw):
    return {"id": "1", "jobTitle": "Video Editor", "functionalArea": "1", "jobType": "3", "locationType": "Remote",
            "location": None, "locationDetails": {"countryName": None}, "minSalary": 24000, "maxSalary": 36000,
            "company": {"name": "Chan"}, **kw}


DETAIL = {"createdAt": r.datetime.now(r.timezone.utc).strftime("%m/%d/%Y"), "htmlContent": "<p>Edit long-form videos.</p>"}


def test_only_full_time_remote_open_country_paid_roles():
    assert r.yt_candidate(row()) and r.yt_candidate(row(minSalary=None, maxSalary=None))
    for bad in ({"jobType": "1"}, {"jobType": "5"}, {"locationType": "Hybrid"}, {"maxSalary": 8000},
                {"locationDetails": {"countryName": "United States"}}, {"jobTitle": "Scriptwriter", "functionalArea": "8"},
                {"functionalArea": "3"}):
        assert not r.yt_candidate(row(**bad)), bad


def test_card_passes_gates_and_text_restriction_blocks():
    job = r.yt_job(row(), DETAIL)
    assert t.precision_blocked(job) is None and t.target_location_allowed(job) and not t.untrusted_source(job)
    assert t.international_remote_status(job).startswith("✅")
    assert t.precision_blocked({**job, "description": "You must be based in the US."}) == "us_only"


def test_backlog_is_metered_and_known_roles_are_not_new(monkeypatch):
    rows = [row(id=str(i)) for i in range(1, 11)]
    monkeypatch.setattr(r, "_fetch_json", lambda url: DETAIL if "?" not in url else {"data": rows, "meta": {"last_page": 1}})
    first = r.fetch_ytjobs([])
    assert len(first) == r.YT_MAX_NEW
    assert len(r.fetch_ytjobs(first)) == 10
    monkeypatch.setattr(r, "_fetch_json", lambda url: None)
    assert r.fetch_ytjobs(first) == first


def test_no_card_without_turkey_evidence():
    base = {"title": "Video Editor", "company": "Acme", "is_remote": True, "description": "Remote role. Full-time."}
    assert t.precision_blocked({**base, "location": "Anywhere"}) == "no_turkey_evidence"  # Google Jobs label
    assert t.precision_blocked({**base, "location": "Romania, India, Ukraine, Philippines"}) == "country_restricted"
    for place in ("Worldwide", "Anywhere in the World", "EMEA", "Türkiye"):
        assert t.precision_blocked({**base, "location": place}) is None, place


def test_ai_blocks_turkish_employer(monkeypatch):
    import gemini_scorer
    monkeypatch.setattr(gemini_scorer, "score_job", lambda j: j.update(ai_turkish_employer=True) or 90.0)
    job = {"title": "Video Editor", "location": "Türkiye", "description": "Remote role"}
    t.fit(job)
    assert job["ai_blocked"]


def test_person_must_live_elsewhere_blocks_despite_open_wording():
    base = {"title": "Video Editor", "company": "A", "is_remote": True, "location": "Worldwide"}
    for text in ("Work from anywhere. Fully remote position based in South Africa.", "Work from anywhere. You must be located in Canada."):
        assert t.precision_blocked({**base, "description": text}) == "country_restricted", text
    for text in ("The role is based in Poland, Romania or Turkey.", "You must be based in a quiet place.", "We are based in London."):
        assert t.precision_blocked({**base, "description": text}) is None, text
    assert t.gig_marketplace_blocked({"company": "Flex", "description": "Upwork is a global work marketplace"})


def test_remote_boards_list_is_force_added():
    # output/ is git-ignored: without -f the known-roles list is lost every run.
    assert "git add -f output/remote_boards_jobs.json" in open(".github/workflows/remote_boards_watch.yml").read()


def test_send_retries_only_when_telegram_was_never_reached(monkeypatch):
    import urllib.error
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(t.time, "sleep", lambda s: None)
    for error, expected in ((urllib.error.URLError(ConnectionRefusedError()), 3), (urllib.error.URLError(ConnectionResetError()), 1), (TimeoutError(), 1)):
        calls = []

        def fail(*a, **k):
            calls.append(1)
            raise error
        monkeypatch.setattr(t.urllib.request, "urlopen", fail)
        assert t.send("hi") is False and len(calls) == expected
