# RAG Foundation — Memory Layers & Retrieval Routing

## What Was Implemented

### Step 1: Enforce retrieval_router() ✅
The retrieval router now **gates all LLM context injection**.

**Before** (always inject memories):
```python
relevant = get_relevant_memories(user_text=user)
system_bits.append(format_personal_context(relevant))
```

**After** (check retrieval source first):
```python
source = retrieval_router(user)

if source == "memory":
    relevant = get_relevant_memories(user_text=user)
    system_bits.append(format_personal_context(relevant))
elif source == "ledger":
    # Inject action history (future)
    pass
elif source == "project_docs":
    # Inject documentation (future)
    pass
# else: No injection (general chat)
```

**Why this matters**: The agent now **explicitly decides what to inject based on query intent**. No more blind memory injection.

---

### Step 2: Memory Layers ✅

**New module**: `memory_layers.py` — Separates memory into two distinct layers.

#### A. Authoritative Memory (Ground Truth)

**What it is**: Facts about the user that are **guaranteed true**.
- No embeddings needed
- Rule-based retrieval (existing system)
- Used for decision-making

**Examples**:
- "User likes Valorant"
- "My brother plays chess"
- "I am using Python 3.10"

**Storage**: `long_memory.json` (existing)
**Retrieval**: Deterministic + metadata indexing
**Injection**: Direct, labeled as "facts"

#### B. Recall Memory (Reference, May Be Incomplete)

**What it is**: Historical context that provides **reference, not truth**.
- Conversations, notes, summaries, logs
- Embedding-based retrieval (RAG)
- Used for context, not decisions

**Examples**:
- "Today we discussed a new project"
- "User mentioned feeling stressed"
- "Previously tried tool X, found it useful"

**Storage**: `recall_memory.jsonl` (append-only)
**Retrieval**: Semantic search via embeddings
**Injection**: Labeled "REFERENCE (may be incomplete)"

**Key invariant**:
> RAG output can NEVER directly create actions.
> It can only provide context for LLM reasoning.

---

### Step 3: RAG Module Structure ✅

**New directory**: `rag/` with three modules.

```
rag/
├── __init__.py       # Module exports
├── index.py          # Vector storage (SQLite, no FAISS)
├── ingest.py         # Embedding generation & indexing
└── search.py         # Query search & formatting
```

#### `rag/index.py` — Vector Storage

**Design**: SQLite + JSON (no FAISS complexity)
- Simple cosine similarity search
- Minimal dependencies
- Fast for small-medium datasets

**Functions**:
```python
init_db()           # Create SQLite schema
store_vector(...)   # Store embedding + metadata
search_vectors(...) # Cosine similarity search
clear_index()       # Reset index
```

#### `rag/ingest.py` — Embedding & Indexing

**Design**: Lazy-loads sentence-transformers model only if available

**Model**: `all-MiniLM-L6-v2`
- 22MB (tiny)
- ~5 second embeddings
- CPU-safe (no GPU needed)
- Production-tested

**Functions**:
```python
ingest_recall_memories()  # Full reindex of all recalls
add_single_recall(entry)  # Incremental add
load_model()              # Lazy load embeddings model
```

**Graceful degradation**: If sentence-transformers not installed, RAG silently disabled.

#### `rag/search.py` — Query Search

**Design**: Read-only semantic search

**Functions**:
```python
rag_search(query, top_k=3)      # Find similar memories
format_rag_results(hits)         # Format for LLM injection
```

**Output format**: Explicitly labeled as "REFERENCE (may be incomplete)"

---

### Step 4: Retrieval Integration ✅

Updated `chat.py` to use RAG in LLM path:

```python
# Import RAG (graceful fallback if not available)
try:
    from rag.search import rag_search, format_rag_results
    HAS_RAG = True
except Exception:
    HAS_RAG = False

# In LLM path, after determining source:
if source is None and HAS_RAG:
    rag_hits = rag_search(user, top_k=3)
    if rag_hits:
        rag_context = format_rag_results(rag_hits)
        system_bits.append("\n" + rag_context)
```

**Key**: RAG only injects for general chat (source=None). Authoritative memory queries (source="memory") use direct retrieval.

---

## How It Works

### User Query Flow

```
User: "What did I say about performance last week?"
    │
    ▼
[retrieval_router] → "ledger" (past actions)
    │
    ▼
[No direct memory injection]
[No RAG injection]
[LLM reasoning with system prompt only]
    │
    ▼
Amy: "I don't have specific actions about performance..."
```

