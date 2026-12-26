# RAG Foundation — Implementation Complete

## ✅ What Was Delivered

A **read-only RAG system** with strict separation between authoritative memory (ground truth) and recall memory (reference). No actions created, only context provided.

---

## 🎯 Four Steps Completed

### Step 1: Enforce retrieval_router() ✅

The retrieval router now **gates all memory injection** in the LLM path.

**Changed**:
- `chat.py` lines ~1520-1535

**What happens**:
```python
source = retrieval_router(user)  # Route to: memory|ledger|project_docs|None

if source == "memory":
    relevant = get_relevant_memories(...)  # Only authoritative
    system_bits.append(format_personal_context(relevant))
elif source == "ledger":
    # Inject ledger summaries (future)
    pass
elif source == "project_docs":
    # Inject docs (future)
    pass
else:
    # General chat: use RAG if available
    if HAS_RAG:
        rag_hits = rag_search(user, top_k=3)
        system_bits.append(format_rag_results(rag_hits))
```

**Why**: No more blind memory injection. Every query route is explicit.

---

### Step 2: Split Memory into Two Layers ✅

**New file**: `memory_layers.py`

#### A. Authoritative Memory (Ground Truth)

- **Storage**: `long_memory.json` (existing)
- **Types**: preference, personal, system
- **Retrieval**: Rule-based (existing)
- **Confidence**: 100%
- **Usage**: Decision-making

Examples:
```
"User likes Valorant"
"My brother plays chess"
"I am using Python 3.10"
```

#### B. Recall Memory (Reference for RAG)

- **Storage**: `recall_memory.jsonl` (append-only, new)
- **Types**: conversation, note, summary, log
- **Retrieval**: Embedding-based (RAG)
- **Confidence**: Reference (may be incomplete)
- **Usage**: LLM context only

Examples:
```
"Discussed new project ideas today"
"User mentioned feeling stressed about deadlines"
"Previously tried tool X, worked well"
```

**New functions**:
```python
add_recall_memory(entry)         # Add to recall layer
get_recall_memories(limit=100)   # Fetch for RAG indexing
```

---

### Step 3: Create RAG Module Structure ✅

**New directory**: `rag/`

```
rag/
├── __init__.py        # Exports: rag_search, ingest_recall_memories
├── index.py           # SQLite vector storage (no FAISS)
├── ingest.py          # Embedding generation (sentence-transformers)
└── search.py          # Query search + formatting
```

#### `rag/index.py` — Vector Storage

- **Storage**: SQLite (no FAISS complexity)
- **Search**: Cosine similarity
- **Functions**:
  - `init_db()` — Create schema
  - `store_vector()` — Save embedding + metadata
  - `search_vectors()` — Find similar vectors
  - `clear_index()` — Reset for reindexing

#### `rag/ingest.py` — Embedding & Indexing

- **Model**: `all-MiniLM-L6-v2` (22MB, CPU-safe)
- **Graceful degradation**: If sentence-transformers not installed, RAG disabled
- **Functions**:
  - `ingest_recall_memories()` — Full reindex
  - `add_single_recall()` — Incremental add
  - `load_model()` — Lazy load

#### `rag/search.py` — Query Search

- **Read-only**: Only retrieval, never mutation
- **Labeling**: Always "REFERENCE (may be incomplete)"
- **Functions**:
  - `rag_search(query, top_k=3)` — Semantic search
  - `format_rag_results(hits)` — Format for LLM

---

### Step 4: Read-Only RAG Integration ✅

**Updated**: `chat.py`

**Added imports**:
```python
from memory_layers import add_recall_memory, get_recall_memories as get_recall_mem

try:
    from rag.search import rag_search, format_rag_results
    HAS_RAG = True
except Exception:
    HAS_RAG = False
```

**Added in LLM path**:
```python
# General chat only — no blind memory injection
if source is None and HAS_RAG:
    rag_hits = rag_search(user, top_k=3)
    if rag_hits:
        system_bits.append(format_rag_results(rag_hits))
```

**Key constraint**: RAG output **can only influence words**. Never actions.

---

## 📁 Files Created/Modified

### New Files
- `memory_layers.py` (150 lines) — Two-layer memory system
- `rag/__init__.py` (10 lines) — Module exports
- `rag/index.py` (120 lines) — SQLite vector storage
- `rag/ingest.py` (130 lines) — Embedding & indexing
- `rag/search.py` (100 lines) — Query search & formatting
- `RAG_FOUNDATION.md` (500+ lines) — Complete reference

### Modified Files
- `chat.py` — Added RAG imports, retrieval router enforcement, RAG integration

### Unchanged (Still Working)
- `long_memory.json` — Authoritative memory (unchanged)
- All existing memory functions — Used for "memory" source routing

---

## 🔒 Safety Guarantees

### RAG is Read-Only By Design

```python
# ✅ ALLOWED: RAG influences reasoning
system_bits.append("REFERENCE: " + rag_results)
response = llm_chat(messages)

# ❌ BLOCKED: RAG directly creates action
# Even if RAG says "create task", this won't run:
if rag_suggests_action():
    add_task(...)  # Protected by CBL + approval layer
```

### Hard Constraints

| Constraint | Enforced By | Scope |
|-----------|-----------|-------|
| RAG never creates actions | Approval layer + CBL | All modes |
| RAG labeled as reference | format_rag_results() | Always |
| Authoritative separate from recall | memory_layers.py | By design |
| Retrieval routing enforced | retrieval_router() in LLM path | Always |

