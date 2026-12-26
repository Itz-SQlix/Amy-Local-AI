# Capability Boundary Layer (CBL)

## Overview

The Capability Boundary Layer is a static, intent-level containment system that answers a single critical question:

**"Is this type of action even allowed to be considered in this mode?"**

This is **NOT** permissions (those are checked later). This is **intent-level containment** — preventing entire categories of actions from being proposed, planned, or executed based on the current agent mode.

**Why this matters**: Before you can safely add RAG, autonomy, or advanced planning, you must define hard boundaries about what types of actions can even be contemplated.

---

## Quick Start

### Set the agent mode:

```bash
export AGENT_MODE="assistant"
python3 chat.py
```

Or programmatically:
```python
# Defaults to "assistant" if not set
AGENT_MODE = os.environ.get("AGENT_MODE", "assistant")
```

### Check what's allowed:

```python
if is_capability_allowed("task_add"):
    # Safe to propose task_add actions
    pass
else:
    # task_add is not allowed in this mode
    # Deny at boundary layer, don't even propose
    pass
```

---

## The Three Modes

### 1. Assistant (Default)

**Intended for**: Conversational interaction with limited action capability.

```python
"assistant": {
    "tool_call": True,          # ✅ Can run read-only tools
    "task_add": True,           # ✅ Can add tasks
    "memory_write": True,       # ✅ Can write memories
    "plan": True,               # ✅ Can reason about plans (non-mutating)
    "filesystem_write": False,  # ❌ Cannot write files
    "command_exec": False,      # ❌ Cannot run arbitrary commands
}
```

**Behavior**:
- All normal Amy features work
- Can add tasks, write memories, execute read-only tools
- Cannot write to filesystem or execute commands
- Can reason about hypothetical actions (planning)

---

### 2. Planner

**Intended for**: Advanced reasoning with emphasis on planning before execution.

```python
"planner": {
    "tool_call": True,
    "task_add": True,
    "memory_write": True,
    "plan": True,               # ⭐ Primary mode for planning
    "filesystem_write": False,
    "command_exec": False,
}
```

**Behavior**:
- Same capabilities as assistant
- Designed for "what if" reasoning
- Plans are logged but never executed
- Excellent foundation for RAG integration (plans = safe reasoning)

---

### 3. Autonomous

**Intended for**: Self-directed action with full task and memory management.

```python
"autonomous": {
    "tool_call": True,
    "task_add": True,
    "memory_write": True,
    "plan": True,
    "filesystem_write": False,  # Still protected
    "command_exec": False,      # Still protected
}
```

**Behavior**:
- Same capabilities as assistant/planner
- **Future**: Can execute without approval (when confidence is high)
- Filesystem and command execution **always protected** (never enabled)
- Ready for full autonomy within safe boundaries

---

## How It Works

### 1. Boundary Check (Earliest)

When any intent-level action is about to be proposed (task_add, memory_write, tool_call, etc.), the **first check** is the capability boundary:

```python
def is_capability_allowed(action_type: str) -> bool:
    policy = CAPABILITIES.get(AGENT_MODE, {})
    allowed = policy.get(action_type, False)
    
    if not allowed:
        show_system_message(
            f"[CBL] Action '{action_type}' not allowed in '{AGENT_MODE}' mode."
        )
    
    return allowed
```

**Location**: Checked in rule engine before action creation.

**Order of enforcement**:
1. ✅ Capability boundary (CBL) — do we allow this action type at all?
2. ✅ Intent classification — what is the user asking for?
3. ✅ Confidence scoring — should we ask permission?
4. ✅ Approval layer — does the user approve?
5. ✅ Transactional ledger — log the execution
6. ✅ Execution — actually do it

### 2. Retrieval Router

Determines which source (memory, ledger, docs) to use for answering questions. This allows RAG to be **read-only** by design.

```python
def retrieval_router(user_text: str) -> str | None:
    """Returns: "memory", "ledger", "project_docs", or None (general chat)"""
```

**Rules**:
- User asks about themselves → `"memory"` (ground truth)
- User asks about past actions → `"ledger"` (audit truth)
- User asks about system architecture → `"project_docs"` (reference)
- General chat → `None` (LLM reasoning)

