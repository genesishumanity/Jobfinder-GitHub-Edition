import hiring_posts as h

GOOD = {"url": "https://www.linkedin.com/posts/jane_hiring-video-editor-123", "title": "Jane Doe on LinkedIn: We're hiring a Video Editor | LinkedIn",
        "snippet": "We're hiring a full-time Video Editor. Fully remote, work from anywhere. DM me."}


def test_accepts_genuine_post():
    assert h.acceptable(GOOD)


def test_rejects_non_post_contract_us_only_and_missing_cues():
    assert not h.acceptable({**GOOD, "url": "https://example.com/x"})
    assert not h.acceptable({**GOOD, "snippet": "We're hiring a Video Editor on a freelance basis. Remote."})
    assert not h.acceptable({**GOOD, "snippet": "We're hiring a Video Editor. Remote, must be located in the United States."})
    assert not h.acceptable({**GOOD, "title": "Jane on LinkedIn: Great reel", "snippet": "Great reel from our team, remote culture."})


def test_card_and_id():
    c = h.card(GOOD)
    assert "Paylaşımı aç" in c and "| LinkedIn" not in c
    assert h.post_id(GOOD["url"] + "?utm=1") == h.post_id(GOOD["url"])


def test_full_post_text_can_veto_a_good_snippet_and_openness_must_be_stated():
    assert not h.acceptable({**GOOD, "text": "Applicants must be located in the US."})
    assert not h.acceptable({**GOOD, "snippet": "We're hiring a full-time Video Editor. Remote. DM me."})


def test_exa_answer_keeps_recent_posts_and_card_shows_the_address():
    from datetime import datetime, timezone
    block = ("Title: Hiring: Full-Time Video Editor (Remote) | Jo\nURL: https://www.linkedin.com/posts/jo_1\n"
             "Published: %s\nAuthor: Jo\nHighlights:\n# x\n\n**Jo**: Founder.\n\n---\n\n"
             "We're hiring a full-time Video Editor. Remote, work from anywhere. Email jo@studio.com.\n\n---\n")
    hits = h.parse_exa(block % "2026-12-18T00:00:00.000Z" + "\n" + block % "2026-01-14T00:00:00.000Z",
                       datetime(2026, 12, 24, tzinfo=timezone.utc))
    assert len(hits) == 1 and hits[0]["snippet"].startswith("We're hiring") and h.acceptable(hits[0])
    assert "📧 jo@studio.com" in h.card(hits[0])


def test_freelance_only_posts_are_dropped():
    tail = "Remote, work from anywhere. #FreelanceJobs"
    assert not h.acceptable({**GOOD, "snippet": "We're hiring a Video Editor. " + tail})
    assert h.acceptable({**GOOD, "snippet": "We're hiring a Video Editor, full-time or freelance. " + tail})


def test_the_same_job_in_two_posts_is_sent_once(monkeypatch):
    cards = []
    monkeypatch.setattr(h, "collect", lambda: [dict(GOOD), {**GOOD, "url": GOOD["url"] + "-again"}])
    monkeypatch.setattr(h, "load_seen", set)
    monkeypatch.setattr(h, "save_seen", lambda seen: None)
    monkeypatch.setattr(h, "post_text", lambda url: "")
    monkeypatch.setattr(h.tn, "send", lambda text, html=False: cards.append(text) or True)
    h.main()
    assert len(cards) == 1
