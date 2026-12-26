# Amy Architecture with Capability Boundary Layer

## System Overview

Amy is now a **bounded agent** with intent-level containment before RAG or autonomy.

```
┌─────────────────────────────────────────────────────────────────┐
│                        USER INPUT                               │
└────────────────────────────┬────────────────────────────────────┘
                             │
                             ▼
┌─────────────────────────────────────────────────────────────────┐
│  CAPABILITY BOUNDARY LAYER (CBL)                                │
│  ─────────────────────────────────────────────────────          │
│  Is this action TYPE allowed in AGENT_MODE?                     │
│                                                                 │
│  • AGENT_MODE ∈ {assistant, planner, autonomous}               │
│  • CAPABILITIES[mode] defines allowed action types              │
│  • Checked BEFORE classification/confidence/approval            │
│                                                                 │
│  Denied ────────────────────────────> Continue to LLM           │
│  Allowed ────┐                                                  │
└─────────────┼──────────────────────────────────────────────────┘
              │
              ▼
┌─────────────────────────────────────────────────────────────────┐
│  RULE ENGINE (Brain) — classify_input()                         │
│  ─────────────────────────────────────────────────────          │
│  What type of action is user asking for?                        │
│                                                                 │
│  • Time/date questions → deterministic answer                  │
│  • Task operations → task engine                               │
│  • Memory questions → retrieve from memory                     │
│  • Tool proposals → ask permission                             │
│  • Plain chat → send to LLM                                    │
│  • Planning queries → non-mutating reasoning                   │
│                                                                 │
│  Output: (intent_type, data)                                   │
└────────┬──────────────────────────────────────────────────────┘
         │
    ┌────┴─────────────────────────────────────────┐
    │ Route to appropriate handler                 │
    └────────────────────────────────────────────┬─┘
         │
    ┌────┴──────────────────────────────────────────────────────┐
    │  HANDLER ROUTES (each with confidence scoring)            │
    ├──────────────────────────────────────────────────────────┤
    │                                                           │
    │  task_add                                                │
    │  ├─ Confidence: low/medium/high                          │
    │  ├─ Low → Ask to clarify                                │
    │  ├─ Medium → Ask permission                             │
    │  └─ High → Execute immediately (with logging)           │
    │                                                           │
    │  memory_write                                            │
    │  ├─ Confidence: medium/high                             │
    │  ├─ Medium → Ask permission                             │
    │  └─ High → Execute immediately (with logging)           │
    │                                                           │
    │  tool_call                                               │
    │  ├─ Always ask permission (security)                    │
    │  └─ On approval → execute with ledger                   │
    │                                                           │
    │  plan                                                    │
    │  ├─ Non-mutating reasoning mode                         │
    │  ├─ Log to ledger (pre_hash = post_hash)                │
    │  ├─ Ask LLM for hypothetical reasoning                  │
    │  └─ Output cannot create actions                        │
    │                                                           │
    │  normal_chat                                             │
    │  ├─ Inject relevant memories (via retrieval router)     │
    │  ├─ Inject web snippets (if needed)                     │
    │  ├─ Send to LLM for reasoning                           │
    │  └─ Return response to user                             │
    │                                                           │
    └──────────┬──────────────────────────────────────────────┘
               │
        ┌──────┴──────────────────────────────┐
        │ Approval Layer (if needed)          │
        │ User says: yes|no|cancel            │
        └────────────┬─────────────────────┬──┘
                     │                     │
              (Approved)            (Rejected)
                     │                     │
                     ▼                     ▼
        ┌────────────────────┐  ┌──────────────────┐
        │ Pre-Execution Hash │  │ Log Rejection    │
        │ hash_state()       │  │ (no state change)│
        └──────────┬─────────┘  └──────────────────┘
                   │
                   ▼
        ┌──────────────────────────┐
        │ EXECUTE ACTION           │
        │ • task_add()             │
        │ • add_long_memory()      │
        │ • execute_tool()         │
        │ • etc.                   │
        └──────────┬───────────────┘
                   │
                   ▼
        ┌────────────────────────────┐
        │ Post-Execution Hash        │
        │ hash_state()               │
        └──────────┬─────────────────┘
                   │
                   ▼
        ┌────────────────────────────────────────┐
        │ TRANSACTIONAL LEDGER                   │
        │ ──────────────────────────────────────┤
        │ log_event(                             │
        │   action_id,                           │
        │   action_type,                         │
        │   intent,                              │
        │   payload,                             │
        │   result,                              │
        │   approved,                            │
        │   executed,                            │
        │   success,                             │
        │   pre_state_hash,                      │
        │   post_state_hash,                     │
        │ )                                      │
        │                                        │
        │ ✅ Append-only                        │
        │ ✅ Immutable                          │
        │ ✅ Full audit trail                   │
        └────────────┬─────────────────────────┘
                     │
                     ▼
            ┌────────────────┐
            │ SYSTEM STATE   │
            ├────────────────┤
            │ • tasks.json   │
            │ • long_mem.json│
            │ • ledger.jsonl │
            └────────────────┘
```

