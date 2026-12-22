import copy

import discovery_lanes
import final_filter


ROLES = [
    "video editor",
    "senior video editor",
    "ai video editor",
    "short form video editor",
    "video producer",
    "creative producer",
    "ai producer",
    "ai video producer",
    "ai creative producer",
    "post production editor",
]


def _base_config():
    return {
        "locations": {
            "indeed": [{"location": "London, United Kingdom", "country": "GB"}],
            "google_jobs": [{"location": "London, United Kingdom", "country": "GB"}],
            "linkedin": [],
            "ziprecruiter": [],
        },
        "target_geography": {
            "locations": ["London", "Europe"],
            "exclude_us": True,
            "require_remote": True,
        },
        "location_filter": {"terms": ["london", "europe"]},
        "keywords": {"include": ROLES[:], "exclude": ["intern"]},
        "search_terms": {
            name: [] for name in (
                "linkedin", "indeed", "glassdoor", "google_jobs",
                "hiring_cafe", "ziprecruiter",
            )
        },
        "profile": {},
        "discovery_lanes": {"enabled": False},
    }


def test_focused_mode_keeps_exact_role_queries():
    # 2026-12-19 pivot: video editor / creative producer / AI producer.
    cfg = discovery_lanes.expand_config(copy.deepcopy(_base_config()), [])
    expected = [f"{role} remote" for role in ROLES]
    assert cfg["target_geography"]["exclude_us"] is True
    assert cfg["target_geography"]["require_remote"] is True
    assert cfg["keywords"]["include"] == ROLES
    for source in ("linkedin", "indeed", "glassdoor", "google_jobs", "ziprecruiter"):
        assert [term.casefold() for term in cfg["search_terms"][source]] == expected
    assert "project manager remote" not in cfg["search_terms"]["linkedin"]
    assert "creative director remote" not in cfg["search_terms"]["linkedin"]
    assert "video editor remote" in cfg["search_terms"]["linkedin"]
    assert "ai producer remote" in cfg["search_terms"]["linkedin"]


def test_delivery_gate_requires_remote_no_longer_requires_uk_europe_signal():
    # Explicit UK/Europe geography proof is not required, but since 2026-09-27
    # a remote role whose only stated geography is the US is rejected unless
    # the listing opens it to worldwide/EMEA/Europe candidates.
    assert final_filter.eligible_location({
        "location": "Remote - London, United Kingdom",
        "description": "AI producer role",
        "is_remote": True,
    })
    assert final_filter.eligible_location({
        "location": "Remote - Europe",
        "description": "UGC role",
        "is_remote": True,
    })
    assert not final_filter.eligible_location({
        "location": "Remote - United States",
        "description": "AI producer role",
        "is_remote": True,
    })
    assert final_filter.eligible_location({
        "location": "Remote - United States",
        "description": "AI producer role open to candidates across Europe",
        "is_remote": True,
    })
    assert final_filter.eligible_location({
        "location": "Remote",
        "description": "Worldwide AI producer role",
        "is_remote": True,
    })
    assert not final_filter.eligible_location({
        "location": "Remote - US Only",
        "description": "AI producer role",
        "is_remote": True,
    })
    assert not final_filter.eligible_location({
        "location": "London, United Kingdom",
        "description": "On-site only",
        "is_remote": False,
    })
    # Bare "Hybrid"/"Onsite" in a structured location/work_arrangement field
    # rejects even without the word "only" (careerops_bridge.py bug, fixed
    # same day).
    assert not final_filter.eligible_location({
        "location": "London, United Kingdom (Hybrid)",
        "description": "Creative Director role",
        "is_remote": False,
    })


