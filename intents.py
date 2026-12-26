# intents.py
# Priority-based intent classification system (replaces brittle if-chains)

from dataclasses import dataclass
from typing import Any, Callable
from memory import is_important_memory
from tasks import parse_due_datetime
import re


@dataclass(frozen=True)
class Intent:
    name: str
    priority: int  # Higher = checked first
    match: Callable[[str], bool]
    payload: Callable[[str], dict[str, Any]]


# Matcher functions
def _is_exit(t: str) -> bool:
    return t in {"exit", "quit"}


def _is_time_date(t: str) -> bool:
    triggers = [
        "whats the time",
        "what's the time",
        "what time is it",
        "what time is it now",
        "what is the time now",
        "what is the time",
        "current time",
        "time now",
        "whats the date",
        "what's the date",
        "what date is it",
        "what date is it today",
        "what is the date today",
        "what is the date",
        "today's date",
        "todays date",
        "time and date",
        "date and time",
        "date today",
        "what is the time and date today",
    ]
    return any(p in t for p in triggers)


def _is_greeting(t: str) -> bool:
    return t in {"hi", "hello", "hey"}


def _is_identity(t: str) -> bool:
    return t in {"what's your name", "what is your name", "who are you"}


def _is_creator(t: str) -> bool:
    return t in {
        "who created you",
        "who made you",
        "who built you",
        "who is your creator",
        "who is ur creator",
        "who created you?",
        "who made you?",
        "who built you?",
    }


def _is_memory_profile_request(t: str) -> bool:
    triggers = [
        "what do you know about me",
        "tell me about me",
        "what do u know about me",
        "my info",
        "my information",
    ]
    return any(x in t for x in triggers)


def _is_personal_memory_question(t: str) -> bool:
    starts = (
        "what do you know about ",
        "what do u know about ",
        "tell me about ",
        "what do you remember about ",
        "what do u remember about ",
    )
    if t.startswith(starts) and "my " in t:
        return True

    family_markers = [
        "my mom",
        "my mother",
        "my dad",
        "my father",
        "my brother",
        "my lil brother",
        "my little brother",
        "my sister",
    ]
    return any(m in t for m in family_markers) and ("what" in t or "tell" in t or "know" in t or "remember" in t)


def _is_task_add(t: str) -> bool:
    return t.startswith("remind me") or t.startswith("do this later") or t.startswith("track ")


def _is_task_list(t: str) -> bool:
    return t in {
        "tasks",
        "list tasks",
        "list task",
        "reminders",
        "list reminders",
        "list reminder",
        "list open tasks",
        "open tasks",
        "open reminders",
        "list open reminders",
        "list done tasks",
        "done tasks",
        "list done reminders",
        "done reminders",
    }


def _is_task_done(t: str) -> bool:
    return bool(re.match(r"^(?:done|complete|finished)\s+(\d+)\s*$", t))


def _is_task_delete(t: str) -> bool:
    return bool(re.match(r"^(?:delete|remove)\s+(\d+)\s*$", t))


def _is_tool_list(t: str) -> bool:
    return t in {"tools", "list tools"}


def _is_tool_propose(t: str) -> bool:
    return (
        t in {"os info", "system info", "computer info", "about this system"}
        or "what os" in t
        or "disk usage" in t
        or "disk space" in t
        or "storage" in t
        or "free space" in t
        or "cpu usage" in t
        or "memory usage" in t
        or "cpu" in t and "usage" in t
        or "ram" in t and "usage" in t
        or "processes" in t
        or "top processes" in t
        or "running processes" in t
    )


def _is_memory_write(t: str) -> bool:
    return bool(is_important_memory(t))


def _is_web_needed(t: str) -> bool:
    kws = [
        "latest",
        "current",
        "price",
        "update",
        "news",
        "headline",
        "today",
        "now",
        "released",
        "release date",
        "version",
        "score",
        "result",
        "last match",
        "last game",
        "match",
        "game",
        "fixture",
        "injury",
        "transfer",
        "rumour",
        "rumor",
    ]
    tokens = set(re.findall(r"[a-z0-9']+", t))
    for k in kws:
        k_lower = (k or "").strip().lower()
        if not k_lower:
            continue
        if " " in k_lower:
            if k_lower in t:
                return True
        else:
            if k_lower in tokens:
                return True
    return False


