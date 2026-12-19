# Source health

Last audited: 2026-09-15 UTC

- LinkedIn: live on GitHub Actions; returns jobs, but guest-endpoint enrichment can make runs slow.
- Indeed: JobSpy is reachable, but the old `GB` country alias broke London queries. Remote-first config normalizes UK and should keep request volume bounded.
- Glassdoor: JobSpy calls from GitHub-hosted runners return HTTP 403 / location-not-parsed. Do not interpret a green workflow as a healthy source.
- Google Jobs: `SERPAPI_API_KEY` was added 2026-09-14 — **verified live and working**, 19 raw postings in one pull the same day. No longer bonus/passive.
- HiringCafe: removed from the active system because zero-result runs preserved stale, irrelevant cached jobs.
- Career-Ops ATS: zero-LLM direct ATS discovery lane for Greenhouse/Lever/Ashby/Workday. `careerops_portals.yml`'s title filter was out of sync with the 2026-09-14 eight-role mission (still allowed Marketing/Project/Account/Customer-Success/Implementation titles) — realigned same day. Scan width doubled 2026-09-14 (150→300 companies/ATS/run).
- **Remote OK / Remotive / WWR: NOT IP-blocked — false alarm, corrected 2026-09-15.** The weekly digest flagged these as "0 deliveries," and `remote_boards_bridge.py`'s own summary printed `remoteok_raw: 0` etc, which looked like the Glassdoor/Google-Jobs block pattern. It wasn't: those `_raw` fields were misnamed — they were actually the post-role/geo-filter *matched* count, not the true HTTP row count. Confirmed by adding real raw-row logging: the same runs that showed `remoteok_matched: 0` were fetching 100 RemoteOK rows, 15 Remotive rows, and 88 WWR rows just fine — normal traffic, no block. Zero matches across all three in the same run is just the narrow 8-role filter combined with these feeds' small size (~100-200 rows total, not a paginated search); it will vary run to run and isn't a fault. Renamed the summary fields to `*_matched` to stop this from being misread again.
- Remotive still has one real, independent issue from 2026-09-14: its `search`/`category` query params return a fixed ~15-job sample regardless of value (their free tier appears throttled — they advertise a paid API at $5k/mo). Low-value source until that changes, but not broken.

A source is healthy only when it returns raw rows, not merely when its workflow exits successfully. The weekly Telegram digest (`weekly_digest.py`) now flags any expected source with zero deliveries in the window — check it before assuming a quiet source is fine.

## 2026-09-17 update

- **Glassdoor watcher removed** (`glassdoor_watch.yml` deleted). Confirmed across 10+ runs: every request 403s from GitHub Actions' datacenter IPs — Glassdoor's own bot protection, not a config bug, not fixable without a paid residential-proxy service. `www.glassdoor.com` stays in the delivery allowlist below since Google Jobs can still surface a Glassdoor-hosted listing found through search.
- **Quality collapsed, root-caused and fixed**: widening the role list 9→15 terms (2026-09-16, for search speed) pulled in far more junk via Google Jobs, which is structurally an aggregator — it surfaces whatever site Google indexed the posting on, spam boards included (bebee, jobleads, learn4good, mediabistro, monster, tealhq, jobgether, hirelatam, upwork, and more all showed up in a real-pool audit). Blocklisting each junk domain one at a time (`domain_blocked`, `gig_marketplace_blocked`) doesn't scale — a new one always appears.
- **Delivery model flipped to an allowlist** (`telegram_notify.untrusted_source`, first gate in the chain): only LinkedIn, Indeed, Greenhouse, Lever, Ashby, Workday, RemoteOK, Remotive, WeWorkRemotely, ZipRecruiter, and Glassdoor pass; everything else is blocked by default instead of chased after the fact. Cut 168/598 (28%) of the real pool on first measurement. Checks the `url` field (discovery listing) not `direct_url` (often the employer's own off-site ATS apply link) — checking `direct_url` first wrongly blocked genuine Indeed listings.
- **New free sources evaluated and rejected**: Himalayas (unfiltered firehose, query params ignored), Working Nomads (0/53 role matches), Jobicy (~1 match/day best case from creative-relevant tags) — none clear a whole new pipeline's maintenance cost for this niche. Not adding.
- `gig_marketplace_blocked()` narrowed to company-name only (Jobgether/HireLATAM/"Jobs for X") — its old Upwork/Fiverr/Freelancer URL-domain check is now redundant with the allowlist above and was removed.

## 2026-12-19 update — pivot to video editor / creative producer / AI producer, Istanbul base

- **Indeed was broken for the whole remote lane — root-caused and fixed.** `config.json` used `{"location": "remote", "country": "worldwide"}`, but `worldwide` is not a valid JobSpy country, so every remote Indeed query raised (204 of 204 runs in the stored query metrics: `errors: 1, raw: 0`). The only Indeed rows ever returned came from the Dubai query, which is why Indeed looked like it yielded "1-2 jobs". Verified against `jobspy.model.Country`: `worldwide` invalid, `turkey`/`uk`/`usa` valid. Indeed now searches `remote`/USA, `remote`/UK and `Istanbul`/Turkey. A workflow that exits green is still not proof the source works: check `errors` vs `raw` in `output/query_metrics/`.
- **Google Jobs country code:** `_google_jobs_gl` derived the SerpAPI `gl` from `country[:2]`, which turned Turkey into `tu`. Added explicit `turkey -> tr`. (`united arab emirates -> un` was never valid either; Dubai is no longer searched.)
- **Himalayas** (already queried with `country=TR`, i.e. roles open to Turkey-based candidates) and **Jobicy** now use the new role terms/tags. Both are in the delivery allowlist.
- **Role gate flipped:** Video editing used to be penalized (`video editor` -20, and a hard `wrong_role` block). It is now a target; shooting-only roles (videographer, camera operator) are still down-ranked. Retired role families no longer clear the fit threshold (`Creative Director` scores 12, `Video Editor` scores 72+).
- **Country-locked "Remote - Türkiye" listings** used to be rejected as `country_restricted`; they now pass.