def test_domain_gate_examples():
    from telegram_notify import domain_blocked

    assert domain_blocked({
        "title": "Pharma Project Manager",
        "description": "Requires pharma supply chain experience.",
    })
    assert not domain_blocked({
        "title": "AI Producer",
        "description": "Remote AI concept production and creative ideation.",
    })
    # Regression: a CareerOps listing (title="Associate Creative Director,
    # Copy") at Avalere Health slipped through on 2026-09-14 because
    # domain_blocked() only scanned title+description text (often empty on
    # thin ATS listings) and never looked at the company name — even though
    # the company itself is a healthcare company.
    assert domain_blocked({
        "company": "avalerehealth",
        "title": "Associate Creative Director, Copy",
        "description": "",
    })
    assert domain_blocked({
        "company": "Avalere Health",
        "title": "Associate Creative Director, Copy",
        "description": "healthcare is not a barrier",
    })
    # Company-name check shouldn't false-positive on unrelated real names.
    assert not domain_blocked({
        "company": "Wealthsimple",
        "title": "Creative Director",
        "description": "",
    })
    assert not domain_blocked({
        "company": "Wieden+Kennedy",
        "title": "Creative Director",
        "description": "ad agency creative work",
    })
    # Regression: Humana's "Creative Director" (CareerOps/workday, empty
    # description) reached Telegram on 2026-09-15 — brand-name health
    # insurer with no generic health/pharma word in the name, so the
    # substring regex above never caught it. Curated blocklist added.
    assert domain_blocked({
        "company": "Humana",
        "title": "Creative Director",
        "description": "",
    })
    assert domain_blocked({
        "company": "Stryker",
        "title": "Brand Marketing Manager",
        "description": "",
    })
    # Blocklist is exact-match, not substring — shouldn't catch a
    # similar-looking but unrelated name.
    assert not domain_blocked({
        "company": "Human Made",
        "title": "Creative Director",
        "description": "",
    })


def test_on_camera_gig_gate_examples():
    from telegram_notify import on_camera_gig_blocked

    # Real casting-call "UGC" postings found live 2026-09-16 (mostly Upwork)
    # — on-camera-talent gigs, not the strategic/coordination UGC roles Can
    # wants.
    casting_call_titles = [
        "French-Speaking UGC Creators / Spokespersons Needed – 20-40 sec Videos",
        "Need someone to create 0:30-01:00min UGC video with himself/herself",
        "Paid test for 2 UGC creators over 50 (one man, one woman, US-based)",
        "TikTok / Reels UGC Creator for Language App — $50 + $450 Viral Bonus",
        "Malayalam-Speaking UGC Creators Wanted | $50 per Video",
        "Female UGC Creator / Spokesperson / Presenter / Actress (English)",
        "Remote UGC Content Creator (On-Camera)",
    ]
    for title in casting_call_titles:
        assert on_camera_gig_blocked({"title": title}), title

    # Real strategic/coordination UGC and creative roles must not be caught.
    legitimate_titles = [
        "UGC Coordinator",
        "Remote Performance UGC Pipeline Manager (Part-Time)",
        "US UGC Campaign Manager",
        "Hands-On Creative Lead — Video, Design, AI & Luxury Social Content",
        "Meta Ads AI Creative Director/Creative Execution",
        "UGC Creator (remote/part-time)",
    ]
    for title in legitimate_titles:
        assert not on_camera_gig_blocked({"title": title}), title


