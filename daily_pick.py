"""Send the few best new jobs of the day.

The watchers queue every listing that passes the hard rules (telegram_notify.py). This run
adds the company-board roles from freehire, has the model judge each one against the
candidate, and sends at most `notify.daily_max` a day. No good job means no message.
"""
import html
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import application_note
import freehire_bridge
import job_judge
import outreach
import telegram_notify as tn

BUDGET_SECONDS = 35 * 60
QUEUE_DAYS = 10


def sent_today(records, now):
    day = (now + timedelta(hours=3)).date()  # Istanbul
    count = 0
    for record in records.values():
        if record.get("restored"):  # an old card whose record was rebuilt, not a new one
            continue
        try:
            count += (datetime.fromisoformat(record["last_sent"]) + timedelta(hours=3)).date() == day
        except (KeyError, TypeError, ValueError):
            continue
    return count


def quiet(now, event):
    """No cards at night in Istanbul, unless the run was started by hand."""
    return event in ("schedule", "workflow_run") and (now + timedelta(hours=3)).hour < 8


def fresh_queue(state, now):
    """Queued jobs still worth judging, newest first."""
    keep = {}
    for key, job in (state.get("queue") or {}).items():
        try:
            age = now - datetime.fromisoformat(job["queued_at"])
        except (KeyError, TypeError, ValueError):
            continue
        if key not in state.get("judged", {}) and age < timedelta(days=QUEUE_DAYS):
            keep[key] = job
    return dict(sorted(keep.items(), key=lambda kv: str(kv[1].get("date_posted") or ""), reverse=True))


def pick(jobs, profile, judge=job_judge.judge, clock=time.monotonic):
    """(suitable jobs best first, keys turned down, number judged)."""
    start, good, rejected, judged = clock(), [], [], 0
    for key, job in jobs.items():
        if clock() - start > BUDGET_SECONDS:
            print("  time budget used; the rest waits for the next run")
            break
        verdict = judge(job, profile)
        if verdict is None:
            continue  # stays queued
        judged += 1
        ok = job_judge.suits(verdict)
        # The log is public: numbers only, never the model's words about the candidate.
        print(f"  {'+' if ok else '-'} {job.get('title', '')[:50]} | {job.get('company', '')[:25]} | {verdict['employer']} "
              f"{verdict['can_work_from_turkey']} {verdict['full_time']} {verdict['role_match']}/{verdict['skill_match']}")
        if ok:
            good.append((job_judge.points(verdict), str(job.get("date_posted") or ""), key, {**job, "ai_reason": verdict["reason"], "ai_warning": job_judge.warning(verdict)}))
        else:
            rejected.append(key)
    good.sort(key=lambda row: row[:3], reverse=True)
    return good, rejected, judged


def again(names, profile, state):
    """Older cards the candidate still wants to answer: send the message and prepare the e-mails."""
    wanted = [n.strip().lower() for n in names.split(",") if n.strip()]
    for job in freehire_bridge.collect():
        if not any(str(job.get("company", "")).lower().startswith(n) for n in wanted) or tn.rejection(job):
            continue
        note = application_note.write(job, profile)
        esc = html.escape
        tn.send(f"✍️ <b>{esc(job['title'])}</b> — {esc(job['company'])}\n👉 <a href=\"{esc(job['url'])}\">İlanı aç</a>\n<pre>{esc(note)}</pre>", html=True)
        drafts = outreach.prepare(job, note, state)
        if drafts:
            tn.send(drafts, html=True)


def main():
    now = datetime.now(timezone.utc)
    if quiet(now, os.environ.get("GITHUB_EVENT_NAME", "")):
        print("Night in Istanbul: the queue waits for the next run")
        return 0
    state = tn.load_json(tn.STATE_PATH, {"ids": [], "records": {}})
    records = state.setdefault("records", {})
    judged = state.setdefault("judged", {})
    room = int(tn.config().get("daily_max", 5)) - sent_today(records, now)
    if room <= 0 and not os.environ.get("AGAIN", "").strip():
        print("Daily limit already reached")
        return 0
    profile = os.environ.get("CANDIDATE_PROFILE", "")
    if not profile.strip():
        print("::error::CANDIDATE_PROFILE is empty, so jobs cannot be judged")
        return 1

    if os.environ.get("AGAIN", "").strip():
        again(os.environ["AGAIN"], profile, state)
        with open(tn.STATE_PATH, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=2)
        return 0

    jobs = fresh_queue(state, now)
    for job in freehire_bridge.collect():
        key = tn.role_key(job)
        if key not in judged and tn.rejection(job) is None:
            jobs.setdefault(key, job)
    jobs = {key: job for key, job in jobs.items() if not tn.already_sent(job, state)}
    # Rules may have become stricter since a job was queued.
    stale = [key for key, job in jobs.items() if tn.precision_blocked(job) or tn.required_years_blocked(job) or tn.pay_too_low(job)]
    judged.update({key: now.isoformat() for key in stale})
    jobs = {key: job for key, job in jobs.items() if key not in stale}
    print(f"{len(jobs)} job(s) to judge, room for {room} today")

    best, rejected, count = pick(jobs, profile)
    if jobs and not count:
        print("::error::The model answered nothing")
        return 1
    done, companies, sent = list(rejected), set(), 0
    for score, _, key, job in best:
        if sent >= room:
            break
        company = str(job.get("company", "")).lower()
        if company in companies:  # one card per company a day; the other waits
            continue
        note = application_note.write(job, profile)
        if tn.deliver(score, job, state, write_note=lambda j, note=note: note):
            drafts = outreach.prepare(job, note, state)
            if drafts:
                tn.send(drafts, html=True)
            companies.add(company)
            done.append(key)
            sent += 1
    stamp = now.isoformat()
    judged.update({key: stamp for key in done})
    cutoff = (now - timedelta(days=60)).isoformat()
    state["judged"] = {key: when for key, when in judged.items() if when > cutoff}
    state["queue"] = {key: job for key, job in fresh_queue(state, now).items() if not tn.already_sent(job, state)}
    with open(tn.STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
    print(f"Daily pick: {count} judged, {len(rejected)} turned down, {sent} sent, {len(state['queue'])} left in queue")
    return 0


if __name__ == "__main__":
    sys.exit(main())
