# Istanbul video mission

This profile is enabled by setting profile.mission to istanbul_video in
config.json. The existing profile remains the fallback when that setting is
absent. Discovery seeks Video Editor, Creative Producer, Video Producer,
motion and AI-video roles. Telegram requires sufficient remote and Turkey
eligibility evidence or clearly worldwide work; remote-only and regional
labels alone do not establish Turkey eligibility. No automatic application is
made.

## Private applied list

Use **Export Applied** in the triage dashboard. The export contains job URLs
only (including known direct duplicates); no browser notes are exported. For a
local run keep or merge the list as applied_jobs.local.json in the project root.
For GitHub Actions set the repository Actions **secret** JOBFINDER_APPLIED_JOBS
to the JSON export or a merged list of URLs. Never commit the applied list or
enter it as a public repository variable. The dashboard state remains local to
the browser until you export and update the secret. Changes to one list do not
overwrite the other; the notifier uses their union.

The format is an array of URLs or an object such as
{"urls":["https://example.org/jobs/123"]}. URL normalization covers common
Workable, Ashby, Lever and LinkedIn application variants. Different platforms
with no shared direct link may still require both URLs. Bad JSON stops the
notifier instead of accidentally re-sending applications.

## Review without Telegram

Run python -m unittest discover -s tests -p test_istanbul_video_mission.py
for the focused, offline tests, or
python telegram_notify.py --dry-run output/indeed_jobs.json to preview an
existing feed. Dry run skips network link checks, Telegram and the delivery
ledger; a positive preview does not certify that a posting is still live.
