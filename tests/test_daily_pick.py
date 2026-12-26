import json
from datetime import datetime, timedelta, timezone

import daily_pick as dp
import job_judge
import merge_state
import telegram_notify as tn

GOOD = {"employer": "agency", "daily_work": "edit ads", "can_work_from_turkey": "yes", "full_time": "yes",
        "role_match": 9, "skill_match": 8, "reason": "Reklam videosu kurgusu."}
NOW = datetime.now(timezone.utc)


def job(n=1, **over):
    return {"title": "Video Editor", "company": f"Acme {n}", "location": "Worldwide", "url": f"https://jobs.lever.co/acme{n}/{n}",
            "description": "Edit paid ads. Work from anywhere in the world.", "job_type": "full_time", "is_remote": True,
            "date_posted": "2026-12-20", "queued_at": NOW.isoformat(), **over}


def test_verdict_rules():
    assert job_judge.suits(GOOD)
    for bad in ({"employer": "creator"}, {"employer": "gig_platform"}, {"can_work_from_turkey": "no"},
                {"full_time": "no"}, {"role_match": 5}, {"skill_match": 3}):
        assert not job_judge.suits({**GOOD, **bad}), bad
    assert job_judge.points(GOOD) > job_judge.points({**GOOD, "employer": "brand"})


def run(monkeypatch, tmp_path, state, verdicts, send=lambda *a, **k: True):
    path = tmp_path / "state.json"
    path.write_text(json.dumps(state))
    cards = []
    monkeypatch.setattr(tn, "STATE_PATH", str(path))
    monkeypatch.setattr(tn, "config", lambda: {"daily_max": 5})
    monkeypatch.setattr(tn, "send", lambda text, **k: cards.append(text) or send())
    monkeypatch.setattr(dp.freehire_bridge, "collect", lambda: [])
    monkeypatch.setattr(dp.pick, "__defaults__", (lambda j, p: verdicts(j), dp.time.monotonic))
    monkeypatch.setattr(dp.application_note, "write", lambda j, p: "NOTE for " + j["company"])
    monkeypatch.setenv("CANDIDATE_PROFILE", "SECRET-PROFILE")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return dp.main(), cards, json.loads(path.read_text())


def test_sends_at_most_five_and_keeps_the_rest(monkeypatch, tmp_path):
    queue = {tn.role_key(job(n)): job(n) for n in range(8)}
    code, cards, state = run(monkeypatch, tmp_path, {"ids": [], "records": {}, "queue": queue}, lambda j: GOOD)
    assert code == 0 and len(cards) == 5 and len(state["queue"]) == 3 and len(state["records"]) == 5
    assert "Reklam videosu kurgusu." in cards[0] and "<pre>NOTE for Acme" in cards[0] and "cnonclstudio.com/#" in cards[0]
    code, cards, _ = run(monkeypatch, tmp_path, state, lambda j: GOOD)
    assert cards == []  # the day's room is used


def test_no_good_job_means_no_message(monkeypatch, tmp_path):
    queue = {tn.role_key(job()): job()}
    code, cards, state = run(monkeypatch, tmp_path, {"ids": [], "records": {}, "queue": queue}, lambda j: {**GOOD, "employer": "creator"})
    assert code == 0 and cards == [] and state["queue"] == {} and len(state["judged"]) == 1


def test_silent_model_is_a_failed_run_and_loses_nothing(monkeypatch, tmp_path):
    queue = {tn.role_key(job()): job()}
    code, cards, state = run(monkeypatch, tmp_path, {"ids": [], "records": {}, "queue": queue}, lambda j: None)
    assert code == 1 and cards == [] and state["queue"] == queue


def test_log_never_shows_the_models_words(monkeypatch, tmp_path, capsys):
    queue = {tn.role_key(job()): job()}
    run(monkeypatch, tmp_path, {"ids": [], "records": {}, "queue": queue}, lambda j: GOOD)
    out = capsys.readouterr().out
    assert "SECRET-PROFILE" not in out and "Reklam videosu" not in out


def test_watcher_queues_instead_of_sending(monkeypatch, tmp_path):
    source, path = tmp_path / "jobs.json", tmp_path / "state.json"
    source.write_text(json.dumps({"new_jobs": [job(verified_live=True)]}))
    path.write_text(json.dumps({"ids": [], "records": {}}))
    monkeypatch.setattr(tn, "STATE_PATH", str(path))
    monkeypatch.setattr(tn, "config", lambda: {"daily_pick": True})
    monkeypatch.setattr(tn, "send", lambda *a, **k: (_ for _ in ()).throw(AssertionError("sent")))
    monkeypatch.setattr(tn.sys, "argv", ["telegram_notify.py", str(source)])
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    tn.main()
    assert list(json.loads(path.read_text())["queue"]) == [tn.role_key(job())]


def test_merge_keeps_both_queues_but_not_judged_jobs():
    a = {"records": {}, "ids": [], "queue": {"x": {}, "y": {}}, "judged": {}}
    b = {"records": {"z": {"last_sent": "2026"}}, "ids": [], "queue": {"w": {}, "z": {}}, "judged": {"y": "2026"}}
    merged = merge_state.merge(a, b)
    assert set(merged["queue"]) == {"x", "w"} and set(merged["judged"]) == {"y"}


