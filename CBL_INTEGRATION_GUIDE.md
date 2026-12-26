# Capability Boundary Layer — Quick Reference & Integration Guide

## What Was Added

| Component | Purpose | Location |
|-----------|---------|----------|
| `AGENT_MODE` | Configurable mode: assistant \| planner \| autonomous | chat.py top-level constant |
| `CAPABILITIES` | Static policy map defining what's allowed per mode | chat.py config section |
| `is_capability_allowed()` | Enforcement function: checks if action is allowed | chat.py utility |
| `retrieval_router()` | Routes queries to appropriate retrieval source | chat.py utility |
| CBL checks in rule engine | Integrated into every action proposal point | classify_input() |
| Plan action handler | Non-mutating reasoning mode with logging | chat loop |

---

## Quick Integration

### 1. Setting the Mode

```bash
# Default (assistant)
python3 chat.py

# Planner mode
export AGENT_MODE="planner" python3 chat.py

# Autonomous mode (future)
export AGENT_MODE="autonomous" python3 chat.py
```

### 2. Using Capability Checks

```python
# In your code, before proposing any action:
if is_capability_allowed("task_add"):
    # Propose task_add
    return "task_add", {...}
else:
    # Deny at boundary layer
    return "normal_chat", {}  # Skip to LLM
```

### 3. Routing Retrieval Sources (for RAG)

```python
# Determine where to get information for this query
source = retrieval_router(user_text)

if source == "memory":
    memories = get_relevant_memories(user_text)
    # Inject into context (read-only)
    system_bits.append(format_personal_context(memories))

elif source == "ledger":
    actions = get_recent_actions(limit=10)
    # Inject action history (read-only, audit-only)
    system_bits.append(format_action_summary(actions))

elif source == "project_docs":
    docs = retrieve_docs(user_text)
    # Inject docs (reference, can be incomplete)
    system_bits.append(format_docs(docs))

# LLM reasoning happens here
# Output cannot create actions directly (by design)
```

### 4. Creating Plans (Non-Mutating Actions)

```python
# When user asks hypothetical question
if kind == "plan":
    action_id = _next_action_id()
    pre_hash = hash_state()
    
    # 1. Log the plan (never mutates)
    log_event(
        event_type="plan",
        action_id=action_id,
        intent=user,
        executed=False,  # Key: plans are never executed
        pre_state_hash=pre_hash,
        post_state_hash=pre_hash,  # No mutation
    )
    
    # 2. Ask LLM to reason
    system_bits.append("PLANNING MODE: Explain what you would do...")
    out = ollama_chat(messages)
    show_amy_message(out)
```

---

## Current Capability Matrix

### Assistant Mode (Default)

```
✅ tool_call        (read-only tools like get_os_info)
✅ task_add         (create reminders and tasks)
✅ memory_write     (save facts about user)
✅ plan             (reason about hypotheticals)
❌ filesystem_write (cannot create/edit files)
❌ command_exec     (cannot run arbitrary commands)
```

### Planner Mode

```
✅ tool_call
✅ task_add
✅ memory_write
✅ plan             (primary mode for planning)
❌ filesystem_write
❌ command_exec
```

### Autonomous Mode

```
✅ tool_call
✅ task_add
✅ memory_write
✅ plan
❌ filesystem_write (permanent safeguard)
❌ command_exec     (permanent safeguard)
```

---

## Code Locations (Where CBL is Used)

### In `classify_input()`

All action proposal points check capability:

```python
# Line ~490: Task addition
if t.startswith("remind me"):
    if is_capability_allowed("task_add"):
        return "task_add", {}

# Line ~510: Memory writing
if mem_obj:
    if is_capability_allowed("memory_write"):
        return "memory_write", {"mem_obj": mem_obj}

# Line ~470: Tool proposals
if t in {"os info", ...}:
    if is_capability_allowed("tool_call"):
        return "tool_propose", {...}

# Line ~520: Planning queries
if any(x in t for x in ["what if i", ...]):
    if is_capability_allowed("plan"):
        return "plan", {}
```

### In `_task_add_proposal()`

Line ~390: Checks capability before returning proposal.

```python
def _task_add_proposal(user_text: str) -> dict:
    if not is_capability_allowed("task_add"):
        return {
            "action": "task_add",
            "confidence": "low",
            "ask": f"Task creation is not available in '{AGENT_MODE}' mode.",
        }
    # ...
```

### In Main Chat Loop

Line ~750+: Handles "plan" action type (non-mutating, logged).

---

## Testing the CBL

### Test 1: Verify Mode is Set

```python
python3 << 'EOF'
from chat import AGENT_MODE, CAPABILITIES

print(f"Current mode: {AGENT_MODE}")
print(f"Capabilities: {CAPABILITIES[AGENT_MODE]}")
EOF
```

