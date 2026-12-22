import application_note as n

PROFILE = "Creative producer. At MADA in Dubai edited branded films in Premiere Pro. Contributed to a 35% increase in leads."
JOB = {"title": "Video Editor", "company": "Acme", "description": "Edit Meta ads for ecommerce brands."}
GOOD = ("I edit branded films and social content, which is close to the daily work you describe for this role at Acme.\n\n"
        "At MADA in Dubai I edited branded films in Premiere Pro and contributed to a 35% increase in leads.\n\n"
        "I work remotely from Istanbul and can start soon.")


def test_true_message_is_used_with_the_right_work():
    note = n.write(JOB, PROFILE, ask=lambda *a, **k: {"message": GOOD})
    assert note.startswith("Hi Acme team,") and "35%" in note and note.endswith("Can Öncül") and "#ugc" in note


def test_invented_facts_are_caught():
    assert n.invented(GOOD, PROFILE, JOB) == []
    assert "Netflix" in n.invented("I edited films for Netflix.", PROFILE, JOB)
    assert "8" in n.invented("I have 8 years of experience.", PROFILE, JOB)


def test_bad_or_missing_answers_fall_back_to_the_template():
    for answer in (None, {"message": GOOD.replace("MADA", "Netflix")}, {"message": "I am thrilled to apply. " + GOOD}, {"message": "Short."}):
        note = n.write(JOB, PROFILE, ask=lambda *a, answer=answer, **k: answer)
        assert "Acme" in note and "Netflix" not in note and "thrilled" not in note and "cnonclstudio.com" in note


def test_portfolio_pick_follows_the_job():
    pick = lambda title, text="": n.portfolio_pick({"title": title, "description": text})[1].split("#")[1]
    assert pick("Creative Lead") == "work"
    assert pick("Video Editor", "UGC and paid social ads") == "ugc"
    assert pick("Video Editor", "Documentary films") == "works"
    assert "Dolce" in n.portfolio_pick({"title": "Editor", "description": "beauty brand, skincare videos"})[0]


def test_a_range_may_not_be_rounded_up():
    profile = PROFILE + " Sped up delivery by 10–15%."
    assert n.invented("Sped up delivery by 15%.", profile, JOB) == ["15"]
    assert n.invented("Sped up delivery by 10-15%.", profile, JOB) == []