def test_old_queue_entries_expire():
    old = job(queued_at=(NOW - timedelta(days=11)).isoformat())
    assert dp.fresh_queue({"queue": {"k": old}}, NOW) == {}


def test_hiring_globally_from_an_office_is_not_remote():
    from final_filter import open_to_turkey
    office = {"title": "Video Editor", "location": "London, England, United Kingdom", "description": "As we hire globally, benefits vary by location."}
    assert not open_to_turkey(office)
    assert open_to_turkey({**office, "description": "Fully remote role. We hire globally."})


def test_a_rebuilt_record_does_not_use_up_the_day():
    stamp = NOW.isoformat()
    assert dp.sent_today({"a": {"last_sent": stamp}, "b": {"last_sent": stamp, "restored": True}}, NOW) == 1


def test_no_cards_at_night_unless_started_by_hand():
    night, morning = (datetime(2026, 12, 23, hour, tzinfo=timezone.utc) for hour in (1, 6))
    assert dp.quiet(night, "workflow_run") and dp.quiet(night, "schedule")
    assert not dp.quiet(night, "workflow_dispatch") and not dp.quiet(morning, "schedule")


def test_older_cards_can_be_prepared_again(monkeypatch, tmp_path):
    monkeypatch.setenv("AGAIN", "acme 1")
    monkeypatch.setattr(dp, "again", lambda names, profile, state: state.update(contacted={names: True}))
    code, cards, state = run(monkeypatch, tmp_path, {"ids": [], "records": {}}, lambda j: GOOD)
    assert code == 0 and cards == [] and state["contacted"] == {"acme 1": True}


def test_again_sends_the_message_only_for_named_companies(monkeypatch):
    sent = []
    monkeypatch.setattr(dp.freehire_bridge, "collect", lambda: [job(1, verified_live=True), job(2, verified_live=True)])
    monkeypatch.setattr(dp.application_note, "write", lambda j, p: "NOTE")
    monkeypatch.setattr(dp.outreach, "prepare", lambda j, n, s: "DRAFTS")
    monkeypatch.setattr(tn, "send", lambda text, **k: sent.append(text) or True)
    dp.again("Acme 1", "p", {})
    assert len(sent) == 2 and "Acme 1" in sent[0] and "<pre>NOTE" in sent[0] and sent[1] == "DRAFTS"


def test_office_job_with_a_few_remote_days_is_not_open():
    text = ("Edit video ads with AI tools. Enjoy one work-from-home day each week - plus 20 extra remote days "
            "from anywhere in the world.")
    office = job(location="Kaunas, Lithuania", is_remote=None, verified_live=True, description=text)
    assert tn.rejection(office) is not None
    assert tn.rejection({**office, "description": "Edit video ads. Fully remote, work from anywhere."}) is None


def test_too_many_required_years():
    from final_filter import required_years as years
    ask = lambda text: years({"description": text})
    assert ask("5+ years of professional video editing, mostly for DTC") == 5
    assert ask("* 5+ years of Leadership Experience: you have managed") == 5
    assert ask("2-5 years of professional experience editing content") == 2
    assert ask("At least 3 years of experience in video editing") == 3
    assert ask("We have over 10 years of experience in marketing. Travel vouchers after 5 years.") == 0


def test_the_model_sees_requirements_at_the_end_of_a_long_ad():
    text = job_judge.excerpt("Intro. " + "About our brand. " * 400 + "Must have: 8-figure DTC brands. " + "Perks. " * 300)
    assert text.startswith("Intro.") and "8-figure DTC brands" in text and len(text) < 4200


def test_a_missing_must_have_is_a_warning_on_the_card(monkeypatch, tmp_path):
    gap = {**GOOD, "missing": "Moda markası deneyimi", "missing_is_key": True}
    assert job_judge.suits(gap) and job_judge.warning({**gap, "missing": "none"}) == ""
    _, cards, _ = run(monkeypatch, tmp_path, {"ids": [], "records": {}, "queue": {tn.role_key(job()): job()}}, lambda j: gap)
    assert "⚠️" in cards[0] and "Moda markası deneyimi" in cards[0]


def test_stated_pay_under_the_floor_is_dropped(monkeypatch):
    monkeypatch.setattr(tn, "config", lambda: {"min_monthly_usd": 2200})
    for low in ("$1000-1500/ay", "$1500-2000/ay", "$9,600-15,000/yıl", "18,000-24,000 EUR/year", "$1.5K a month"):
        assert tn.pay_too_low(job(salary=low)), low
        assert tn.rejection(job(salary=low, verified_live=True)) == "low_pay"
    for fine in ("$1500-3500/ay", "$4000-6000/ay", "$2200/ay", "$30,000-$50,000", "$9000–$25k/mo", "₹300K–₹600K a year",
                 "50 an hour", "12-15 USD", "Not listed", "", None):
        assert not tn.pay_too_low(job(salary=fine)), fine


def test_no_floor_set_keeps_every_pay(monkeypatch):
    monkeypatch.setattr(tn, "config", lambda: {})
    assert not tn.pay_too_low(job(salary="$500/ay"))