```
User: "What's my favorite game?"
    │
    ▼
[retrieval_router] → "memory" (about user)
    │
    ▼
[get_relevant_memories] → Find "User likes Valorant"
    │
    ▼
[Inject directly as fact]
[No RAG (authoritative only)]
    │
    ▼
Amy: "Your favorite game is Valorant."
```

```
User: "What should I do if I'm stuck on a problem?"
    │
    ▼
[retrieval_router] → None (general chat)
    │
    ▼
[RAG search] → Find recall memories:
    • "User was stuck on X, tried Y, worked"
    • "User likes taking breaks to think"
    • "Previously solved similar by..."
    │
    ▼
[Inject with disclaimer "REFERENCE (may be incomplete)"]
    │
    ▼
[LLM reasoning with context + rag suggestions]
    │
    ▼
Amy: "Based on similar situations, you might try..."
```

---

## Architecture

### Memory Layers

```
┌─────────────────────────────────────────┐
│        USER FACTS (Authoritative)       │
├─────────────────────────────────────────┤
│ • Preferences (likes/dislikes)          │
│ • Personal facts (family, background)   │
│ • System facts (hardware, software)     │
│                                         │
│ Storage: long_memory.json               │
│ Format: JSON with metadata              │
│ Retrieval: Rule-based + metadata        │
│ Confidence: 100% (ground truth)        │
└──────────────────────┬──────────────────┘
                       │
          Use directly in decisions
          Always true
          Can base actions on

┌─────────────────────────────────────────┐
│     CONTEXT (Recall, RAG-enabled)       │
├─────────────────────────────────────────┤
│ • Conversations                         │
│ • Notes and thoughts                    │
│ • Summaries of past events              │
│ • Activity logs                         │
│                                         │
│ Storage: recall_memory.jsonl            │
│ Format: JSON lines (append-only)        │
│ Retrieval: Embedding-based search       │
│ Confidence: Reference (may be stale)    │
└──────────────────────┬──────────────────┘
                       │
          Use for LLM reasoning context
          May be incomplete or outdated
          NEVER directly creates actions
```

### Retrieval Router Decision Tree

```
User Query
    │
    ├─ Asks about themselves? → "memory" (authoritative)
    │  • "What do you know about me?"
    │  • "Tell me about my family"
    │  • "Do I have any preferences..."
    │
    ├─ Asks about past actions? → "ledger" (audit trail)
    │  • "What did you do...?"
    │  • "Recent actions"
    │  • "Action history"
    │
    ├─ Asks about system? → "project_docs" (reference)
    │  • "How do you work?"
    │  • "Your architecture"
    │  • "Your capabilities"
    │
    └─ General question → None (LLM + optional RAG)
       • "What should I..."
       • "How do I..."
       • "Tell me about..."
```

---

## RAG Design Principles

### 1. Read-Only by Design

RAG search results **can only influence words**, never actions.

```python
# ✅ ALLOWED: LLM uses RAG for reasoning
system_bits.append("REFERENCE: " + rag_results)
response = llm_chat(messages)

# ❌ NOT ALLOWED: RAG directly creates task
if "task" in rag_results:
    add_task(...)  # This would violate read-only principle
```

### 2. Explicit Labeling

RAG results are always labeled as "REFERENCE" or "may be incomplete".

```python
def format_rag_results(hits):
    lines = ["REFERENCE MATERIALS (may be incomplete, not guaranteed truth):"]
    # ... format hits ...
    return "\n".join(lines)
```

### 3. Layered Information

Different information types have different confidence levels:

| Type | Source | Truth Level | Use |
|------|--------|-----------|-----|
| Preferences | long_memory.json | 100% | Decision-making |
| Personal facts | long_memory.json | 100% | Decision-making |
| System facts | long_memory.json | 100% | Decision-making |
| Conversations | recall_memory.jsonl | Reference | LLM context |
| Notes | recall_memory.jsonl | Reference | LLM context |
| Summaries | recall_memory.jsonl | Reference | LLM context |
| Logs | recall_memory.jsonl | Reference | LLM context |

### 4. Minimal Dependencies

No FAISS, no complex vector DBs.

- sentence-transformers: Only if available (optional)
- SQLite: Standard library
- JSON: Already used

If sentence-transformers not installed:
- `HAS_RAG = False`
- `rag_search()` returns empty list
- System continues normally
- No error, no blocking

---

## Usage Examples

### Example 1: Adding Recall Memory

```python
from memory_layers import add_recall_memory

# After conversation
add_recall_memory({
    "type": "conversation",
    "content": "Discussed new project ideas for Q2",
    "timestamp": "2026-02-01T10:00:00",
    "tags": ["project", "planning"],
})
```

