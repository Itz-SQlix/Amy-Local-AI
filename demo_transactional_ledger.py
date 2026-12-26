#!/usr/bin/env python3
"""
Demo: Transactional Ledger System
Shows action_id tracking through: intent → pending_action → approval → execution → ledger
"""

import json
import sys
sys.path.insert(0, '/home/srt/ollama-models')

from ledger import hash_state, log_event, get_ledger_entry, get_recent_entries
from chat import _next_action_id


def demo_action_lifecycle():
    """
    Demonstrate a complete action lifecycle with ledger tracking
    """
    print("=" * 70)
    print("DEMO: Transactional Action Lifecycle")
    print("=" * 70)
    
    # Step 1: User makes a request
    user_input = "remind me to call mom tomorrow morning"
    print(f"\n1. USER INPUT:\n   {user_input}")
    
    # Step 2: System generates action_id and pending_action
    action_id = _next_action_id()
    pre_state_hash = hash_state()
    
    pending_action = {
        "type": "task_add",
        "action_id": action_id,
        "intent": user_input,
        "payload": {
            "text": "call mom",
            "due_at": "tomorrow 09:00",
            "recurrence": None
        },
        "pre_state_hash": pre_state_hash,
    }
    
    print(f"\n2. PENDING ACTION CREATED:")
    print(f"   action_id:     {action_id}")
    print(f"   intent:        {pending_action['intent']}")
    print(f"   payload:       {json.dumps(pending_action['payload'], indent=2)}")
    print(f"   pre_state:     {pre_state_hash[:16]}...")
    
    # Step 3: User approves
    user_approved = True
    print(f"\n3. USER RESPONSE: {'YES' if user_approved else 'NO'}")
    
    # Step 4: System executes action and logs
    if user_approved:
        post_state_hash = hash_state()
        result = {
            "task_id": 42,
            "text": "call mom",
            "due_at": "2024-01-05T09:00:00Z"
        }
        success = True
        
        print(f"\n4. EXECUTION:")
        print(f"   post_state:    {post_state_hash[:16]}...")
        print(f"   result:        {json.dumps(result)}")
        print(f"   success:       {success}")
        
        # Log the transaction
        log_event(
            event_type="task_add",
            action_id=action_id,
            intent=user_input,
            action="add_task",
            payload=pending_action["payload"],
            result=result,
            approved=True,
            executed=True,
            success=True,
            pre_state_hash=pre_state_hash,
            post_state_hash=post_state_hash,
        )
        
        print(f"\n5. LEDGER ENTRY CREATED ✓")
    else:
        # Log rejection
        log_event(
            event_type="task_add",
            action_id=action_id,
            intent=user_input,
            action="rejected_by_user",
            payload=pending_action["payload"],
            result={"rejected": True},
            approved=False,
            executed=False,
            success=True,
            pre_state_hash=pre_state_hash,
            post_state_hash=pre_state_hash,  # No state change
        )
        
        print(f"\n5. LEDGER REJECTION LOGGED ✓")
    
    # Step 6: Verify in ledger
    entry = get_ledger_entry(action_id)
    
    print(f"\n6. LEDGER VERIFICATION:")
    print(f"   Type:          {entry['type']}")
    print(f"   Action:        {entry['action']}")
    print(f"   Approved:      {entry['approved']}")
    print(f"   Executed:      {entry['executed']}")
    print(f"   Success:       {entry['success']}")
    print(f"   State changed: {entry['pre_state_hash'] != entry['post_state_hash']}")
    
    # Step 7: Audit trail
    print(f"\n7. AUDIT TRAIL:")
    print(f"   Original input:  {entry['intent']}")
    print(f"   Approval chain:  User approved={entry['approved']}")
    print(f"   Execution:       Executed={entry['executed']}, Success={entry['success']}")
    print(f"   Result:          {json.dumps(entry['result'])}")
    
    print("\n" + "=" * 70)
    print("✅ ACTION LIFECYCLE COMPLETE - FULLY AUDITED")
    print("=" * 70)


