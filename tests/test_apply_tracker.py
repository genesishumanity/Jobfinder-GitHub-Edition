from datetime import datetime, timedelta, timezone

import apply_assist
import apply_tracker as t
import telegram_notify as tn


def test_job_id_stable_and_opaque():
    assert t.job_id("acme|editor|remote") == t.job_id("acme|editor|remote")
    assert "acme" not in t.job_id("acme|editor|remote") and len(t.job_id("x")) == 10


def test_keyboard_flow_and_callback_size():
    jid = t.job_id("a|b|c")
    kb = t.keyboard(jid)
    data = [b["callback_data"] for b in kb["inline_keyboard"][0]]
    assert all(len(d.encode()) <= 64 for d in data)
    assert t.parse_callback(data[0]) == (jid, "d")
    state = t.load_state("/nonexistent/x.json")
    assert t.apply_action(state, jid, "d") == "applied"
    assert [b["text"] for b in t.keyboard(jid, "applied")["inline_keyboard"][0]] == ["📩 Cevap geldi", "❌ Ret"]
    assert t.apply_action(state, jid, "zzz") is None
    assert t.parse_callback("garbage") is None


def test_summary_and_stale_reminder_join_records():
    key = "acme studio|video editor|remote"
    state = t.load_state("/nonexistent/x.json")
    old = (datetime.now(timezone.utc) - timedelta(days=9)).isoformat()
    state["apps"][t.job_id(key)] = {"s": "applied", "t": old, "a": old}
    assert "Video Editor — Acme Studio" in t.summary_text(state, {key: {}})
    assert "Video Editor — Acme Studio" in t.stale_reminder(state, {key: {}})
    assert t.stale_reminder(t.load_state("/nonexistent/x.json"), {}) is None


def test_state_roundtrip(tmp_path):
    path = str(tmp_path / "s.json")
    state = t.load_state(path)
    t.apply_action(state, "abc", "d")
    t.save_state(state, path)
    assert t.load_state(path)["apps"]["abc"]["s"] == "applied"


def test_email_detection():
    job = {"description": "To apply, send your resume and reel to jobs@acme.com. Questions: privacy@acme.com"}
    assert apply_assist.email_apply(job) == "jobs@acme.com"
    assert apply_assist.email_apply({"description": "contact noreply@acme.com to apply"}) == ""
    assert apply_assist.email_apply({"description": "no mail here"}) == ""


def test_note_fallback_without_secrets(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    note = apply_assist.draft_note({"title": "Video Editor", "company": "Acme"})
    assert "Acme" in note and "cnonclstudio.com" in note


def test_card_has_note_and_send_attaches_markup(monkeypatch):
    job = {"title": "Video Editor", "company": "Acme", "location": "Remote", "url": "https://x.y/z",
           "description": "Send your reel to jobs@acme.com to apply"}
    card = tn.label(job, 80, note="Hi Acme team")
    assert "jobs@acme.com" in card and "Hi Acme team" in card
    seen = {}

    class R:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return b'{"ok": true}'

    def fake(req, timeout=0):
        seen["body"] = req.data.decode()
        return R()

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t"); monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(tn.urllib.request, "urlopen", fake)
    assert tn.send("hi", reply_markup=t.keyboard("abc"))
    assert "reply_markup" in seen["body"] and "ap%3Aabc%3Ad" in seen["body"]


def test_ai_reason_on_card_and_turkey_block(monkeypatch):
    import gemini_scorer
    job = {"title": "Video Editor", "company": "Acme", "location": "Remote", "description": "x" * 400}
    def fake(j):
        j.update(ai_reason="Dünya geneli remote", ai_open_from_turkey=False, ai_full_time=True)
        return 85.0
    monkeypatch.setattr(gemini_scorer, "score_job", fake)
    assert tn.fit(job) == 0.0
    assert "🤖 Dünya geneli remote" in tn.label(job, 0)


def test_a_taken_bot_is_reported_without_the_address(monkeypatch, tmp_path, capsys):
    import apply_bot
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t"); monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(t, "STATE_PATH", str(tmp_path / "s.json"))
    monkeypatch.setattr(t.save_state, "__defaults__", (str(tmp_path / "s.json"),))
    monkeypatch.setattr(t.load_state, "__defaults__", (str(tmp_path / "s.json"),))
    answers = {"getUpdates": {"ok": False, "code": 409},
               "getWebhookInfo": {"ok": True, "result": {"url": "https://my-bot.someone.workers.dev/secret-path"}}}
    monkeypatch.setattr(apply_bot, "_api", lambda method, payload: answers.get(method, {"ok": True}))
    apply_bot.main()
    out = capsys.readouterr().out
    assert "workers.dev" in out and "secret-path" not in out and "someone" not in out