### Example 2: Searching Recall Memory

```python
from rag.search import rag_search, format_rag_results

user_query = "What have we discussed about performance?"
hits = rag_search(user_query, top_k=3)
formatted = format_rag_results(hits)

# Output:
# REFERENCE MATERIALS (may be incomplete, not guaranteed truth):
# Use these for context, but verify important facts:
#
# 1. [CONVERSATION] (relevance: 87%)
#    Discussed performance optimization techniques
#
# 2. [NOTE] (relevance: 82%)
#    User mentioned concern about response times
```

### Example 3: Retrieval Routing

```python
from chat import retrieval_router, is_capability_allowed

# Memory query
source = retrieval_router("What do you know about me?")
# → "memory"

# Ledger query
source = retrieval_router("What have you done?")
# → "ledger"

# General chat
source = retrieval_router("How should I approach this?")
# → None (uses RAG if available)
```

---

## What's Protected (Hard Constraints)

### RAG Cannot Create Actions

Even if RAG says "create task X", the agent won't:

```python
# ❌ This will NOT happen
rag_hits = rag_search(user)  # Suggests "create task for taxes"
add_task("pay taxes")        # NOT called directly from RAG

# ✅ This happens instead
formatted = format_rag_results(rag_hits)
response = llm_chat(messages)  # LLM includes RAG in context
# User must then say "yes" to create the task
```

### Recall Memory Labels

All RAG results include explicit "REFERENCE" disclaimer:

```python
"REFERENCE MATERIALS (may be incomplete, not guaranteed truth):"
```

Not:
- "Here are the facts"
- "This is true"
- "According to your memory"

### Authoritative Memory Separation

Authoritative memory (long_memory.json) is **never touched by RAG**.

- Retrieved separately
- Injected with different labels
- Used for decision-making

---

## Next Steps (Not Yet Implemented)

### 1. RAG Ingestion
```bash
python3 -c "from rag.ingest import ingest_recall_memories; ingest_recall_memories()"
```

Needs `sentence-transformers` installed:
```bash
pip install sentence-transformers
```

### 2. Ledger Injection (future)
```python
elif source == "ledger":
    recent_actions = get_recent_actions(limit=10)
    ledger_summary = format_ledger_summary(recent_actions)
    system_bits.append(ledger_summary)
```

### 3. Docs Retrieval (future)
```python
elif source == "project_docs":
    relevant_docs = retrieve_docs(user)
    system_bits.append(format_docs(relevant_docs))
```

### 4. Execution Rollback (after RAG stabilizes)
```python
# Ability to undo actions based on ledger
rebuild_state(up_to_action_id=123)
```

---

## Testing

### Test 1: Retrieval Router

```python
from chat import retrieval_router

assert retrieval_router("what do you know about me?") == "memory"
assert retrieval_router("what have you done?") == "ledger"
assert retrieval_router("how do you work?") == "project_docs"
assert retrieval_router("how should I approach X?") is None
```

### Test 2: Memory Layers

```python
from memory_layers import add_recall_memory, get_recall_memories

add_recall_memory({
    "type": "note",
    "content": "Test note for RAG",
    "tags": ["test"],
})

memories = get_recall_memories()
assert len(memories) > 0
assert memories[0]["content"] == "Test note for RAG"
```

### Test 3: RAG Graceful Degradation

```python
from rag.search import rag_search

# Even without sentence-transformers:
hits = rag_search("test query")
# Should return [] without error
```

---

## Summary

**Step 1: Enforce retrieval_router()** ✅
- Queries now route to appropriate source (memory/ledger/docs/none)
- No blind memory injection

**Step 2: Split memory into layers** ✅
- Authoritative (long_memory.json): ground truth
- Recall (recall_memory.jsonl): reference for RAG

**Step 3: RAG module structure** ✅
- `rag/index.py`: SQLite-based vector storage
- `rag/ingest.py`: Embedding generation
- `rag/search.py`: Semantic search + formatting

**Step 4: Read-only RAG integration** ✅
- RAG can only influence LLM words
- Never directly creates actions
- Always labeled as "REFERENCE"

**What's NOT yet done**:
- 🔲 Ledger injection (in source == "ledger" path)
- 🔲 Docs retrieval (in source == "project_docs" path)
- 🔲 Execution rollback (after RAG stabilizes)
- 🔲 Autonomous loops (after rollback)

The foundation is ready. RAG can be safely enabled with `pip install sentence-transformers`, then `ingest_recall_memories()` to build the index.

All operations remain **bounded by CBL, audited in ledger, and locked behind approval chains**. RAG is purely informational.