def test_untrusted_source_allowlist():
    from telegram_notify import untrusted_source

    # Real junk domains found live 2026-09-17 auditing the pool: generic
    # reposting/lead-gen/subscription-harvest aggregators.
    junk_urls = [
        "https://bebee.com/job/abc",
        "https://www.jobleads.com/job/abc",
        "https://www.learn4good.com/jobs/abc",
        "https://www.mediabistro.com/jobs/abc",
        "https://www.monster.com/job/abc",
        "https://www.tealhq.com/jobs/abc",
        "https://www.upwork.com/freelance-jobs/apply/abc",
    ]
    for url in junk_urls:
        assert untrusted_source({"url": url}), url

    # Known-good sources must pass: LinkedIn, Indeed, and the ATS platforms
    # CareerOps/Remote Boards already scan directly.
    good_urls = [
        "https://www.linkedin.com/jobs/view/123",
        "https://www.indeed.com/viewjob?jk=abc",
        "https://de.indeed.com/viewjob?jk=abc",
        "https://job-boards.greenhouse.io/company/jobs/123",
        "https://jobs.lever.co/company/123",
        "https://jobs.ashbyhq.com/company/123",
        "https://company.wd5.myworkdayjobs.com/careers/job/123",
        "https://remoteok.com/remote-jobs/123",
        "https://remotive.com/remote-jobs/123",
        "https://weworkremotely.com/remote-jobs/123",
        "https://www.ziprecruiter.com/job/abc",
        "https://www.glassdoor.com/job-listing/abc",
    ]
    for url in good_urls:
        assert not untrusted_source({"url": url}), url

    # Indeed's "url" is the trusted listing page even when "direct_url"
    # (the apply link) points off-site to the employer's own ATS — the
    # gate must key on discovery source, not apply destination.
    assert not untrusted_source({
        "url": "https://de.indeed.com/viewjob?jk=abc",
        "direct_url": "https://www.la-red.de/jobs/creative-director/",
    })


def test_gig_marketplace_gate_examples():
    from telegram_notify import gig_marketplace_blocked, untrusted_source

    # Real junk found live 2026-09-17 auditing a week of Telegram deliveries:
    # Upwork freelance micro-gigs — caught by untrusted_source()'s allowlist
    # (upwork.com isn't a trusted domain), not by gig_marketplace_blocked()
    # (that only needs to catch marketplace accounts posting under their own
    # brand on an otherwise-trusted domain, see below).
    assert untrusted_source({
        "company": "Upwork",
        "title": "Cavalier Dog Owner UGC Long Term!",
        "url": "https://www.upwork.com/freelance-jobs/apply/x",
    })
    assert untrusted_source({
        "company": "Upwork",
        "title": "Set up a WhatsApp AI Lead-Qualification System (respond.io + Zapier)",
        "url": "https://www.upwork.com/freelance-jobs/apply/y",
    })

    # Recruiting/talent-pool platforms posting under their own brand as if
    # they were the employer, on an otherwise-trusted domain (LinkedIn) —
    # this is what gig_marketplace_blocked() actually needs to catch.
    assert gig_marketplace_blocked({
        "company": "Jobgether",
        "title": "Creative Lead – DTC & Performance Creative",
        "url": "https://www.linkedin.com/jobs/view/123",
    })
    assert gig_marketplace_blocked({
        "company": "HireLATAM",
        "title": "Remote Performance UGC Pipeline Manager (Part-Time)",
        "url": "https://recruiterflow.com/jobs/abc",
    })
    assert gig_marketplace_blocked({
        "company": "Jobs for Lebanon",
        "title": "Remote UGC Content Creator (On-Camera) Job at Jobs for Lebanon in New York",
        "url": "https://www.mediabistro.com/jobs/xyz",
    })
    # Real employers must not be caught, including on LinkedIn/Upwork-adjacent
    # domains that aren't actually the gig-marketplace domains themselves.
    assert not gig_marketplace_blocked({
        "company": "Stripe",
        "title": "Creative Director, Event Design",
        "url": "https://www.linkedin.com/jobs/view/456",
    })
    assert not gig_marketplace_blocked({
        "company": "Everyday Dose Inc.",
        "title": "Senior Creative Producer",
        "url": "https://boards.greenhouse.io/everydaydose/jobs/789",
    })