---

## Capability Boundary Layer Details

### Three Layers of Control

```
┌─────────────────────────────────────────────┐
│  INTENT LAYER (CBL)                        │
│  "Can this agent even CONSIDER this type?" │
│  ✅ task_add                               │
│  ✅ memory_write                           │
│  ❌ filesystem_write (always)              │
└─────────────────────────────────────────────┘
              ▼
┌─────────────────────────────────────────────┐
│  PERMISSION LAYER                          │
│  "Should we ask approval?"                 │
│  Based on confidence scoring               │
│  (task_add high → auto)                    │
│  (tool_call → always ask)                  │
└─────────────────────────────────────────────┘
              ▼
┌─────────────────────────────────────────────┐
│  AUDIT LAYER (Ledger)                      │
│  "What actually happened?"                 │
│  Every action logged with state hash       │
│  (approved, executed, result)              │
└─────────────────────────────────────────────┘
```

### CAPABILITIES Policy Map

```python
CAPABILITIES = {
    "assistant": {
        "tool_call": True,          # Read tools OK
        "task_add": True,           # Add tasks OK
        "memory_write": True,       # Save facts OK
        "plan": True,               # Hypothetical reasoning OK
        "filesystem_write": False,  # PROTECTED
        "command_exec": False,      # PROTECTED
    },
    "planner": {
        # Same as assistant
        # Optimized for "what if" reasoning
    },
    "autonomous": {
        # Same as assistant
        # Future: execute without approval (still bounded)
    },
}
```

---

## Retrieval Router (Safe RAG Foundation)

When user asks something, determine source:

```
User Query
    │
    ├─ "What do you know about me?"
    │  └─→ retrieval_router() → "memory"
    │      └─→ get_relevant_memories()
    │          └─→ Inject into LLM context (read-only)
    │
    ├─ "What have you done?"
    │  └─→ retrieval_router() → "ledger"
    │      └─→ get_recent_actions()
    │          └─→ Inject action summary (audit-only)
    │
    ├─ "How do you work?"
    │  └─→ retrieval_router() → "project_docs"
    │      └─→ retrieve_docs()
    │          └─→ Inject documentation (reference, can be incomplete)
    │
    └─ "What's 2+2?"
       └─→ retrieval_router() → None
           └─→ LLM reasoning (knowledge-based)
```

**Key invariant**: RAG output is read-only. Cannot create actions directly.

---

## Plan Action Type (Non-Mutating)

```
User: "What if I scheduled a recurring task?"
    │
    ▼
[CBL] plan allowed? → YES
    │
    ▼
[Log Plan to Ledger]
  • action_id: abc123def456
  • event_type: "plan"
  • intent: "What if I scheduled..."
  • executed: False
  • pre_hash: xyz789
  • post_hash: xyz789  ← No change!
    │
    ▼
[Ask LLM in Planning Mode]
  System prompt: "PLANNING MODE: Explain what you would do..."
  "I would create a task with recurrence=weekly and..."
    │
    ▼
[Response to User]
  Hypothetical reasoning, not executed
```

**Key difference**: Plans are logged (audit) but never mutate state.

---

## Data Flow: Memory Write

```
User: "I like playing Valorant"
    │
    ▼
[CBL] memory_write allowed? → YES (assistant mode)
    │
    ▼
[classify_input()]
  is_important_memory() → {type: "preference", content: "..."}
    │
    ▼
[_memory_write_confidence()]
  Confidence: "high" (preference type)
    │
    ▼
[Execute immediately]
  add_long_memory() → saves to long_memory.json
    │
    ▼
[Log to Ledger]
  log_event(
    action_id: "abc123...",
    event_type: "memory_write",
    approved: True,
    executed: True,
    success: True,
    pre_hash: "xyz...",
    post_hash: "abc...",
  )
    │
    ▼
[Response]
  "Got it — I'll remember that."
```

