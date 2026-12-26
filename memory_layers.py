# memory_layers.py
# Separates memory into two layers: Authoritative (ground truth) and Recall (reference)
#
# AUTHORITATIVE MEMORY (Source of Truth)
# =====================================
# These are facts about the user that are GUARANTEED TRUE.
# No embeddings needed. Rule-based retrieval only.
# Directly usable for decision-making.
#
# Types:
#   • preference: User's stated preferences (likes/dislikes, interests)
#   • personal: Facts about user's life (family, background, situation)
#   • system: Technical facts (hardware, software, configuration)
#
# Examples:
#   • "User likes Valorant"
#   • "User's brother plays chess"
#   • "I am using Python 3.10"
#
# Storage: long_memory.json (existing)
# Retrieval: Deterministic + metadata indexing (existing)
# Use in LLM: Inject directly as ground truth
#
# RECALL MEMORY (Reference, May Be Incomplete)
# =============================================
# These are historical notes that provide CONTEXT, not TRUTH.
# May contain summaries, conversations, thoughts, logs.
# Used for RAG (embeddings-based retrieval).
#
# Types:
#   • conversation: Past conversations/interactions
#   • note: User notes and thoughts
#   • summary: Summaries of past events or decisions
#   • log: Activity logs or records
#
# Examples:
#   • "Today we discussed a new project idea"
#   • "User mentioned feeling stressed about deadlines"
#   • "Previously tried tool X, found it useful"
#
# Storage: recall_memory.jsonl (append-only)
# Retrieval: Embedding-based RAG (sentence-transformers)
# Use in LLM: Inject with disclaimer "REFERENCE (may be incomplete)"
#
# KEY INVARIANT:
# ==============
# RAG (recall memory) output can NEVER directly influence actions.
# It can only:
#   • Provide context for LLM reasoning
#   • Be labeled explicitly as reference
#   • Require full approval chain before any action
#
# This separation ensures:
#   ✅ Ground truth is always available (authoritative)
#   ✅ Rich context is available (recall)
#   ✅ RAG never creates actions (read-only by design)
#   ✅ User can always trust decisions based on authoritative memory

import json
import os
from datetime import datetime
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RECALL_MEMORY_FILE = os.path.join(BASE_DIR, "recall_memory.jsonl")


def add_recall_memory(entry: dict) -> None:
    """
    Add a recall memory entry (reference, not truth).
    
    This is for RAG: conversations, notes, summaries, logs.
    These are NOT authoritative — they provide context only.
    
    Args:
        entry: {
            "type": "conversation|note|summary|log",
            "content": "text of the memory",
            "timestamp": "ISO format or None for now",
            "tags": ["optional", "tags"],
        }
    """
    if not isinstance(entry, dict):
        return
    
    timestamp = entry.get("timestamp") or datetime.now().isoformat()
    record = {
        "type": entry.get("type", "note"),
        "content": entry.get("content", ""),
        "timestamp": timestamp,
        "tags": entry.get("tags", []),
    }
    
    try:
        with open(RECALL_MEMORY_FILE, "a") as f:
            f.write(json.dumps(record) + "\n")
    except Exception:
        pass


def get_recall_memories(limit: int = 100) -> list[dict]:
    """
    Read recent recall memories (for RAG indexing).
    
    Returns list of recent entries in reverse chronological order.
    """
    if not os.path.exists(RECALL_MEMORY_FILE):
        return []
    
    try:
        entries = []
        with open(RECALL_MEMORY_FILE, "r") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except Exception:
                        pass
        
        # Return most recent first
        entries.reverse()
        return entries[:limit]
    except Exception:
        return []


def clear_recall_memory() -> None:
    """Clear all recall memories (useful for RAG reindexing)."""
    try:
        with open(RECALL_MEMORY_FILE, "w") as f:
            pass
    except Exception:
        pass


# Example: What should be in each layer

AUTHORITATIVE_EXAMPLES = [
    # From is_important_memory() in original code
    {"type": "preference", "content": "User likes Valorant"},
    {"type": "preference", "content": "User prefers Dark mode"},
    {"type": "personal", "content": "My brother plays chess"},
    {"type": "personal", "content": "My mom makes amazing pasta"},
    {"type": "system", "content": "I am using Python 3.10"},
    {"type": "system", "content": "I use VS Code for development"},
]

RECALL_EXAMPLES = [
    # What should go into recall_memory.jsonl for RAG
    {
        "type": "conversation",
        "content": "Today we discussed a new project idea for Q2",
        "timestamp": "2026-02-01T10:00:00",
        "tags": ["project", "planning"],
    },
    {
        "type": "note",
        "content": "Tried using tool X yesterday, found it slow for large files",
        "timestamp": "2026-02-01T09:00:00",
        "tags": ["tool", "performance"],
    },
    {
        "type": "summary",
        "content": "Week overview: Completed 3 tasks, learned about RAG systems",
        "timestamp": "2026-02-01T18:00:00",
        "tags": ["weekly", "summary"],
    },
    {
        "type": "log",
        "content": "Ran system diagnostics at 14:00, all healthy",
        "timestamp": "2026-02-01T14:00:00",
        "tags": ["system", "diagnostics"],
    },
]
