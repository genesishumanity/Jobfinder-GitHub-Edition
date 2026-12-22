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


def test_rejected_roles_are_not_read_twice(monkeypatch, tmp_path):
    monkeypatch.setattr(r.jobs, "OUTPUT_DIR", str(tmp_path))
    read, saved = [], []
    monkeypatch.setattr(r, "_hourly_search", lambda *a, **k: ([{"url": "x", "location": "Kyiv"}, {"url": "y", "location": "Kyiv"}], 10))

    def enrich(found):
        read.append([j["url"] for j in found])
        for j in found:
            j["description"] = "" if j["url"] == "y" else "Office role."
    monkeypatch.setattr(r.jobs, "_enrich_linkedin_postings", enrich)
    monkeypatch.setattr(r.jobs, "save_linkedin_results", saved.append)
    r.main()
    r.main()
    assert read == [["x", "y"], ["y"]] and saved == [[], []]


def test_live_leaks_2026_12_22():
    import telegram_notify as t
    job = lambda title="Video Editor", loc="Vilnius, Lithuania", text="": {"title": title, "company": "A", "location": loc, "description": text}
    assert t.precision_blocked(job("Video Editor (Philippines, Remote)", "Philippines", "Join our 100% remote global team today!"))
    assert t.precision_blocked(job(loc="Philippines", text="Join our 100% remote global team today!"))
    assert t.precision_blocked(job(text="Up to two remote days per week. With our WFA policy you can work from anywhere in the world."))
    assert t.precision_blocked(job(loc="Serbia", text="Work from anywhere! We're a 100% remote team.")) is None