def test_off_mission_role_gate_examples():
    from telegram_notify import off_mission_role

    # Titles outside the three approved families (video editor, creative /
    # video producer, AI producer) must be rejected at delivery time even if a
    # board's fuzzy search surfaced them. Includes the retired Dubai-era roles.
    off_mission_titles = [
        "Growth Marketing Manager - Paid Social (Berlin, Germany)",
        "Creative Director",
        "Senior Creative Strategist",
        "Brand Strategist",
        "Associate Creative Director",
        "Digital Strategy Manager",
        "Copy Editor",
        "Photo Editor",
        "Music Producer",
    ]
    for title in off_mission_titles:
        assert off_mission_role({"title": title}), title

    on_mission_titles = [
        "Video Editor",
        "Senior Video Editor (Remote)",
        "Short-Form Video Editor - TikTok & Reels",
        "AI Video Editor",
        "Creative Producer",
        "Video Producer",
        "AI Producer",
        "AI Video Producer",
        "Generative AI Video Artist",
        "Post-Production Editor",
    ]
    for title in on_mission_titles:
        assert not off_mission_role({"title": title}), title


def test_remote_plausible_ignores_unrelated_hybrid_mentions():
    from telegram_notify import remote_plausible

    # Real false-reject found 2026-09-16: Darkroom's "Specialist, Creative
    # Strategy" said "This is a fully remote role" but was rejected because
    # unrelated company-culture boilerplate later mentioned "expected to work
    # hybrid" for people near their NY/Lisbon HQs, not this role.
    assert remote_plausible({
        "title": "Specialist, Creative Strategy",
        "location": "Portugal",
        "description": (
            "This is a fully remote role supporting a team in the EST time zone. "
            "Remote-First Culture: Many roles are fully remote. Employees based in "
            "or near our New York or Lisbon HQs are expected to work hybrid with "
            "weekly in-office time."
        ),
    })
    # A listing whose *own* role is hybrid must still be rejected, even when
    # the only signal is in free-text description (no structured field).
    assert not remote_plausible({
        "title": "Associate Creative Director (Art)",
        "location": "London, England, United Kingdom",
        "description": "Hybrid role - 2 days on site in London Wall Place.",
    })
    assert not remote_plausible({
        "title": "Creative Director",
        "location": "Remote",
        "description": "This on-site role requires 3 days a week in the office.",
    })


def test_video_editing_is_now_a_target_role():
    from telegram_notify import off_mission_role, precision_blocked

    # Pure video editing used to be on the exclude list (Dubai-era mission);
    # since 2026-12-19 it is a primary target.
    for title in ["Video Editor", "Senior Video Editor", "Short-Form Video Editor"]:
        assert not off_mission_role({"title": title}), title
        assert precision_blocked({"title": title, "location": "Worldwide"}) is None, title
    # Shooting-only roles are still not what is wanted.
    for title in ["Videographer", "Camera Operator"]:
        assert precision_blocked({"title": title, "location": "Remote"}) == "wrong_role", title


def test_dead_listing_text_detects_soft_404s():
    from final_filter import DEAD_LISTING_TEXT

    # Real gap found 2026-09-17: Can reported most Indeed links "don't
    # open." dead_link() only checked HTTP status (404/410), but job boards
    # — Indeed especially — routinely serve a normal 200 OK page saying the
    # posting expired rather than a real 404, so those slipped through
    # undetected.
    dead_examples = [
        "This job posting is no longer available.",
        "This job has expired",
        "No longer accepting applications",
        "This position has been filled",
        "Diese Stellenanzeige ist nicht mehr verfügbar.",
    ]
    for text in dead_examples:
        assert DEAD_LISTING_TEXT.search(text), text

    # Must not false-positive on a live posting whose own copy happens to
    # use a similar word.
    live_examples = [
        "We are looking for a Creative Director to join our expired-content strategy team.",
        "Apply now, this role is open and accepting applications through Friday.",
    ]
    for text in live_examples:
        assert not DEAD_LISTING_TEXT.search(text), text


