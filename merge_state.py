"""Git merge driver for output/telegram_notified.json.

Two watchers can finish together; a text merge then drops one side's records.
This keeps every record from both. Used as: merge_state.py %O %A %B (result in %A).
"""
import json
import sys


def merge(a, b):
    newer, older = (a, b) if str(a.get("date", "")) >= str(b.get("date", "")) else (b, a)
    records = dict(older.get("records", {}))
    for key, record in newer.get("records", {}).items():
        if str(record.get("last_sent", "")) >= str(records.get(key, {}).get("last_sent", "")):
            records[key] = record
    judged = {**a.get("judged", {}), **b.get("judged", {})}
    queue = {key: job for key, job in {**older.get("queue", {}), **newer.get("queue", {})}.items()
             if key not in judged and key not in records}
    contacted = {**a.get("contacted", {}), **b.get("contacted", {})}
    extra = {name: value for name, value in (("judged", judged), ("queue", queue), ("contacted", contacted)) if name in a or name in b}
    return {**older, **newer, **extra, "ids": sorted(set(a.get("ids", [])) | set(b.get("ids", []))), "records": records}


if __name__ == "__main__":
    sides = []
    for path in sys.argv[2:4]:
        with open(path, encoding="utf-8") as handle:
            sides.append(json.load(handle))
    with open(sys.argv[2], "w", encoding="utf-8") as handle:
        json.dump(merge(*sides), handle, ensure_ascii=False, indent=2)