Output:
```
Current mode: assistant
Capabilities: {'tool_call': True, 'task_add': True, 'memory_write': True, 'plan': True, 'filesystem_write': False, 'command_exec': False}
```

### Test 2: Check Allowed Actions

```python
python3 << 'EOF'
from chat import is_capability_allowed

actions = ["task_add", "memory_write", "tool_call", "plan", "filesystem_write", "command_exec"]

for action in actions:
    allowed = is_capability_allowed(action)
    print(f"{action}: {allowed}")
EOF
```

Output (in assistant mode):
```
task_add: True
memory_write: True
tool_call: True
plan: True
filesystem_write: False
command_exec: False
```

### Test 3: Retrieval Router

```python
python3 << 'EOF'
from chat import retrieval_router

queries = [
    "what do you know about me?",           # Should be "memory"
    "what did you do last?",                # Should be "ledger"
    "how do you work?",                     # Should be "project_docs"
    "who won the Super Bowl?",              # Should be None
]

for q in queries:
    source = retrieval_router(q)
    print(f"'{q}' -> {source}")
EOF
```

Output:
```
'what do you know about me?' -> memory
'what did you do last?' -> ledger
'how do you work?' -> project_docs
'who won the Super Bowl?' -> None
```

---

## Design Pattern: Safe Action Proposal

**When to check CBL:**
1. **Earliest possible** — before classification, before confidence scoring
2. **At proposal point** — don't even offer to do something that's not allowed
3. **Silent denial** — if not allowed, route to normal_chat (LLM can answer differently)

**Pattern:**

```python
# WRONG: Propose first, check later
def propose_action(user_text):
    action = detect_action(user_text)  # Could be denied
    return {"action": action, ...}

# RIGHT: Check capability first
def propose_action(user_text):
    action_type = detect_action_type(user_text)
    
    if not is_capability_allowed(action_type):
        return None  # Don't even propose
    
    action = build_proposal(user_text)
    return {"action": action, ...}
```

---

## Design Pattern: Safe RAG Integration

**RAG can be added now** because:

1. **Retrieval is read-only** → retrieval_router() determines source
2. **Output is bounded** → LLM output cannot directly create actions
3. **Plans enable exploration** → Can reason about actions without mutation
4. **All inputs are logged** → Even planning queries are in ledger

**Pattern:**

```python
# Determine what to inject
source = retrieval_router(user)

if source == "memory":
    memories = get_relevant_memories(user)
    system_prompt += format_memories(memories)

elif source == "ledger":
    actions = get_recent_actions()
    system_prompt += format_actions(actions)

# LLM reasons (output cannot create actions)
response = llm(system_prompt, history)

# User still needs to approve any mutations
if "create task" in response.lower():
    ask_for_approval()
```

---

## Future Extensions

### Adding New Action Types

To add a new action type (e.g., "email_send"):

```python
# 1. Add to CAPABILITIES
CAPABILITIES = {
    "assistant": {
        # ... existing ...
        "email_send": False,  # Default deny
    },
    "planner": {
        # ...
        "email_send": False,
    },
    "autonomous": {
        # ...
        "email_send": False,  # Still protected by default
    },
}

# 2. Add capability check in classify_input()
if detects_email_intent(user):
    if is_capability_allowed("email_send"):
        return "email_propose", {...}
    return "normal_chat", {}

# 3. Add handler in chat loop
if kind == "email_propose":
    # ... existing permission flow ...
```

### Adding New Modes

To add a new mode (e.g., "supervisor"):

```python
CAPABILITIES = {
    # ... existing ...
    "supervisor": {
        "tool_call": True,
        "task_add": True,
        "memory_write": True,
        "plan": True,
        "filesystem_write": False,
        "command_exec": False,
        "user_oversight": True,  # New capability
    },
}
```

---

## Key Principles

1. **Intent > Permission**: Define boundaries before asking approval
2. **Deny by Default**: New capabilities are `False` until explicitly enabled
3. **Audit Everything**: Plans are logged even though they don't mutate
4. **Read-Only RAG**: Retrieval sources are explicit; output cannot create actions
5. **Layered Defense**: CBL + classification + confidence + approval + ledger

---

## Summary

The Capability Boundary Layer is now active. It:

- ✅ Defines what actions are allowed per mode (CAPABILITIES)
- ✅ Enforces checks before proposing any action (is_capability_allowed)
- ✅ Routes retrieval sources safely (retrieval_router)
- ✅ Supports non-mutating plans for safe reasoning
- ✅ Makes RAG safe by design (read-only + bounded)

**Next step**: Integrate actual RAG with embeddings + vector DB, knowing that the boundary layer ensures safe operation.