def test_ai_lead_generation_titles_stay_out():
    from telegram_notify import off_mission_role

    # Lead-gen / lead-qualification gigs must never pass as "AI" roles.
    for title in [
        "Set up a WhatsApp AI Lead-Qualification System (respond.io + Zapier)",
        "AI Lead Generation Specialist",
        "AI Lead Gen Manager",
        "Generative AI Engineer",
    ]:
        assert off_mission_role({"title": title}), title
    for title in ["AI Producer", "Senior AI Video Producer", "AI Producer (Remote)"]:
        assert not off_mission_role({"title": title}), title


def test_istanbul_office_roles_are_out():
    import telegram_notify
    # Can cannot take Turkish local employment (registered as working abroad,
    # no local insurance), so Istanbul office/hybrid roles never qualify.
    for arrangement in ("On-site", "Hybrid"):
        job = {"location": "Istanbul, Türkiye", "work_arrangement": arrangement,
               "description": "Senior Video Editor", "is_remote": False}
        assert not final_filter.eligible_location(job), arrangement
        assert not telegram_notify.remote_plausible(job), arrangement


def test_office_roles_are_out_but_remote_turkey_is_fine_2026_12_19():
    from telegram_notify import precision_blocked
    for job in [
        {"title": "Video Editor", "location": "Dubai, United Arab Emirates", "work_arrangement": "On-site"},
        {"title": "Creative Producer", "location": "Dubai, UAE"},
        {"title": "Video Producer", "location": "Milan, Lombardy, Italy", "work_arrangement": "Hybrid"},
        {"title": "Video Editor", "location": "Istanbul, Türkiye"},
        {"title": "AI Producer", "location": "Istanbul, Türkiye", "work_arrangement": "Hybrid"},
    ]:
        assert not final_filter.eligible_location(job), job
    # Remote roles open to Türkiye-based contractors still pass.
    for job in [
        {"title": "Video Editor", "location": "Remote - Turkey"},
        {"title": "Video Editor", "location": "Istanbul, Türkiye", "is_remote": True},
    ]:
        assert final_filter.eligible_location(job), job
        assert precision_blocked(job) is None, job
    # Remote locked to another single country is still out.
    assert precision_blocked({"title": "Video Editor", "location": "Remote - Germany"}) == "country_restricted"


def test_no_local_geos_are_scanned():
    import discovery_lanes
    cfg = discovery_lanes.expand_config({"discovery_lanes": {"enabled": True}}, slot=3)
    for src in ("linkedin", "indeed", "google_jobs"):
        for g in cfg["locations"].get(src, []):
            assert not any(w in g["location"] for w in ("Dubai", "Milan", "Istanbul")), g


def test_committed_config_uses_valid_indeed_countries():
    # "worldwide" is not a JobSpy country: every such Indeed query raised and
    # returned 0 rows (204/204 runs, 2026-12). Keep only real country names.
    import json
    cfg = json.load(open("config.json"))
    valid = {"usa", "uk", "turkey", "ireland", "netherlands", "germany", "poland", "portugal", "spain"}
    for geo in cfg["locations"]["indeed"]:
        assert geo["country"].lower() in valid, geo
    assert not any(w in json.dumps(cfg["locations"][src]).lower()
                   for src in ("linkedin", "indeed", "google_jobs") for w in ("dubai", "istanbul"))


def test_us_restriction_in_title_is_rejected():
    job = {"title": "Associate Creative Director Copy (Remote US)", "location": "Anywhere",
           "description": "", "is_remote": True}
    assert not final_filter.eligible_location(job)
    job["title"] = "Associate Creative Director Copy (Remote)"
    assert final_filter.eligible_location(job)


def test_delivery_accepts_turkish_titles():
    from discovery_lanes import ROLE_TERMS
    for title in ("Video Editörü", "Video Kurgu Uzmanı", "Kreatif Prodüktör"):
        assert ROLE_TERMS.search(title), title
    for title in ("Growth Marketing Manager", "Art Director", "Account Director",
                  "Creative Director", "Marka Stratejisti"):
        assert not ROLE_TERMS.search(title), title


