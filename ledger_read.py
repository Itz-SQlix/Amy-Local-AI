# ledger_read.py
# Read-only utilities for querying the ledger

import json
import os
from typing import Any, Optional

LEDGER_FILE = "ledger.jsonl"


def read_ledger(limit: int = 20) -> list[dict[str, Any]]:
    """
    Read the last N entries from the ledger.

    Args:
        limit: Maximum number of entries to return (default 20)

    Returns:
        List of ledger entries, most recent last
    """
    if not os.path.exists(LEDGER_FILE):
        return []

    try:
        entries = []
        with open(LEDGER_FILE, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return entries[-limit:]
    except Exception:
        return []


def last_action() -> Optional[dict[str, Any]]:
    """
    Get the most recent action from the ledger.

    Returns:
        The last ledger entry, or None if ledger is empty
    """
    entries = read_ledger(limit=1)
    return entries[0] if entries else None


def count_by_type(limit: int = 100) -> dict[str, int]:
    """
    Count actions by event type.

    Args:
        limit: How many recent entries to scan

    Returns:
        Dict mapping event_type → count
    """
    entries = read_ledger(limit=limit)
    counts = {}
    for entry in entries:
        event_type = entry.get("type", "unknown")
        counts[event_type] = counts.get(event_type, 0) + 1
    return counts


def count_by_action(limit: int = 100) -> dict[str, int]:
    """
    Count actions by action name.

    Args:
        limit: How many recent entries to scan

    Returns:
        Dict mapping action → count
    """
    entries = read_ledger(limit=limit)
    counts = {}
    for entry in entries:
        action = entry.get("action", "unknown")
        counts[action] = counts.get(action, 0) + 1
    return counts


def filter_by_type(event_type: str, limit: int = 50) -> list[dict[str, Any]]:
    """
    Get all entries of a specific type.

    Args:
        event_type: Type to filter by (e.g., "memory_write", "task_add")
        limit: Maximum entries to return

    Returns:
        Filtered entries
    """
    entries = read_ledger(limit=limit * 2)  # Read more to ensure we get enough
    filtered = [e for e in entries if e.get("type") == event_type]
    return filtered[-limit:]


def format_ledger_line(entry: dict[str, Any]) -> str:
    """
    Format a single ledger entry for display.

    Example output:
    - memory_write → add_long_memory [2026-01-31 10:15]
    - task_add → add_task (weekly check) [2026-01-31 10:16]
    """
    ts = entry.get("ts", "?")
    if "T" in ts:
        # Extract time only
        time_part = ts.split("T")[1][:5]  # HH:MM
    else:
        time_part = "?"

    event_type = entry.get("type", "?")
    action = entry.get("action", "?")
    success = entry.get("success", True)
    
    status = "✓" if success else "✗"

    payload = entry.get("payload", {})
    context = ""
    if event_type == "memory_write" and "memory" in payload:
        mem = payload["memory"]
        if isinstance(mem, dict):
            content = mem.get("content", "")[:40]
        else:
            content = str(mem)[:40]
        context = f" ({content})"
    elif event_type == "task_add" and "task" in payload:
        task = payload["task"][:30]
        context = f" ({task})"
    elif event_type == "task_done" and "task_id" in payload:
        context = f" (task #{payload['task_id']})"
    elif event_type == "tool_call" and "action" not in entry:
        tool = action.replace("execute_", "")[:20]
        context = f" ({tool})"

    return f"{status} {event_type} → {action}{context} [{time_part}]"


def format_recent_actions(limit: int = 10) -> str:
    """
    Format recent actions as a human-readable summary.

    Returns:
        Multi-line string suitable for display
    """
    entries = read_ledger(limit=limit)
    if not entries:
        return "No actions recorded yet."

    lines = []
    for entry in entries:
        lines.append(format_ledger_line(entry))

    return "\n".join(lines)
