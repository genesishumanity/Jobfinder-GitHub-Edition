from datetime import datetime, timezone

import freehire_bridge as fb
from discovery_lanes import ROLE_TERMS

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)


def row(**over):
    base = {"public_slug": "x", "title": "Video Editor", "company": "Acme", "source": "ashby", "location": "Remote",
            "description": "Edit paid social ads for ecommerce brands. Work from anywhere in the world.", "countries": ["tr"],
            "posted_at": "2026-12-15T00:00:00Z", "last_seen_at": "2026-12-20T00:00:00Z",
            "enrichment": {"employment_type": "full_time"}, "apply_url": "https://freehire.me/api/v1/go/x"}
    return {**base, **over}


def test_open_role_is_wanted():
    assert fb.wanted(row(), NOW)
    assert fb.wanted(row(title="Creative Design Team Lead (AI & Performance Marketing)"), NOW)


def test_dead_old_or_reposted_is_not():
    assert not fb.wanted(row(last_seen_at="2026-11-20T00:00:00Z"), NOW)
    assert not fb.wanted(row(posted_at="2026-09-01T00:00:00Z"), NOW)
    assert not fb.wanted(row(closed_at="2026-12-21T00:00:00Z"), NOW)
    assert not fb.wanted(row(source="linkedin"), NOW)


def test_place_must_include_turkey():
    plain = "Edit paid social ads for ecommerce brands."
    assert not fb.wanted(row(description=plain), NOW)
    assert not fb.wanted(row(description=plain, location="Latin America (Remote)"), NOW)
    assert fb.wanted(row(description=plain, location="Poland; Turkey; Spain"), NOW)
    assert fb.wanted(row(description=plain, countries=[str(n) for n in range(127)]), NOW)


def test_europe_wide_is_labelled_and_needs_no_eu_permit():
    europe = row(description="Remote-first, based anywhere in Europe.")
    assert fb.wanted(europe, NOW) and "Türkiye'yi sor" in fb.to_job(europe)["location"]
    assert not fb.wanted(row(description="Based anywhere in Europe. EU work permit required."), NOW)


def test_wrong_roles_stay_out():
    for title in ("Videographer", "Graphic Designer", "Part-Time Video Editor", "Creative Strategist", "Game Producer"):
        assert not fb.wanted(row(title=title), NOW)


def test_creative_lead_is_a_searched_role():
    assert ROLE_TERMS.search("AI Creative Lead") and ROLE_TERMS.search("Creative Team Lead")


def test_a_named_region_beats_work_from_anywhere():
    import telegram_notify as tn
    text = "This a Full Remote job, the offer is available from: {} We edit ads. Fully remote, from anywhere in the world."
    assert not fb.wanted(row(source="jobgether", description=text.format("South America, Latin America, Colombia")), NOW)
    assert not fb.wanted(row(title="Short Form Video Editor (LATAM)"), NOW)
    assert tn.precision_blocked({"title": "Video Editor (LATAM)", "location": "Worldwide"}) == "country_restricted"