def test_config_can_turn_off_appended_remote_terms():
    cfg = _base_config()
    cfg["discovery_lanes"] = {"enabled": False, "append_remote_terms": False}
    cfg["search_terms"]["linkedin"] = ["creative director"]
    out = discovery_lanes.expand_config(copy.deepcopy(cfg), [])
    assert out["search_terms"]["linkedin"] == ["creative director"]


def test_off_mission_title_blockers():
    import telegram_notify
    for title in ("Junior Video Editor", "Video Editor (Dutch speaking)",
                  "Video Editor Intern", "Stage Creative Producer"):
        assert telegram_notify.off_mission_role({"title": title}), title
    for title in ("Senior Video Editor", "Creative Producer, International", "AI Video Producer"):
        assert not telegram_notify.off_mission_role({"title": title}), title


def test_role_terms_cover_ai_creative_production_titles():
    from discovery_lanes import ROLE_TERMS

    for title in ["AI Video Creator", "AI Content Producer", "Generative AI Video Artist",
                  "GenAI Creative Producer", "AI Artist", "AI Filmmaker", "AI Producer",
                  "Video Editor", "Senior Video Editor", "Creative Producer", "Video Producer"]:
        assert ROLE_TERMS.search(title), title
    for title in ["Generative AI Engineer", "AI Lead Generation Specialist",
                  "Senior Creative Recruiter", "Machine Learning Engineer",
                  "Creative Strategist", "Creative Director"]:
        assert not ROLE_TERMS.search(title), title


def test_precision_gate_blocks_unusable_listings():
    from telegram_notify import precision_blocked

    assert precision_blocked({"title": "UGC Dog Creator", "location": "Anywhere"}) == "wrong_role"
    assert precision_blocked({"title": "Video Editor (Remote, Fashion, LA)", "location": "Anywhere"}) == "wrong_role"
    assert precision_blocked({"title": "Video Editor", "location": "Anywhere",
                              "description": "Must be authorized to work in the United States."}) == "us_only"
    assert precision_blocked({"title": "Video Producer", "location": "Anywhere",
                              "description": "Benefits: medical, dental, and vision, 401(k)."}) == "us_employment"
    assert precision_blocked({"title": "Senior Video Editor", "location": "Remote - Honduras"}) == "country_restricted"
    assert precision_blocked({"title": "Creative Producer", "location": "London, England, United Kingdom"}) == "country_restricted"
    assert precision_blocked({"title": "Video Editor", "location": "Dubai, United Arab Emirates"}) == "country_restricted"

    for ok in [
        {"title": "AI Creative Producer", "location": "EMEA"},
        {"title": "Video Editor", "location": "Istanbul, Türkiye", "is_remote": True},
        {"title": "Creative Producer", "location": "Worldwide"},
    ]:
        assert precision_blocked(ok) is None, ok
    # 2026-12-22: silence about location is no longer good enough to send a card.
    for unclear in ("Remote", "Europe", "Istanbul, Türkiye", "", "Anywhere"):
        assert precision_blocked({"title": "Creative Producer", "location": unclear}) == "no_turkey_evidence", unclear


def test_gemini_stops_calling_after_quota_error(monkeypatch):
    import io
    import urllib.error
    import gemini_scorer

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("CANDIDATE_PROFILE", "creative strategist")
    monkeypatch.setattr(gemini_scorer, "_UNAVAILABLE", False)
    calls = []

    def quota(*args, **kwargs):
        calls.append(1)
        raise urllib.error.HTTPError("https://x", 429, "quota", {}, io.BytesIO(b"quota"))

    monkeypatch.setattr(gemini_scorer.urllib.request, "urlopen", quota)
    job = {"title": "Creative Strategist", "company": "X", "description": "remote"}
    assert gemini_scorer.score_job(job) is None
    assert gemini_scorer.score_job(job) is None
    assert len(calls) == 1


