# tasks.py
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TASKS_FILE = os.path.join(BASE_DIR, "tasks.json")


@dataclass
class Task:
    id: int
    text: str
    created_at: str
    due_at: str | None = None
    recurrence: str | None = None
    status: str = "open"  # open|done
    done_at: str | None = None


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_tasks() -> list[dict[str, Any]]:
    if not os.path.exists(TASKS_FILE):
        return []
    try:
        with open(TASKS_FILE, "r") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        return []
    except Exception:
        return []


def save_tasks(tasks: list[dict[str, Any]]) -> None:
    tmp = TASKS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(tasks, f, indent=2)
    os.replace(tmp, TASKS_FILE)


def _next_id(tasks: list[dict[str, Any]]) -> int:
    max_id = 0
    for t in tasks:
        try:
            max_id = max(max_id, int(t.get("id", 0)))
        except Exception:
            continue
    return max_id + 1


def add_task(text: str, due_at: datetime | None = None, recurrence: str | None = None) -> dict[str, Any]:
    tasks = load_tasks()
    task_id = _next_id(tasks)

    entry: dict[str, Any] = {
        "id": task_id,
        "text": (text or "").strip(),
        "created_at": _now_iso(),
        "status": "open",
        "due_at": due_at.astimezone().isoformat(timespec="seconds") if due_at else None,
        "recurrence": (recurrence or None),
        "done_at": None,
    }

    tasks.append(entry)
    save_tasks(tasks)
    return entry


def list_tasks(status: str | None = None) -> list[dict[str, Any]]:
    tasks = load_tasks()
    if status in {"open", "done"}:
        return [t for t in tasks if (t.get("status") == status)]
    return tasks


def mark_done(task_id: int) -> bool:
    tasks = load_tasks()
    changed = False
    for t in tasks:
        if int(t.get("id", -1)) == int(task_id):
            if t.get("status") != "done":
                t["status"] = "done"
                t["done_at"] = _now_iso()
                changed = True
            break
    if changed:
        save_tasks(tasks)
    return changed


def delete_task(task_id: int) -> bool:
    tasks = load_tasks()
    before = len(tasks)
    tasks = [t for t in tasks if int(t.get("id", -1)) != int(task_id)]
    if len(tasks) != before:
        save_tasks(tasks)
        return True
    return False


def _parse_hhmm_ampm(s: str) -> tuple[int, int] | None:
    s = (s or "").strip().lower()
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", s)
    if not m:
        return None
    hour = int(m.group(1))
    minute = int(m.group(2) or "0")
    ampm = m.group(3)

    if minute < 0 or minute > 59:
        return None

    if ampm:
        if hour < 1 or hour > 12:
            return None
        if ampm == "am":
            hour = 0 if hour == 12 else hour
        else:
            hour = 12 if hour == 12 else hour + 12
    else:
        if hour < 0 or hour > 23:
            return None

    return hour, minute


def parse_due_datetime(user_text: str, now: datetime | None = None) -> tuple[datetime | None, str]:
    """Parse very small, deterministic time phrases.

    Supported:
      - "in 10 minutes", "in 2 hours", "in 3 days"
      - "tomorrow" / "today"
      - "at 5pm" / "at 17:30"
      - "tomorrow at 5pm" / "today at 9"
      - "on 2026-02-01" (optionally "at 5pm")

    Returns: (due_at, remainder_text)
    """
    if now is None:
        now = datetime.now().astimezone()

    raw = (user_text or "").strip()
    t = raw.lower()

    # Relative: in N minutes/hours/days
    m = re.search(r"\bin\s+(\d{1,3})\s*(minute|minutes|min|mins|hour|hours|hr|hrs|day|days)\b", t)
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        if unit.startswith("min"):
            due = now + timedelta(minutes=n)
        elif unit.startswith("h"):
            due = now + timedelta(hours=n)
        else:
            due = now + timedelta(days=n)
        remainder = (raw[: m.start()] + raw[m.end() :]).strip()
        remainder = re.sub(r"\s+", " ", remainder)
        return due, remainder

    # Absolute date: on YYYY-MM-DD
    date_due: datetime | None = None
    date_m = re.search(r"\bon\s+(\d{4})-(\d{2})-(\d{2})\b", t)
    if date_m:
        y, mo, d = int(date_m.group(1)), int(date_m.group(2)), int(date_m.group(3))
        # Default time 09:00 local if only date
        date_due = now.replace(year=y, month=mo, day=d, hour=9, minute=0, second=0, microsecond=0)
        raw = (raw[: date_m.start()] + raw[date_m.end() :]).strip()
        t = raw.lower()

    # Day keywords
    if date_due is None:
        if "tomorrow" in t:
            date_due = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
            raw = re.sub(r"\btomorrow\b", " ", raw, flags=re.IGNORECASE).strip()
            t = raw.lower()
        elif "today" in t:
            date_due = now.replace(hour=9, minute=0, second=0, microsecond=0)
            raw = re.sub(r"\btoday\b", " ", raw, flags=re.IGNORECASE).strip()
            t = raw.lower()

    # Time: at HH[:MM][am|pm]
    time_m = re.search(r"\bat\s+([0-9]{1,2}(?::[0-9]{2})?\s*(?:am|pm)?)\b", t)
    if time_m:
        parsed = _parse_hhmm_ampm(time_m.group(1))
        if parsed:
            hh, mm = parsed
            base = date_due or now
            due = base.replace(hour=hh, minute=mm, second=0, microsecond=0)

            # If no explicit date/day and time already passed today, assume tomorrow.
            if date_due is None and due <= now:
                due = due + timedelta(days=1)

            remainder = (raw[: time_m.start()] + raw[time_m.end() :]).strip()
            remainder = re.sub(r"\s+", " ", remainder)
            return due, remainder

    # If we got an explicit date/day without a specific time, keep it.
    if date_due is not None:
        remainder = re.sub(r"\s+", " ", raw).strip()
        return date_due, remainder

    return None, raw


def format_task_line(t: dict[str, Any]) -> str:
    tid = t.get("id")
    text = (t.get("text") or "").strip()
    due_at = t.get("due_at")
    recurrence = t.get("recurrence")
    status = t.get("status") or "open"

    due = ""
    if due_at:
        try:
            dt = datetime.fromisoformat(due_at)
            due = dt.strftime("%Y-%m-%d %H:%M")
        except Exception:
            due = str(due_at)

    rec = ""
    if recurrence:
        rec = f" ({recurrence})"

    if due:
        return f"{tid}. [{status}] {text}{rec} (due {due})"
    return f"{tid}. [{status}] {text}{rec}"
