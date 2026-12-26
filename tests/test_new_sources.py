import json

import pytest

import ats_sweep
import remote_boards_bridge as r
import telegram_notify as t

AD = "We make AI video ads for Meta with Kling and Runway."


def page(place="Worldwide", kind="Fulltime", text=AD, title="AI Video Editor", until="2999-01-01", pay=(1500, 2000), extra=""):
    data = {"@type": "JobPosting", "title": title, "description": text, "datePosted": "2026-12-20T10:00:00",
            "validThrough": until, "hiringOrganization": {"name": "Acme"}}
    if pay:
        data["baseSalary"] = {"@type": "MonetaryAmount", "currency": "USD", "value": {"minValue": pay[0], "maxValue": pay[1], "unitText": "MONTH"}}
    return (f'<script type="application/ld+json">{json.dumps(data)}</script><strong id="salary-suggestion">$900-1100</strong>{extra}'
            f'<span class="location-text">{place}</span><div>Employment: {kind}</div><b>2 years of experience</b>')


def test_djinni_keeps_only_worldwide_full_time():
    url = "https://djinni.co/jobs/1-x/"
    job = r.djinni_job(url, page())
    assert job["company"] == "Acme" and job["salary"] == "$1500-2000/ay" and job["date_posted"] == "2026-12-20"
    assert t.rejection({**job, "salary": "", "verified_live": True}) is None
    for bad in ({"place": "Ukraine"}, {"kind": "Part-time"}, {"until": "2020-01-01"},
                {"text": "Freelance Consulting"}, {"text": "Our channel has 300,000+ subscribers"}):
        assert r.djinni_job(url, page(**bad)) is None, bad
    assert r.djinni_job(url, "") is None


def test_djinni_pay_is_the_jobs_own():
    url = "https://djinni.co/jobs/1-x/"
    assert r.djinni_job(url, page(pay=None))["salary"] == ""  # the average of similar jobs is not this job's pay
    assert r.djinni_job(url, page(extra="<small> Considering up to $2500 </small>"))["salary"] == "$1500-2500/ay"


@pytest.mark.parametrize("title", [
    "Video Content Editor", "Motion Designer (Paid Ads Creatives, AI-first)", "Motion Designer / Video Editor",
    "AI Motion Designer", "UGC Ad Editor", "Creative Lead"])
def test_titles_that_were_missed(title):
    job = {"title": title, "description": "Full-time, work from anywhere in the world.", "location": "Worldwide", "is_remote": True}
    assert ats_sweep.is_role(title) and not t.off_mission_role(job) and t.precision_blocked(job) is None


@pytest.mark.parametrize("title", ["Motion Designer", "Graphic Designer", "Copy Editor", "Photo Editor", "Marketing Designer + AI Video Creator",
                                   "Social Media Editor", "Content Editor"])
def test_other_crafts_stay_out(title):
    job = {"title": title, "description": "Full-time, work from anywhere in the world.", "location": "Worldwide", "is_remote": True}
    assert t.off_mission_role(job) or t.precision_blocked(job)


def test_employment_wording():
    job = {"title": "Video Editor (contract)", "description": "A full-time, fully remote contract role."}
    assert not t.not_full_time(job)
    assert t.not_full_time({**job, "description": "Remote."})
    assert not t.not_full_time({"title": "Editor", "description": "This is a contract role.", "job_type": "full_time"})
    assert t.not_full_time({"title": "Editor", "description": "Work on-demand basis."})
