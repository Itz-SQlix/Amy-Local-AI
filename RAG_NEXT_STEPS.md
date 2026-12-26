# RAG Foundation — Next Steps

## Current State
✅ Retrieval router enforces routing
✅ Memory layers separated
✅ RAG module structure ready
✅ Integration complete
✅ All syntax valid

## What You Can Do Now

### 1. Enable RAG (5 minutes)
```bash
pip install sentence-transformers
python3 -c "from rag.ingest import ingest_recall_memories; ingest_recall_memories()"
```

Then Amy will automatically use RAG for general chat queries.

### 2. Collect Recall Memories
Add recall memories throughout conversations:
```python
from memory_layers import add_recall_memory

add_recall_memory({
    "type": "conversation",
    "content": "Discussed X with user",
    "tags": ["topic1", "topic2"],
})
```

### 3. Watch the System Work
```bash
python3 chat.py
```

When you ask a general question:
- RAG searches recall memories
- Results labeled as "REFERENCE"
- LLM uses context to answer
- No actions created directly

## What's NOT Yet Implemented

🔲 Ledger injection (source == "ledger")
🔲 Docs retrieval (source == "project_docs")
🔲 Execution rollback (undo actions)
🔲 Autonomous loops (execute without asking)

## The Path Forward

```
Current: Retrieval routing + Read-only RAG
   ↓
Next: Ledger injection + Docs retrieval
   ↓
Then: Execution rollback (undo capability)
   ↓
Finally: Autonomous loops (safe execution without approval)
```

## Key Constraint

**RAG output can only influence words, never actions.**

```
User: "What should I do?"
     ↓
RAG finds: "Previously, you tried X and it worked well"
     ↓
LLM reasoning: "Based on this context, you might try..."
     ↓
Output: Suggestion (NOT automatic action)
     ↓
User must explicitly approve any action
```

## Files to Know

- `memory_layers.py` — Two-layer memory API
- `rag/search.py` — RAG query interface
- `rag/index.py` — Vector storage
- `rag/ingest.py` — Embedding generation
- `chat.py` — Main integration point

## Documentation

- `RAG_FOUNDATION.md` — Complete reference (500+ lines)
- `RAG_IMPLEMENTATION_COMPLETE.md` — This implementation summary

---

The foundation is rock-solid. RAG is ready to enable. Autonomy comes after rollback.
