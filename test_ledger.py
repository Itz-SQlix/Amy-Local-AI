#!/usr/bin/env python3
"""Test the agent execution ledger system."""

import json
import os
import time
from ledger import log_event, ledger_exists, ledger_size
from ledger_read import read_ledger, last_action, count_by_type, format_ledger_line

# Clean up any existing ledger
LEDGER_FILE = "ledger.jsonl"
if os.path.exists(LEDGER_FILE):
    os.remove(LEDGER_FILE)
    print("Cleaned up old ledger")

print("=" * 60)
print("Testing Agent Execution Ledger")
print("=" * 60)

# Test 1: Log events
print("\n1. Testing log_event() with various event types:")

log_event(
    event_type="memory_write",
    action="add_long_memory",
    payload={"memory": {"content": "likes football"}},
    approved=True,
    success=True,
)
print("  ✓ Logged memory_write")

log_event(
    event_type="task_add",
    action="add_task",
    payload={
        "task": "call mom",
        "recurrence": "weekly",
        "task_id": "1",
    },
    approved=True,
    success=True,
)
print("  ✓ Logged task_add")

log_event(
    event_type="task_done",
    action="mark_done",
    payload={"task_id": 1},
    approved=True,
    success=True,
)
print("  ✓ Logged task_done")

log_event(
    event_type="task_delete",
    action="delete_task",
    payload={"task_id": 2},
    approved=True,
    success=False,
    result="Task not found",
)
print("  ✓ Logged task_delete (failed)")

log_event(
    event_type="tool_call",
    action="get_os_info",
    payload={},
    approved=True,
    success=True,
    result="Host: archlinux...",
)
print("  ✓ Logged tool_call")

# Test 2: Check ledger exists
print("\n2. Testing ledger file creation:")
assert ledger_exists(), "Ledger file should exist"
print(f"  ✓ Ledger file exists: {LEDGER_FILE}")

size = ledger_size()
assert size == 5, f"Expected 5 entries, got {size}"
print(f"  ✓ Ledger size: {size} entries")

# Test 3: Read ledger
print("\n3. Testing read_ledger():")
entries = read_ledger(limit=10)
assert len(entries) == 5, f"Expected 5 entries, got {len(entries)}"
print(f"  ✓ Retrieved {len(entries)} entries")

for i, entry in enumerate(entries):
    assert "ts" in entry, "Entry missing timestamp"
    assert "type" in entry, "Entry missing type"
    assert "action" in entry, "Entry missing action"
    assert "success" in entry, "Entry missing success"
    print(f"    Entry {i+1}: {entry['type']} → {entry['action']}")

# Test 4: Last action
print("\n4. Testing last_action():")
last = last_action()
assert last is not None, "last_action() returned None"
assert last["type"] == "tool_call", "Last action should be tool_call"
print(f"  ✓ Last action: {last['type']} → {last['action']}")

# Test 5: Count by type
print("\n5. Testing count_by_type():")
type_counts = count_by_type(limit=10)
print(f"  ✓ Type distribution: {type_counts}")
assert type_counts.get("memory_write") == 1, "Should have 1 memory_write"
assert type_counts.get("task_add") == 1, "Should have 1 task_add"
assert type_counts.get("task_done") == 1, "Should have 1 task_done"
assert type_counts.get("task_delete") == 1, "Should have 1 task_delete"
assert type_counts.get("tool_call") == 1, "Should have 1 tool_call"

# Test 6: Format ledger line
print("\n6. Testing format_ledger_line():")
for i, entry in enumerate(entries[:3]):
    formatted = format_ledger_line(entry)
    print(f"  {formatted}")
    assert "→" in formatted, "Format should contain arrow"
    assert entry["type"] in formatted, "Format should contain type"

# Test 7: Recent actions summary
print("\n7. Testing format_recent_actions():")
from ledger_read import format_recent_actions
summary = format_recent_actions(limit=3)
lines = summary.split("\n")
print(f"  Summary ({len(lines)} lines):")
for line in lines[:3]:
    print(f"    {line}")

print("\n" + "=" * 60)
print("✓ All ledger tests passed!")
print("=" * 60)

# Show final ledger
print("\nFinal ledger contents:")
with open(LEDGER_FILE, "r") as f:
    for i, line in enumerate(f, 1):
        entry = json.loads(line)
        print(f"  {i}. {entry['type']} → {entry['action']} (success={entry['success']})")
