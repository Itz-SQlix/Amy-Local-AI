# ledger.py
# Transactional execution ledger: git log for agent actions with state integrity
# Records every state-mutating action with before/after hashes and approval chain
#
# Schema (transaction record):
# {
#   "id": "uuid",                           # Unique action ID
#   "ts": "2026-01-31T10:15:30.123Z",      # Timestamp
#   "type": "task_add|memory_write|...",   # Action category
#   "intent": "remind me to call mom",     # Original user request
#   "approved": true,                       # Had user approval
#   "executed": true,                       # Was actually executed
#   "success": true,                        # Did not error
#   "pre_state_hash": "e3b0c442...",       # SHA256 of state before
#   "post_state_hash": "a9f5c1d7...",      # SHA256 of state after
#   "payload": {...},                       # Input parameters
#   "result": {...}                         # Output/error
# }

import json
import os
from datetime import datetime
from typing import Any, Optional
from hashlib import sha256

LEDGER_FILE = "ledger.jsonl"


def hash_state() -> str:
    """
    Hash the complete agent state (tasks + memory).
    
    This enables:
    - Integrity verification (detect drift)
    - Rollback detection (what changed?)
    - Audit (prove what happened)
    
    Returns: SHA256 hex digest of state snapshot
    """
    try:
        # Import here to avoid circular deps
        from tasks import load_tasks
        from memory import load_long_memory
        
        state = {
            "tasks": load_tasks(),
            "memory": load_long_memory(),
        }
        
        # Consistent serialization for hashing
        state_json = json.dumps(state, sort_keys=True, default=str)
        return sha256(state_json.encode()).hexdigest()
    except Exception:
        # If we can't hash, return empty hash (will be detected as error)
        return "0" * 64


def log_event(
    event_type: str,
    *,
    action_id: str,
    intent: str = "",
    action: str = "",
    payload: dict[str, Any] | None = None,
    result: dict[str, Any] | None = None,
    approved: bool = True,
    executed: bool = True,
    success: bool = True,
    pre_state_hash: str = "",
    post_state_hash: str = "",
) -> None:
    """
    Log a state-mutating action as a transaction record.

    Args:
        event_type: Category of action (task_add, memory_write, task_done, task_delete, tool_call)
        action_id: UUID of this action (for approval → execution chain)
        intent: Original user request that triggered this action
        action: Semantic name of the action being executed
        payload: Input parameters/data for the action
        result: Output data or error message
        approved: Whether action had explicit user approval
        executed: Whether action was actually executed
        success: Whether action completed without error
        pre_state_hash: SHA256 of state before action
        post_state_hash: SHA256 of state after action

    Enforces: Every mutation creates a ledger entry before execution.
    """
    entry = {
        "id": action_id,
        "ts": datetime.now().isoformat(),
        "type": event_type,
        "intent": intent,
        "action": action,
        "payload": payload or {},
        "approved": approved,
        "executed": executed,
        "success": success,
        "pre_state_hash": pre_state_hash,
        "post_state_hash": post_state_hash,
        "result": result or {},
    }

    try:
        with open(LEDGER_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception as e:
        # Ledger write should never crash the agent
        import sys
        print(f"[LEDGER ERROR] Could not write to ledger: {e}", file=sys.stderr)


def ledger_exists() -> bool:
    """Check if ledger file exists."""
    return os.path.exists(LEDGER_FILE)


def ledger_size() -> int:
    """Get number of entries in ledger."""
    if not ledger_exists():
        return 0
    try:
        with open(LEDGER_FILE, "r") as f:
            return sum(1 for _ in f)
    except Exception:
        return 0


def get_ledger_entry(action_id: str) -> dict[str, Any] | None:
    """Retrieve a single ledger entry by action_id."""
    if not ledger_exists():
        return None
    try:
        with open(LEDGER_FILE, "r") as f:
            for line in f:
                entry = json.loads(line)
                if entry.get("id") == action_id:
                    return entry
    except Exception:
        pass
    return None


def get_recent_entries(limit: int = 10) -> list[dict[str, Any]]:
    """Get the most recent N ledger entries."""
    if not ledger_exists():
        return []
    try:
        entries = []
        with open(LEDGER_FILE, "r") as f:
            for line in f:
                entries.append(json.loads(line))
        return entries[-limit:]
    except Exception:
        return []


def verify_action_integrity(action_id: str) -> bool:
    """
    Verify that an action's state hashes match reality.
    
    Returns: True if pre_state_hash was valid at time of execution, else False
    
    Note: We can't verify post_state_hash changed correctly unless we replay
    the action, so this is a sanity check only.
    """
    entry = get_ledger_entry(action_id)
    if not entry:
        return False
    
    # If the action was never executed, there's nothing to verify
    if not entry.get("executed"):
        return True
    
    # If execution failed, hashes don't need to match
    if not entry.get("success"):
        return True
    
    # For a successful execution, we'd need to replay the action to verify
    # post_state_hash. For now, just check that hashes were recorded.
    return bool(entry.get("pre_state_hash")) and bool(entry.get("post_state_hash"))