def demo_rejection():
    """
    Demonstrate action rejection tracking
    """
    print("\n" + "=" * 70)
    print("DEMO: Action Rejection")
    print("=" * 70)
    
    # User input
    user_input = "add something uncertain to my memory"
    action_id = _next_action_id()
    pre_state = hash_state()
    
    print(f"\n1. PENDING ACTION: {user_input}")
    print(f"   action_id: {action_id}")
    
    # User rejects
    print(f"\n2. USER RESPONSE: NO")
    
    # Log rejection
    log_event(
        event_type="memory_write",
        action_id=action_id,
        intent=user_input,
        action="rejected_by_user",
        payload={"content": "uncertain memory"},
        result={"rejected": True},
        approved=False,
        executed=False,
        success=True,
        pre_state_hash=pre_state,
        post_state_hash=pre_state,  # No state change
    )
    
    print(f"\n3. REJECTION LOGGED")
    
    # Verify
    entry = get_ledger_entry(action_id)
    print(f"\n4. LEDGER ENTRY:")
    print(f"   Approved:      {entry['approved']} (user said no)")
    print(f"   Executed:      {entry['executed']} (never ran)")
    print(f"   State changed: {entry['pre_state_hash'] != entry['post_state_hash']} (no state change)")
    
    print("\n" + "=" * 70)


def demo_error_handling():
    """
    Demonstrate error logging
    """
    print("\n" + "=" * 70)
    print("DEMO: Error Handling")
    print("=" * 70)
    
    user_input = "add task with malformed data"
    action_id = _next_action_id()
    pre_state = hash_state()
    
    print(f"\n1. ATTEMPTING: {user_input}")
    print(f"   action_id: {action_id}")
    
    # Simulate execution error
    error_msg = "Invalid task format"
    post_state = hash_state()  # State unchanged on error
    
    # Log the failure
    log_event(
        event_type="task_add",
        action_id=action_id,
        intent=user_input,
        action="add_task",
        payload={"text": "malformed\x00data"},
        result={"error": error_msg},
        approved=True,      # User said yes
        executed=True,      # We tried
        success=False,      # But it failed
        pre_state_hash=pre_state,
        post_state_hash=post_state,  # No state change on failure
    )
    
    print(f"\n2. EXECUTION FAILED: {error_msg}")
    
    # Verify
    entry = get_ledger_entry(action_id)
    print(f"\n3. LEDGER ENTRY:")
    print(f"   Approved:      {entry['approved']} (user said yes)")
    print(f"   Executed:      {entry['executed']} (we tried)")
    print(f"   Success:       {entry['success']} (failed)")
    print(f"   Error:         {entry['result']['error']}")
    print(f"   State changed: {entry['pre_state_hash'] != entry['post_state_hash']} (no, error prevented it)")
    
    print("\n" + "=" * 70)


def demo_recent_entries():
    """
    Show querying recent entries
    """
    print("\n" + "=" * 70)
    print("DEMO: Recent Ledger Entries")
    print("=" * 70)
    
    recent = get_recent_entries(limit=5)
    
    print(f"\nMost recent {len(recent)} entries:")
    print(f"{'Action ID':<34} {'Type':<15} {'Approved':<10} {'Success':<10}")
    print("-" * 70)
    
    for entry in recent:
        action_id = (entry.get('id') or '')[:30] + "..."
        event_type = (entry.get('type') or '')[:14]
        approved = "✓" if entry.get('approved') else "✗"
        success = "✓" if entry.get('success') else "✗"
        print(f"{action_id:<34} {event_type:<15} {approved:<10} {success:<10}")
    
    print("\n" + "=" * 70)


if __name__ == "__main__":
    demo_action_lifecycle()
    demo_rejection()
    demo_error_handling()
    demo_recent_entries()
    
    print("\n✅ TRANSACTIONAL LEDGER SYSTEM DEMO COMPLETE")