# Payload extractors
def _extract_task_list_status(raw: str) -> dict[str, Any]:
    t = raw.lower()
    if t in {"list open tasks", "open tasks", "open reminders", "list open reminders"}:
        return {"status": "open"}
    if t in {"list done tasks", "done tasks", "list done reminders", "done reminders"}:
        return {"status": "done"}
    return {"status": None}


def _extract_task_done_id(raw: str) -> dict[str, Any]:
    m = re.match(r"^(?:done|complete|finished)\s+(\d+)\s*$", raw.lower())
    return {"id": int(m.group(1))} if m else {}


def _extract_task_delete_id(raw: str) -> dict[str, Any]:
    m = re.match(r"^(?:delete|remove)\s+(\d+)\s*$", raw.lower())
    return {"id": int(m.group(1))} if m else {}


def _extract_tool_proposal(raw: str) -> dict[str, Any]:
    t = raw.lower()
    if t in {"os info", "system info", "computer info", "about this system"} or "what os" in t:
        return {"tool": "get_os_info", "params": {}}
    if "disk usage" in t or "disk space" in t or "storage" in t or "free space" in t:
        return {"tool": "get_disk_usage", "params": {}}
    if "cpu usage" in t or ("cpu" in t and "usage" in t) or ("ram" in t and "usage" in t) or "memory usage" in t:
        return {"tool": "cpu_mem_usage", "params": {}}
    if "processes" in t or "top processes" in t or "running processes" in t:
        return {"tool": "list_processes", "params": {}}
    return {}


def _extract_memory_write(raw: str) -> dict[str, Any]:
    mem_obj = is_important_memory(raw)
    return {"mem_obj": mem_obj} if mem_obj else {}


def _is_ledger_read(t: str) -> bool:
    """Check if user wants to see the ledger/activity log."""
    triggers = [
        "what did you do",
        "recent actions",
        "activity log",
        "show actions",
        "list actions",
        "what happened",
        "your activity",
        "action log",
    ]
    return any(trigger in t for trigger in triggers)


def _extract_ledger_read(raw: str) -> dict[str, Any]:
    """Extract optional limit from ledger read request."""
    import re
    # Try to extract number like "last 10 actions"
    match = re.search(r"(\d+)", raw)
    limit = int(match.group(1)) if match else 10
    return {"limit": min(limit, 50)}  # Cap at 50 for safety


# Intent table (sorted by priority)
INTENTS = [
    Intent("exit", 100, _is_exit, lambda t: {}),
    Intent("time_date", 95, _is_time_date, lambda t: {}),
    Intent("tool_list", 92, _is_tool_list, lambda t: {}),
    Intent("tool_propose", 91, _is_tool_propose, _extract_tool_proposal),
    Intent("greeting", 90, _is_greeting, lambda t: {}),
    Intent("identity", 89, _is_identity, lambda t: {}),
    Intent("creator", 88, _is_creator, lambda t: {}),
    Intent("ledger_read", 87, _is_ledger_read, _extract_ledger_read),
    Intent("memory_read_profile", 86, _is_memory_profile_request, lambda t: {}),
    Intent("memory_read_personal", 85, _is_personal_memory_question, lambda t: {}),
    Intent("task_delete", 84, _is_task_delete, _extract_task_delete_id),
    Intent("task_done", 83, _is_task_done, _extract_task_done_id),
    Intent("task_list", 82, _is_task_list, _extract_task_list_status),
    Intent("task_add", 81, _is_task_add, lambda t: {}),
    Intent("memory_write", 80, _is_memory_write, _extract_memory_write),
    Intent("needs_web", 50, _is_web_needed, lambda t: {}),
    Intent("normal_chat", 0, lambda t: True, lambda t: {}),
]


def classify_input(user_text: str) -> tuple[str, dict[str, Any]]:
    """Route to intent based on priority order."""
    raw = (user_text or "").strip()
    t = raw.lower()

    if not raw:
        return "empty", {}

    for intent in sorted(INTENTS, key=lambda i: i.priority, reverse=True):
        if intent.match(t):
            try:
                payload = intent.payload(raw)
            except Exception:
                payload = {}
            return intent.name, payload

    return "normal_chat", {}