**Critical invariant**: RAG output can NEVER directly create actions.

It can only:
- Answer questions
- Suggest approaches
- Propose plans (non-mutating)

---

## Plan Action Type

### What is a Plan?

A plan is a **non-mutating action** that:
- Is logged to the ledger (for audit)
- Is hashed in state (for integrity)
- **NEVER mutates state** (no tasks added, no memory written)
- Can reference tools/actions hypothetically
- Enables safe exploration before execution

### Example

User: "What if I wanted to schedule a recurring meeting reminder?"

```
[CBL] plan action is allowed in this mode ✅
[Ledger] Logged: action_id=abc123, type=plan, intent="...", executed=False
[Planning Mode] LLM reasons: "I would create a task with recurrence=weekly..."
[No mutation] State hash unchanged: pre=xyz, post=xyz
```

The plan is **logged** (for audit), but **never executed** (safe exploration).

### Usage in Main Loop

```python
if kind == "plan":
    # 1. Check capability
    if is_capability_allowed("plan"):
        # 2. Create action ID and hash state
        action_id = _next_action_id()
        pre_state_hash = hash_state()
        
        # 3. Log the plan (non-mutating)
        log_event(
            event_type="plan",
            action_id=action_id,
            intent=user,
            executed=False,  # Plans are never executed
            pre_state_hash=pre_state_hash,
            post_state_hash=pre_state_hash,  # Unchanged
        )
        
        # 4. Ask LLM for reasoning (with explicit planning context)
        messages = [{"role": "system", "content": "PLANNING MODE: reason about what you would do..."}]
        out = ollama_chat(messages)
        show_amy_message(out)
```

---

## Integration Points

### In Rule Engine (classify_input)

All action proposal points now check CBL:

```python
# Task addition
if t.startswith("remind me"):
    if is_capability_allowed("task_add"):
        return "task_add", {}
    else:
        return "normal_chat", {}  # Deny silently

# Memory writing
mem_obj = is_important_memory(raw)
if mem_obj:
    if is_capability_allowed("memory_write"):
        return "memory_write", {"mem_obj": mem_obj}
    else:
        return "normal_chat", {}

# Tool calling
if t in {"os info", "system info"}:
    if is_capability_allowed("tool_call"):
        return "tool_propose", {"tool": "get_os_info", "params": {}}
    else:
        return "normal_chat", {}
```

### In Action Proposals

The `_task_add_proposal` function checks capability:

```python
def _task_add_proposal(user_text: str) -> dict:
    # Capability boundary: check if task_add is allowed in this mode
    if not is_capability_allowed("task_add"):
        return {
            "action": "task_add",
            "payload": {},
            "confidence": "low",
            "ask": f"Task creation is not available in '{AGENT_MODE}' mode.",
        }
    
    # ... rest of proposal logic
```

---

## Safety Guarantees

### Layered Defense

1. **CBL (Capability Boundary)**: Prevents entire action types from being considered
2. **Intent Classification**: Determines what user is asking for
3. **Confidence Scoring**: Decides if approval is needed
4. **Approval Layer**: User must say "yes"
5. **Transactional Ledger**: Logs all mutations with state hashes
6. **Execution**: Actually performs the action

**You cannot bypass CBL**: If a capability is not in CAPABILITIES, it simply cannot be proposed.

### Protected Operations (Always Denied)

Even in "autonomous" mode:

```python
"filesystem_write": False,  # Cannot write files
"command_exec": False,      # Cannot run arbitrary commands
```

These are **permanent safeguards** — never enabled, even in future modes.

### Read-Only RAG

Because of CBL + retrieval router:

- RAG sources are explicitly routed (memory/ledger/docs)
- RAG output cannot create actions (only answer/suggest/propose)
- Plans enable safe exploration without mutation
- Execution always goes through: capability check → approval → ledger

---

## Enabling RAG Safely

### Current State

✅ Capability boundaries in place
✅ Retrieval router defined
✅ Plan action type implemented
✅ Read-only architecture enforced

### Next Step

Once you integrate RAG (embeddings + vector DB):