def test_mandate_gate_and_brief_2026_12_19():
    from telegram_notify import precision_blocked, role_brief

    # Down-ranked craft/junior roles, forced relocation, unspoken languages.
    for title in ["Social Media Manager", "Junior Video Editor", "Graphic Designer",
                  "Marketing Coordinator", "Videographer"]:
        assert precision_blocked({"title": title, "location": "Remote"}) == "wrong_role", title
    assert precision_blocked({"title": "Video Editor (Relocation to Bahrain Required)",
                              "location": "Istanbul, Türkiye"}) == "country_restricted"
    assert precision_blocked({"title": "Video Editor", "location": "Istanbul, Türkiye",
                              "description": "Fluent in Italian and English."}) == "language_required"
    assert precision_blocked({"title": "Video Editor", "location": "Worldwide",
                              "description": "Fluent English; Italian is a plus."}) is None

    stretch = role_brief({"title": "Head of Video Production", "description": "8+ years agency experience required."})
    assert stretch["priority"] == "Stretch" and "long agency tenure" in stretch["gaps"]
    primary = role_brief({"title": "AI Video Editor", "location": "Worldwide",
                          "description": "Short-form video editing in Premiere, Runway and Kling for campaigns."})
    assert primary["priority"] == "Apply now"
    assert "video editing" in primary["fits"] and primary["angle"].startswith("AI previs")
    assert primary["owner"] == "Head of Video / Production Lead"


def test_daily_check_2026_10_04_leaks():
    from telegram_notify import precision_blocked

    # Delivered 2026-10-01..03 and out of mandate.
    for title in ["Senior Art Director", "Associate Creative Director, Design",
                  "Head of Brand Design and Creative"]:
        assert precision_blocked({"title": title, "location": "Worldwide"}) == "wrong_role", title
    italian = ("Cerchiamo un Art Director freelance che lavori a stretto contatto con il team. "
               "Requisiti: esperienza nel social-first.")
    assert precision_blocked({"title": "Creative Lead", "location": "Dubai, UAE",
                              "description": italian}) == "language_required"
    # Still allowed.
    for title in ["Conceptual Art Director", "Creative Performance Lead", "Creative Director",
                  "Creative Strategist, Growth Marketing"]:
        assert precision_blocked({"title": title, "location": "Worldwide"}) is None, title


def test_contact_links_are_linkedin_people_searches():
    from telegram_notify import contact_links, label

    text = contact_links({"company": "Stellar Tech"})
    assert text.startswith("👤 Kime yaz:")
    assert text.count("https://www.linkedin.com/search/results/people/?keywords=") == 3
    assert "%22Stellar%20Tech%22" in text
    assert contact_links({"company": ""}) == ""
    assert contact_links({"company": "Confidential"}) == ""
    card = label({"title": "Creative Producer", "company": "Stellar Tech", "url": "https://x"}, 80)
    assert "Kime yaz" in card and "<blockquote expandable>" in card and "İlanı aç" in card


def test_telegram_card_is_compact_and_collapses_country_lists():
    from telegram_notify import label, short_location
    countries = ", ".join(["albania", "armenia", "brazil", "georgia", "india", "turkey", "vietnam"])
    assert short_location(countries) == "7 ülke · Türkiye dahil ✅"
    assert "Türkiye listede yok" in short_location("albania, armenia, brazil, georgia, india, vietnam")
    assert short_location("Worldwide") == "Worldwide"
    card = label({"title": "Video Editor <b>", "company": "A&B", "location": countries,
                  "url": "https://x/?a=1&b=2", "ats": "Himalayas"}, 91.2)
    head, _, rest = card.partition("<blockquote expandable>")
    assert len(head.splitlines()) <= 4
    assert "&lt;b&gt;" in head and "A&amp;B" in head and "İstanbul" not in card
    assert "Fit 91" in head