---

## Data Flow: Denied Action

```
User: "Create a script that logs into my email"
    │
    ▼
[CBL] filesystem_write allowed? → NO (protected)
    │
    ▼
[System message]
  "[CBL] Action 'filesystem_write' not allowed in 'assistant' mode."
    │
    ▼
[Route to normal_chat]
  Let LLM handle the request conversationally
  (can explain what you would do if allowed)
    │
    ▼
[Response]
  "I can't write files or access external accounts,
   but I could help you think through the security..."
```

---

## Workflow: High-Confidence Task

```
User: "remind me to take out trash tomorrow"
    │
    ▼
[CBL] task_add allowed? → YES
    │
    ▼
[classify_input()] → "task_add"
    │
    ▼
[_task_add_proposal()]
  • text: "take out trash"
  • due_at: tomorrow at default time
  • confidence: "high"
  • ask: None
    │
    ▼
[Direct Execution]
  No approval needed (high confidence)
  add_task(text, due_at=None, recurrence=None)
    │
    ▼
[Log to Ledger]
  log_event(..., approved=True, executed=True, ...)
    │
    ▼
[Response]
  "Okay — I'll remind you: take out trash."
```

---

## Workflow: Medium-Confidence Task

```
User: "remind me every week to check the budget"
    │
    ▼
[CBL] task_add allowed? → YES
    │
    ▼
[classify_input()] → "task_add"
    │
    ▼
[_task_add_proposal()]
  • text: "check the budget"
  • recurrence: "weekly"
  • confidence: "medium"  (recurring = ask)
  • ask: "I can set up a weekly task..."
    │
    ▼
[Propose to User]
  Amy: "I can set up a weekly task: 'check the budget'.
         Should I add it?"
    │
    ├─ User: "yes"
    │   └─→ Execute (with approval=True in ledger)
    │
    └─ User: "no"
        └─→ Log rejection (approved=False in ledger)
```

---

## State Hashing (Integrity Verification)

```
hash_state() computes:

  SHA256({
    "tasks": JSON of tasks.json,
    "memory": JSON of long_memory.json
  })

When action executes:

  1. Pre:  hash = "abc123..."
  2. Do:   add_task()
  3. Post: hash = "def456..."
  4. Log:  {pre_hash: "abc123...", post_hash: "def456..."}

Allows verification:
  ✅ What changed?
  ✅ Did execution match intent?
  ✅ Was state modified unexpectedly?
```

---

## Protected Operations (Always Denied)

```python
if not is_capability_allowed("filesystem_write"):
    # Deny immediately at CBL
    # No proposal, no asking
    # No exceptions in any mode
    return "normal_chat", {}  # Fallback to LLM

if not is_capability_allowed("command_exec"):
    # Same: immediate denial
    return "normal_chat", {}
```

These are **hardcoded safeguards**. Even if someone:
- Changes AGENT_MODE
- Adds new capability
- Modifies confidence scoring

Filesystem and command execution remain disabled.

---

## Integration Points Summary

| Location | Purpose | Default |
|----------|---------|---------|
| `AGENT_MODE` | Top-level mode setting | "assistant" |
| `CAPABILITIES` | Policy map | Define all allowed actions |
| `is_capability_allowed()` | Enforcement | Check before propose |
| `retrieval_router()` | RAG source selection | memory/ledger/docs/None |
| `_task_add_proposal()` | Task proposal | Check CBL first |
| `classify_input()` | Intent routing | Check CBL for each type |
| Plan handler | Non-mutating reasoning | Logged but no state change |

---

## Summary

Amy is now a **bounded agent**:

1. **Intent boundaries** (CBL) — define what can be considered
2. **Retrieval routing** (RAG source selection) — make input safe
3. **Plan mode** (non-mutating) — enable safe reasoning
4. **Full audit** (transactional ledger) — make all actions visible

This creates a system ready for:
- ✅ Safe RAG integration (sources are routed, output is bounded)
- ✅ Confident autonomy (high-confidence paths can execute unilaterally)
- ✅ Future expansion (new features are safe by default)
- ✅ Audit compliance (every action logged with state hash)

The **Capability Boundary Layer is the foundation** on which all future features build.
