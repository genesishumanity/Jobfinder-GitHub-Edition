"""Application tracker state + Telegram inline keyboards.

Privacy: the repo is public, so ``output/apply_state.json`` stores only an opaque
10-char hash per job (sha1 of the delivery key), a status and timestamps. Company
and title are never written here; the human-readable list is rebuilt at read time
from ``output/telegram_notified.json`` (already public listing data).
"""
import hashlib
import json
import os
from datetime import datetime, timezone

STATE_PATH = os.path.join("output", "apply_state.json")

# status -> (label, buttons[(text, action)])
STATUS_LABEL = {
    "new": "🆕 Yeni",
    "applied": "✅ Başvuruldu",
    "replied": "📩 Cevap geldi",
    "interview": "🎤 Mülakat",
    "offer": "🎉 Teklif",
    "rejected": "❌ Ret",
    "skipped": "⏭ Atlandı",
}
ACTION_TO_STATUS = {
    "d": "applied", "s": "skipped", "r": "replied",
    "i": "interview", "o": "offer", "x": "rejected",
}
BUTTONS = {
    "new": [("✅ Başvurdum", "d"), ("⏭ Atla", "s")],
    "applied": [("📩 Cevap geldi", "r"), ("❌ Ret", "x")],
    "replied": [("🎤 Mülakat", "i"), ("❌ Ret", "x")],
    "interview": [("🎉 Teklif", "o"), ("❌ Ret", "x")],
}
ACTIVE = ("applied", "replied", "interview")
STALE_DAYS = 7


def job_id(key):
    return hashlib.sha1(str(key).encode("utf-8")).hexdigest()[:10]


def _now():
    return datetime.now(timezone.utc).isoformat()


def load_state(path=STATE_PATH):
    try:
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        state = {}
    state.setdefault("offset", 0)
    state.setdefault("last_reminder", "")
    state.setdefault("apps", {})
    return state


def save_state(state, path=STATE_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, sort_keys=True)


def keyboard(jid, status="new"):
    """Telegram inline keyboard for a job in the given status."""
    buttons = BUTTONS.get(status)
    if not buttons:
        return {"inline_keyboard": [[{"text": STATUS_LABEL.get(status, status), "callback_data": f"ap:{jid}:n"}]]}
    return {"inline_keyboard": [[{"text": text, "callback_data": f"ap:{jid}:{action}"} for text, action in buttons]]}


def apply_action(state, jid, action, now=None):
    """Apply a button tap. Returns the new status, or None for unknown/no-op taps."""
    status = ACTION_TO_STATUS.get(action)
    if not status:
        return None
    now = now or _now()
    entry = state["apps"].setdefault(jid, {"s": "new", "t": now})
    entry["s"] = status
    entry["t"] = now
    if status == "applied":
        entry["a"] = now
    return status


def parse_callback(data):
    parts = str(data or "").split(":")
    if len(parts) == 3 and parts[0] == "ap" and parts[1] and parts[2]:
        return parts[1], parts[2]
    return None


def split_key(key):
    """delivery key 'company|title|location' -> (company, title); titles may contain '|'."""
    head, _, _location = str(key).rpartition("|")
    company, _, title = head.partition("|")
    return company.strip().title(), title.strip().title()


def _days_since(iso, now):
    try:
        then = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return 0
    return max(0, (now - then).days)


def summary_text(state, records, now=None):
    """Short Turkish summary for /takip."""
    now = now or datetime.now(timezone.utc)
    by_id = {job_id(k): k for k in records}
    counts = {}
    for entry in state["apps"].values():
        counts[entry["s"]] = counts.get(entry["s"], 0) + 1
    if not counts:
        return "📋 Takip: henüz işaretlenmiş başvuru yok. Kartlardaki ✅ Başvurdum tuşuna bas."
    head = " · ".join(f"{STATUS_LABEL[s]} {counts[s]}" for s in STATUS_LABEL if counts.get(s))
    lines = ["📋 Takip", head, ""]
    active = [(jid, e) for jid, e in state["apps"].items() if e["s"] in ACTIVE]
    active.sort(key=lambda item: item[1].get("a", item[1]["t"]))
    for jid, entry in active[:15]:
        company, title = split_key(by_id.get(jid, "?|bilinmeyen ilan|"))
        age = _days_since(entry.get("t"), now)
        flag = " ⏰" if entry["s"] == "applied" and age >= STALE_DAYS else ""
        lines.append(f"{STATUS_LABEL[entry['s']]} {title} — {company} · {age} gün{flag}")
    if not active:
        lines.append("Aktif başvuru yok.")
    return "\n".join(lines)


def stale_reminder(state, records, now=None):
    """Text listing applications with no update for STALE_DAYS+, or None."""
    now = now or datetime.now(timezone.utc)
    by_id = {job_id(k): k for k in records}
    stale = [
        (jid, e) for jid, e in state["apps"].items()
        if e["s"] == "applied" and _days_since(e.get("t"), now) >= STALE_DAYS
    ]
    if not stale:
        return None
    lines = [f"⏰ {STALE_DAYS}+ gündür cevap yok. Takip e-postası yazma zamanı:"]
    for jid, entry in stale[:10]:
        company, title = split_key(by_id.get(jid, "?|bilinmeyen ilan|"))
        lines.append(f"• {title} — {company} · {_days_since(entry.get('t'), now)} gün")
    return "\n".join(lines)