### Layered Defense

```
Query → retrieval_router() → Source determination
  ↓
[memory] → get_relevant_memories() → Direct injection
[ledger] → get_recent_actions() [future] → Direct injection
[docs] → retrieve_docs() [future] → Direct injection
[None] → rag_search() → REFERENCE label

All paths → LLM reasoning → No action creation
           → User approval → Action execution + ledger
```

---

## 📊 Architecture Comparison

### Before This Implementation
```
User Query → get_relevant_memories() → Inject into LLM
           (Always, no routing)
```

### After This Implementation
```
User Query → retrieval_router() → Source (memory|ledger|docs|None)
           ↓
[memory]        → get_relevant_memories() → Direct
[ledger]        → [Future: action summaries] → Direct
[project_docs]  → [Future: docs retrieval] → Direct
[None + RAG]    → rag_search() → REFERENCE label
           ↓
All paths → LLM context → No action creation
```

---

## 🚀 How to Use

### Enable RAG (Optional)

```bash
pip install sentence-transformers
```

Then index recall memories:
```python
from rag.ingest import ingest_recall_memories
ingest_recall_memories()
```

### Add Recall Memory (During Chat)

```python
from memory_layers import add_recall_memory

add_recall_memory({
    "type": "conversation",
    "content": "Discussed performance optimization",
    "timestamp": "2026-02-01T10:00:00",
    "tags": ["performance", "optimization"],
})
```

### Query Recall Memory

```python
from rag.search import rag_search, format_rag_results

hits = rag_search("What have we discussed about performance?", top_k=3)
formatted = format_rag_results(hits)
# → "REFERENCE MATERIALS (may be incomplete, not guaranteed truth):"
#    "1. [CONVERSATION] (relevance: 87%)"
#       "Discussed performance optimization..."
```

### Run Amy (RAG Enabled)

```bash
python3 chat.py
```

RAG automatically:
- Loads model on first general query
- Injects context for better reasoning
- Labels everything as reference

---

## 🧪 Testing

### Test 1: Retrieval Router

```bash
python3 << 'EOF'
from chat import retrieval_router

assert retrieval_router("what do you know about me?") == "memory"
assert retrieval_router("what have you done?") == "ledger"
assert retrieval_router("how do you work?") == "project_docs"
assert retrieval_router("should I take a break?") is None
print("✅ Retrieval router working correctly")
EOF
```

### Test 2: Memory Layers

```bash
python3 << 'EOF'
from memory_layers import add_recall_memory, get_recall_memories

add_recall_memory({
    "type": "note",
    "content": "Test recall memory",
    "tags": ["test"],
})

memories = get_recall_memories()
assert len(memories) > 0
assert memories[0]["content"] == "Test recall memory"
print("✅ Memory layers working correctly")
EOF
```

### Test 3: RAG Graceful Fallback

```bash
python3 << 'EOF'
# This should work even without sentence-transformers
from rag.search import rag_search

hits = rag_search("test query")
# Should be empty list, no error
assert isinstance(hits, list)
print("✅ RAG gracefully handles missing dependencies")
EOF
```

---

## ✅ Verification

All syntax valid:
```
✅ memory_layers.py
✅ rag/__init__.py
✅ rag/index.py
✅ rag/ingest.py
✅ rag/search.py
✅ chat.py
```

All imports resolve:
```
✅ memory_layers available in chat.py
✅ rag.search available in chat.py
✅ Graceful degradation if sentence-transformers missing
```

---

## 🎯 Current State

### Implemented ✅
- Retrieval routing enforcement
- Memory layer separation
- RAG module structure
- Sentence-transformers integration
- SQLite vector storage
- Read-only semantics
- Graceful degradation

### Ready for (Next Steps)
- RAG indexing with `ingest_recall_memories()`
- Ledger injection (in "ledger" source route)
- Docs retrieval (in "project_docs" source route)
- Execution rollback (after RAG stabilizes)
- Autonomous loops (after rollback)

---

## 🔑 Key Principles

### 1. Intent > Blindness
Every memory injection is routed, never blind.

### 2. Truth Layers
Authoritative (100%) separate from reference (incomplete).

### 3. Read-Only RAG
RAG influences words, never actions.

### 4. Graceful Degradation
Works without embeddings, better with them.

### 5. Explicit Labeling
RAG always marked as "REFERENCE (may be incomplete)".

---

## 📖 Documentation

**Complete guide**: [RAG_FOUNDATION.md](RAG_FOUNDATION.md)
- 500+ lines
- All components explained
- Usage examples
- Testing guide
- Architecture diagrams

---

## Summary

The **RAG foundation is ready**:

✅ Retrieval router enforces routing
✅ Memory layers separate truth from context
✅ RAG module provides semantic search
✅ Integration with chat.py complete
✅ Read-only constraints enforced
✅ All syntax valid
✅ Gracefully degrades without embeddings

**Next**: `pip install sentence-transformers` → `ingest_recall_memories()` → RAG enabled

All operations remain **bounded by CBL, audited in ledger, and locked behind approval chains**. RAG is purely informational context for the LLM.

The path to execution rollback is now clear (after RAG stabilizes). Autonomy becomes safe once you can undo.
