---
name: job-apply
description: Find remote jobs that publish an application e-mail or an open form, vet them, apply and follow up. Use when asked to find suitable jobs, apply on the candidate's behalf, or check on replies.
---

# Job apply

The repo is public. Never write the candidate's details, the companies applied to, or contact names into it, an Actions log, a commit or a PR. Keep the application log in the scratchpad.

## 1. Find
- `import hiring_posts as h; h.search_exa(query)` from the repo root: rows with `url` and `text`. Pause 2-3 s between calls. Look for e-mail addresses in the text.
- Vary role (AI video editor, creative producer, AI creative), employer type (app, game, e-commerce, agency) and month.
- Then `output/` from the watchers, company career pages, and Ashby/Greenhouse/Lever/Workable/Teamtailor/Recruitee boards.

## 2. Vet: read the whole ad on the employer's own page
Drop it unless all hold: full-time, remote, workable from the candidate's country, a real foreign employer, still open, no fee, no key skill or years the CV lacks, stated pay not under `notify.min_monthly_usd` in `config.json`.
An aggregator copy can be dead: open the original. A 404 means closed.

## 3. Apply
1. Search sent mail and receipts for the company first. One application per company.
2. Use only an address the employer published. If it bounces, look for another on their contact page; never guess one.
3. Write 120-180 words for this ad, using CV facts only. Label self-initiated work as such. Ask about location and pay when the ad is silent.
4. Forms: submit only when every required answer is known and there is no CAPTCHA. Count it as sent only after the confirmation screen.
5. After about a minute, search for `from:mailer-daemon newer_than:1d`.

Stop and hand over to the candidate when there is a CAPTCHA, a login or new account, a required fact that is unknown, a ban on AI-written answers, or a personal video. Do not automate LinkedIn or Indeed accounts.

## 4. Follow up
Read replies daily and report invitations at once. Never agree to pay, dates or contracts for the candidate. After five working days without an answer, send one short follow-up.

## 5. Report
At most four short lines: who was contacted, what came back, what is needed from the candidate.
