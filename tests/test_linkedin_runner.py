import linkedin_recent_runner as r


def test_descriptions_are_read_before_a_city_pin_can_reject(monkeypatch):
    texts = {"1": "Fully remote, work from anywhere in the world.", "2": "Join our Kyiv office.", "3": "Hybrid."}

    def enrich(found):
        for job in found:
            job.setdefault("description", texts[job["url"]])
    monkeypatch.setattr(r.jobs, "_enrich_linkedin_postings", enrich)
    found = [{"url": "1", "location": "Kyiv, Ukraine"}, {"url": "2", "location": "Kyiv, Ukraine"},
             {"url": "3", "location": "Türkiye"}]
    kept = r.read_then_filter(found, {})
    assert [j["url"] for j in kept][:1] == ["1"] and "2" not in [j["url"] for j in kept]


def test_already_read_descriptions_are_reused(monkeypatch):
    monkeypatch.setattr(r.jobs, "_enrich_linkedin_postings", lambda found: None)
    known = {"1": {"url": "1", "description": "Work from anywhere."}}
    assert r.read_then_filter([{"url": "1", "location": "Kyiv"}], known)[0]["description"] == "Work from anywhere."


def test_youtube_production_titles_are_relevant():
    import telegram_notify as t
    for title in ("PRODUCTION MANAGER, YOUTUBE CHANNELS (Full-time, Remote)", "YouTube Producer"):
        assert r._hourly_relevant(title) and not t.off_mission_role({"title": title}), title
