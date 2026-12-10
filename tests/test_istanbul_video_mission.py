"""Offline coverage for the Istanbul discovery and Telegram gates."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from discovery_lanes import expand_config, target_location
import video_mission as m

ROOT = Path(__file__).resolve().parents[1]
ASHBY = "https://jobs.ashbyhq.com/example/12345678-1234-5678-9abc-123456789abc"
WORKABLE = "https://apply.workable.com/example/j/ABC123/"
LINKEDIN = "https://tr.linkedin.com/jobs/view/video-editor-at-example-1234567890"


class VideoMissionTest(unittest.TestCase):
    def test_discovery_uses_new_queries_and_locales(self):
        config = expand_config({"profile": {"mission": m.NAME}, "discovery_lanes": {"enabled": False}}, slot=1)
        self.assertIn("video editor remote", config["search_terms"]["linkedin"])
        self.assertIn("short-form video editor remote", config["search_terms"]["google_jobs"])
        self.assertTrue(any("video editor" in q for q in config["google_jobs"]["queries"]))
        self.assertIn("Turkey", [geo["country"] for geo in config["locations"]["indeed"]])
        self.assertNotIn("Dubai", repr(config["locations"]))
        self.assertTrue(target_location("İstanbul, Türkiye", include_turkey=True))

    def test_titles(self):
        for title in ("Video Content Editor", "Video Editor & Motion Graphic Designer",
                      "Kurgu Editörü", "Video Editörü", "Creative Producer", "AI Video Designer", "AI Video Creator"):
            self.assertTrue(m.role_matches(title), title)
        for title in ("Brand Strategist", "AI Lead", "Social Media Manager", "Video Producer Intern"):
            self.assertFalse(m.role_matches(title), title)

    def test_turkey_structured_and_foreign_headline_with_proof(self):
        for job in (
            {"location": "Turkey", "work_arrangement": "Remote"},
            {"location": "İstanbul, Türkiye", "description": "Tam zamanlı, tamamen uzaktan çalışma."},
            {"location": "London", "is_remote": True, "description": "Locations: Germany, Turkey, UK."},
            {"location": "Remote", "description": "This role is fully remote. Open to candidates in Turkey."},
            {"location": "Remote EMEA", "eligible_locations": ["TR", "DE"]},
            {"location": "Remote", "description": "Dubai-based company. Work from anywhere. Hiring in Türkiye."},
        ):
            self.assertEqual(m.location_decision(job), "turkey", job)

    def test_country_locks_override_generic_worldwide_labels(self):
        for job in (
            {"location": "Worldwide", "description": "Applicants must be located in the United States."},
            {"location": "Anywhere in the World", "description": "<p>This is a remote role based in the United States.</p>"},
            {"location": "Remote EMEA", "description": "Location: Egypt (Cairo or remote)."},
            {"location": "Anywhere", "eligible_locations": ["Portugal", "Spain"]},
            {"location": "Remote", "description": "We're hiring remote anywhere in the EU."},
            {"location": "Worldwide", "description": "This role is open worldwide except Turkey."},
            {"location": "Turkey, Remote", "description": "Must have the right to work in the UK."},
        ):
            self.assertEqual(m.location_decision(job), "country_restricted", job)

    def test_remote_is_not_country_or_office_proof(self):
        for job in (
            {"location": "Remote EMEA"},
            {"location": "Anywhere", "ats": "GoogleJobs"},
            {"location": "Remote"},
            {"location": "İstanbul, Türkiye", "description": "Our remote clients span continents."},
            {"location": "Dubai", "description": "We work with a global team."},
        ):
            self.assertNotIn(m.location_decision(job), ("turkey", "worldwide"), job)
        self.assertEqual(m.location_decision({"location": "Dubai, Onsite"}), "not_remote")
        self.assertEqual(m.location_decision({"location": "Türkiye", "workplace_type": "Hybrid"}), "not_remote")

    def test_globally_remote_with_timezone_overlap(self):
        job = {"location": "Remote", "description": "Work from anywhere. Overlap with UK working hours."}
        self.assertEqual(m.location_decision(job), "worldwide")

    def test_application_ids(self):
        for base, variation in (
            (ASHBY, ASHBY.replace("/example/", "/Example/") + "/application?utm_campaign=site"),
            (WORKABLE, WORKABLE + "apply?ref=partner"),
            (LINKEDIN, "https://www.linkedin.com/jobs/view/1234567890/?trk=share"),
        ):
            self.assertEqual(m.application_url_key(base), m.application_url_key(variation))
        self.assertNotEqual(m.application_url_key(WORKABLE), m.application_url_key(WORKABLE.replace("ABC123", "XYZ999")))

    def test_private_applied_list_and_bad_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "applied_jobs.local.json"
            p.write_text(json.dumps({"urls": [ASHBY]}), encoding="utf-8")
            keys = m.applied_keys(p, json.dumps([WORKABLE]))
            self.assertTrue(m.already_applied({"direct_url": ASHBY + "/application"}, keys))
            self.assertTrue(m.already_applied({"url": WORKABLE + "apply"}, keys))
            self.assertFalse(m.already_applied({"url": LINKEDIN}, keys))
            with self.assertRaises(ValueError):
                m.applied_keys(p, "{}")

    def test_dry_run_entry_point_without_network_or_side_effects(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for file in ("telegram_notify.py", "delivery_ledger.py", "final_filter.py", "video_mission.py"):
                (directory / file).write_bytes((ROOT / file).read_bytes())
            (directory / "config.json").write_text(json.dumps({"profile": {"mission": m.NAME}}), encoding="utf-8")
            (directory / "applied_jobs.local.json").write_text(json.dumps({"urls": [ASHBY, WORKABLE]}), encoding="utf-8")
            rows = [
                {"title": "Video Editor", "company": "Turkey demo", "location": "Turkey, Remote", "url": "https://example.applytojob.com/apply/turkey"},
                {"title": "Creative Producer", "company": "Global demo", "location": "Worldwide", "url": "https://example.applytojob.com/apply/global"},
                {"title": "Video Editor", "company": "Ineligible demo", "location": "Remote", "description": "US only", "url": "https://example.applytojob.com/apply/us"},
                {"title": "Video Editor", "company": "Unverified demo", "location": "Remote EMEA", "url": "https://example.applytojob.com/apply/emea"},
                {"title": "Video Content Editor", "company": "Applied A", "location": "Turkey, Remote", "url": ASHBY + "/application"},
                {"title": "Video Editor", "company": "Applied B", "location": "Turkey, Remote", "url": WORKABLE + "apply"},
                {"title": "Brand Strategist", "company": "Wrong role demo", "location": "Worldwide", "url": "https://example.applytojob.com/apply/brand"},
                {"title": "Video Editor", "company": "Office demo", "location": "Dubai, Onsite", "url": "https://example.applytojob.com/apply/office"},
            ]
            feed = directory / "feed.json"
            feed.write_text(json.dumps({"new_jobs": rows}), encoding="utf-8")
            run = subprocess.run([sys.executable, "telegram_notify.py", "--dry-run", str(feed)],
                                 cwd=directory, capture_output=True, text=True, check=True,
                                 env={**os.environ, "JOBFINDER_APPLIED_JOBS": ""})
            counts = json.loads(run.stdout.split("Dry-run delivery summary: ", 1)[1])
            for key, value in (("would_deliver", 2), ("already_applied", 2), ("restricted", 1),
                               ("location_unverified", 1), ("off_mission_role", 1), ("remote", 1),
                               ("delivered", 0)):
                self.assertEqual(counts[key], value, run.stdout)
            self.assertFalse((directory / "output").exists())


if __name__ == "__main__":
    unittest.main()