def test_landing_signals_rank_contract_worldwide_fresh_roles():
    from datetime import date
    from telegram_notify import landing_signals

    today = date(2026, 9, 28)
    fast = {"title": "Creative Producer (Contract)", "location": "Worldwide",
            "description": "International contractor, work from anywhere.", "posted_at": "2026-09-27"}
    assert landing_signals(fast, today) == ["Kontrat", "Worldwide", "Yeni (≤3 gün)"]

    slow = {"title": "Creative Lead", "location": "Remote - Europe",
            "description": "Full-time role.", "date_posted": "Tue, 25 Aug 2026 10:00:00 +0000"}
    assert landing_signals(slow, today) == []
    assert landing_signals({"title": "Creative Lead", "posted_at": "not a date"}, today) == []


def test_blank_field_on_rescrape_is_not_a_resend_2026_10_10():
    from telegram_notify import material_changed
    assert not material_changed("150-350 USD||True", "||True")
    assert not material_changed("150-350 USD||True", "150-350 USD||True")
    assert material_changed("150-350 USD||True", "400-600 USD||True")
    assert material_changed("||True", "|remote|True")


def test_engineering_manager_is_wrong_role_2026_10_11():
    from telegram_notify import precision_blocked
    assert precision_blocked({"title": "AI Lead / Engineering Manager", "location": "Europe"}) == "wrong_role"
    assert precision_blocked({"title": "AI Lead", "location": "EMEA"}) is None


def test_multilingual_russian_role_is_blocked_2026_10_12():
    from telegram_notify import precision_blocked
    assert precision_blocked({"title": "Head of Brand & Marketing (Multilingual Russian)",
                              "location": "Dubai, United Arab Emirates"}) == "wrong_role"
    assert precision_blocked({"title": "Head of Brand", "location": "Dubai, UAE",
                              "description": "Fluent Russian is required."}) == "language_required"


def test_interior_and_retail_design_roles_are_wrong_role_2026_10_13():
    from telegram_notify import precision_blocked
    for title in ["Senior Creative Retail Design Manager", "ID Creative Lead", "Interior Design Creative Lead"]:
        assert precision_blocked({"title": title, "location": "Istanbul, Türkiye"}) == "wrong_role", title
    assert precision_blocked({"title": "Creative Producer", "location": "Remote - Türkiye"}) is None


def test_same_role_with_location_variants_is_one_key_2026_10_15():
    from telegram_notify import normalize_key, role_key
    a = role_key({"company": "Chalhoub Group", "title": "Senior Creative Manager", "location": "Dubai, DU, United Arab Emirates"})
    b = role_key({"company": "Chalhoub Group", "title": "Senior Creative Manager", "location": "Dubai, Dubai, United Arab Emirates"})
    assert a == b == "chalhoub group|senior creative manager|dubai, united arab emirates"
    # Titles may contain "|"; only the location segment is normalized.
    assert normalize_key("al-futtaim|head of creative lab | al- futtaim automotive|dubai, dubai, united arab emirates") \
        == "al-futtaim|head of creative lab | al- futtaim automotive|dubai, united arab emirates"


def test_send_falls_back_to_plain_text_when_telegram_rejects_html(monkeypatch):
    import io
    import urllib.error
    import telegram_notify

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "c")
    sent = []

    class _Ok:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self): return b'{"ok": true}'

    def fake_urlopen(request, timeout=0):
        body = request.data.decode()
        sent.append(body)
        if "parse_mode=HTML" in body:
            raise urllib.error.HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b"{}"))
        return _Ok()

    monkeypatch.setattr(telegram_notify.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(telegram_notify.json, "load", lambda r: {"ok": True})
    assert telegram_notify.send("<b>Hi</b> <blockquote expandable>x</blockquote>", html=True) is True
    assert len(sent) == 2 and "parse_mode" not in sent[1] and "%3Cb%3E" not in sent[1]