```python
if kind == "normal_chat":
    # Determine retrieval source
    source = retrieval_router(user)
    
    if source == "memory":
        # Inject relevant memories (read-only)
        relevant = get_relevant_memories(user_text=user)
        system_bits.append(format_personal_context(relevant))
    
    elif source == "ledger":
        # Inject action history (read-only, audit-only)
        recent = get_recent_actions(limit=10)
        system_bits.append(format_action_summary(recent))
    
    elif source == "project_docs":
        # Inject documentation (reference, can be incomplete)
        docs = retrieve_docs(user)
        system_bits.append(format_docs(docs))
    
    # LLM reasoning (output cannot create actions directly)
    out = ollama_chat(messages)
    show_amy_message(out)
```

**Guarantee**: Even if RAG injects 10,000 tokens, the agent still cannot create actions without going through:
1. Capability check (CBL)
2. Confidence scoring
3. User approval
4. Ledger logging

---

## Testing the CBL

### Test 1: Check Allowed Actions

```bash
export AGENT_MODE="assistant"
python3 -c "
from chat import AGENT_MODE, CAPABILITIES, is_capability_allowed

print(f'Mode: {AGENT_MODE}')
print(f'task_add allowed: {is_capability_allowed(\"task_add\")}')
print(f'filesystem_write allowed: {is_capability_allowed(\"filesystem_write\")}')
"
```

### Test 2: Mode Switching

```bash
export AGENT_MODE="planner"
python3 chat.py
# Try: "what if i scheduled a daily meeting?"
# Should trigger planning mode (non-mutating reasoning)
```

### Test 3: Denied Actions

```bash
export AGENT_MODE="assistant"
python3 chat.py
# Hypothetically: if filesystem_write was in task_add...
# Would be denied at CBL before even proposing
```

---

## Configuration Reference

### Environment Variables

```bash
export AGENT_MODE="assistant"      # or "planner", "autonomous"
export OLLAMA_URL="http://127.0.0.1:11434"
export OLLAMA_MODEL="amy"
```

### Python Access

```python
from chat import AGENT_MODE, CAPABILITIES, is_capability_allowed, retrieval_router

# Check what mode we're in
print(AGENT_MODE)

# Check what's allowed
print(CAPABILITIES[AGENT_MODE])

# Use in code
if is_capability_allowed("task_add"):
    # Safe to propose task_add
    pass

# Route retrieval
source = retrieval_router("what do you know about me?")
# Returns: "memory"
```

---

## Philosophy

The Capability Boundary Layer embodies one core principle:

> **"Default to deny. Whitelist only what is safe. Make future features safe by default."**

This means:

- ✅ New action types start as `False` until explicitly enabled
- ✅ New modes inherit this protection
- ✅ Dangerous capabilities (filesystem_write, command_exec) are never enabled
- ✅ RAG integration is safe because plans enable reasoning without mutation
- ✅ Future autonomous modes are bounded by intent, not just permission

---

## What's Next?

### Immediate (Done)

✅ CBL with three modes (assistant/planner/autonomous)
✅ Capability checks in rule engine
✅ Retrieval router for safe RAG source selection
✅ Plan action type for non-mutating reasoning

### Coming Soon

1. **RAG Integration**: Use retrieval_router() to inject memory/ledger/docs
2. **Confidence-to-Autonomy**: High-confidence paths → autonomous execution (bypassing approval)
3. **Advanced Planning**: Multi-step plan composition with dependency analysis
4. **Hypothesis Testing**: Plans enable safe "what if" exploration with ledger logging

### Design Principles

- **Intent > Action**: Define what agent can consider before how it decides
- **Audit > Trust**: Log everything; make mutation visible
- **Plan > Execute**: Separate reasoning from action; enable safe exploration
- **Boundary > Approval**: Deny at boundary layer; don't ask permission for impossible things

---

## Summary

The Capability Boundary Layer is the foundation for safe autonomous operation. It:

1. Defines what action types are allowed per mode
2. Enforces these checks before anything is proposed
3. Enables safe RAG through read-only retrieval routing
4. Supports planning as non-mutating reasoning
5. Ensures RAG output cannot directly create actions

Together, these create a system where:
- **The agent knows its constraints**
- **RAG enriches reasoning safely**
- **Future autonomy is built on proven boundaries**
- **All operations are logged and auditable**

This is not about micromanaging every decision. It's about defining safe bounds, then operating confidently within them.
