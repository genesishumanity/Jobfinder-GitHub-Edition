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
