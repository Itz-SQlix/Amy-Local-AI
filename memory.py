# memory.py
# Structured memory with deterministic 3-pass retrieval (no ML, no embeddings)
#
# Memory format with full metadata indexing:
# {
#   "id": "mem_001",
#   "content": "User likes football",
#   "type": "preference|system|personal|general",
#   "tags": ["sport", "football"],
#   "entities": ["football"],
#   "created_at": "2026-01-31T10:23:11",
#   "source": "user|inferred",
#   "confidence": "high|medium|low",
#   "last_used": "2026-02-01T14:30:45" | null,
#   "usage_count": 5
# }

import json
import os
import re
from datetime import datetime
from typing import Any

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LONG_MEMORY_FILE = os.path.join(BASE_DIR, "long_memory.json")
SHORT_TERM_LIMIT = 8

_MEMORY_ID_COUNTER = 0


def _next_mem_id() -> str:
    global _MEMORY_ID_COUNTER
    _MEMORY_ID_COUNTER = max(_MEMORY_ID_COUNTER, 0)
    _MEMORY_ID_COUNTER += 1
    return f"mem_{_MEMORY_ID_COUNTER:04d}"


def _auto_tag(content: str, mem_type: str) -> list[str]:
    """Extract simple, deterministic tags from content."""
    tags: list[str] = []
    text = (content or "").lower()

    # Type-based tags
    if mem_type == "preference":
        tags.append("preference")
    elif mem_type == "system":
        tags.append("system")
    elif mem_type == "personal":
        tags.append("personal")

    # Content-based tags
    if any(x in text for x in ["mom", "mother"]):
        tags.extend(["family", "mom"])
    if any(x in text for x in ["dad", "father"]):
        tags.extend(["family", "dad"])
    if "brother" in text:
        tags.extend(["family", "brother"])
    if "sister" in text:
        tags.extend(["family", "sister"])

    if any(x in text for x in ["linux", "arch", "ubuntu", "windows", "macos"]):
        tags.append("system")
    if any(x in text for x in ["python", "rust", "typescript", "javascript", "go"]):
        tags.extend(["technology", "programming"])
    if "ollama" in text:
        tags.extend(["system", "ollama"])

    if any(x in text for x in ["football", "soccer", "cricket", "basketball", "tennis"]):
        tags.append("sports")
    if any(x in text for x in ["volleyball", "vollyball"]):
        tags.append("sports")
    if any(x in text for x in ["gym", "workout", "exercise"]):
        tags.append("fitness")

    if any(x in text for x in ["food", "cook", "makes", "recipe", "eat", "dish"]):
        tags.append("food")
    if any(x in text for x in ["biryani", "pizza", "pasta"]):
        tags.append("food")

    if "like" in text:
        tags.append("preference")
    if "prefer" in text:
        tags.append("preference")
    if "dislike" in text:
        tags.append("preference")

    return list(dict.fromkeys(tags))


def _extract_entities(content: str) -> list[str]:
    """Extract named entities (people, places, interests) from content."""
    entities: list[str] = []
    text = (content or "").lower()

    # Sports and interests
    sports_entities = [
        "football", "soccer", "cricket", "basketball", "tennis", "volleyball",
        "gym", "workout", "exercise"
    ]
    for entity in sports_entities:
        if entity in text:
            entities.append(entity)

    # Food
    food_entities = [
        "biryani", "pizza", "pasta", "food", "cooking", "recipe"
    ]
    for entity in food_entities:
        if entity in text:
            entities.append(entity)

    # Technology
    tech_entities = [
        "python", "rust", "typescript", "javascript", "go",
        "linux", "arch", "ubuntu", "windows", "macos", "ollama"
    ]
    for entity in tech_entities:
        if entity in text:
            entities.append(entity)

    # Music
    music_entities = ["weeknd", "music", "song", "artist"]
    for entity in music_entities:
        if entity in text:
            entities.append(entity)

    # Sports teams
    team_entities = ["barca", "barcelona", "arsenal", "real madrid", "manchester united"]
    for entity in team_entities:
        if entity in text:
            entities.append(entity)

    # Remove duplicates and return
    return list(dict.fromkeys(entities))


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def canonical_content(s: str) -> str:
    return " ".join((s or "").strip().lower().split())


def _norm_item_list(s: str) -> list[str]:
    raw = (s or "").replace("&", " and ")
    parts = []
    for chunk in raw.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts.extend([p.strip() for p in chunk.split(" and ")])
    out = []
    for p in parts:
        p = " ".join(p.split()).strip().strip(".")
        if p:
            out.append(p)
    return out


# ---------- File I/O ----------

def load_long_memory() -> list[dict[str, Any]]:
    if not os.path.exists(LONG_MEMORY_FILE):
        return []
    try:
        with open(LONG_MEMORY_FILE, "r") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
        return []
    except Exception:
        return []


def save_long_memory(memory: list[dict[str, Any]]) -> None:
    tmp = LONG_MEMORY_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(memory, f, indent=2)
    os.replace(tmp, LONG_MEMORY_FILE)


# ---------- Memory writing ----------

def add_long_memory(entry: dict[str, Any]) -> None:
    """Write a memory entry with auto-generated metadata."""
    memory = load_long_memory()
    new_content = entry.get("content", "").strip()
    if not new_content:
        return

    # Check for duplicates
    canon_new = canonical_content(new_content)
    for m in memory:
        if canonical_content(m.get("content", "")) == canon_new:
            return

    mem_type = entry.get("type", "general")
    conf = entry.get("confidence", "medium")

    # Auto-generate tags
    tags = _auto_tag(new_content, mem_type)
    
    # Extract entities (simple: proper nouns and specific subjects)
    entities = _extract_entities(new_content)

    store_entry = {
        "id": _next_mem_id(),
        "type": mem_type,
        "content": new_content,
        "tags": tags,
        "entities": entities,
        "source": entry.get("source", "explicit"),
        "confidence": conf,
        "created_at": _now_iso(),
        "last_used": None,
        "usage_count": 0,
    }

    # Resolve preference conflicts
    c_low = canonical_content(new_content)
    remove_set = set()
    if c_low.startswith("user dislikes "):
        item = canonical_content(new_content[len("user dislikes ") :])
        remove_set.add("user likes " + item)
    elif c_low.startswith("user likes "):
        item = canonical_content(new_content[len("user likes ") :])
        remove_set.add("user dislikes " + item)

    if remove_set:
        memory = [m for m in memory if canonical_content(m.get("content", "")) not in remove_set]

    memory.append(store_entry)
    save_long_memory(memory)

    if os.environ.get("AMY_DEBUG_MEMORY") == "1":
        print(f"[memory] Wrote: {store_entry}")


# ---------- 3-pass tiered retrieval (no embeddings, deterministic) ----------

def _extract_query_tokens(query: str) -> set[str]:
    """Extract tokens from user query."""
    return set((query or "").lower().split())


def _extract_query_entities(query: str) -> set[str]:
    """Extract entities mentioned in query."""
    entities: set[str] = set()
    text = (query or "").lower()

    # Check for known entities
    all_entities = [
        "football", "soccer", "cricket", "basketball", "tennis", "volleyball",
        "gym", "workout", "exercise", "biryani", "pizza", "pasta", "food",
        "python", "rust", "typescript", "javascript", "go",
        "linux", "arch", "ubuntu", "windows", "macos", "ollama",
        "weeknd", "music", "song", "artist",
        "barca", "barcelona", "arsenal", "real madrid", "manchester united",
        "mom", "mother", "dad", "father", "brother", "sister"
    ]
    for entity in all_entities:
        if entity in text:
            entities.add(entity)

    return entities


def _pass_1_hard_filter(
    memories: list[dict[str, Any]], query: str
) -> list[dict[str, Any]]:
    """PASS 1: Hard filter by type, tags, and entities."""
    query_tokens = _extract_query_tokens(query)
    query_entities = _extract_query_entities(query)

    candidates: list[dict[str, Any]] = []

    for m in memories:
        if not m:
            continue

        # Always include system and preference facts
        mem_type = str(m.get("type", "")).lower()
        if mem_type in {"system", "preference"}:
            candidates.append(m)
            continue

        # Include if tags overlap with query tokens
        tags = m.get("tags") or []
        if any(tag in query_tokens for tag in tags):
            candidates.append(m)
            continue

        # Include if entities match
        entities = m.get("entities") or []
        if any(entity in query_entities for entity in entities):
            candidates.append(m)
            continue

    return candidates


def _pass_2_token_overlap_score(
    candidates: list[dict[str, Any]], query: str
) -> list[tuple[int, dict[str, Any]]]:
    """PASS 2: Score candidates by token overlap with query."""
    query_tokens = _extract_query_tokens(query)
    scored: list[tuple[int, dict[str, Any]]] = []

    for m in candidates:
        content = (m.get("content") or "").lower()
        content_tokens = set(content.split())

        # Token overlap score
        overlap = len(query_tokens & content_tokens)
        scored.append((overlap, m))

    return scored


def _pass_3_boost_recent_and_frequent(
    scored: list[tuple[int, dict[str, Any]]]
) -> list[tuple[float, dict[str, Any]]]:
    """PASS 3: Boost score based on recency and usage frequency."""
    boosted: list[tuple[float, dict[str, Any]]] = []

    for score, m in scored:
        boost = float(score)

        # Boost by confidence
        conf = str(m.get("confidence", "")).lower()
        if conf == "high":
            boost += 3
        elif conf == "medium":
            boost += 1

        # Boost by type
        mem_type = str(m.get("type", "")).lower()
        if mem_type == "system":
            boost += 2
        elif mem_type == "preference":
            boost += 1

        # Boost by recency (last_used)
        last_used = m.get("last_used")
        if last_used:
            try:
                last_dt = datetime.fromisoformat(last_used)
                now = datetime.now().astimezone()
                age_hours = (now - last_dt).total_seconds() / 3600
                # Decay: newer = higher boost (max 2 points)
                if age_hours < 24:
                    boost += 2.0
                elif age_hours < 7 * 24:
                    boost += 1.5
                elif age_hours < 30 * 24:
                    boost += 1.0
            except Exception:
                pass

        # Boost by usage frequency
        usage_count = m.get("usage_count", 0)
        if usage_count > 0:
            # Log scale: frequent memories get a boost (max 1.5)
            import math
            boost += min(1.5, math.log10(usage_count + 1))

        boosted.append((boost, m))

    return boosted


def retrieve_memories(query: str = "", max_inject: int = 5) -> list[dict[str, Any]]:
    """3-pass deterministic retrieval: hard filter → token score → boost."""
    memory = load_long_memory()

    # PASS 1: Hard filter
    candidates = _pass_1_hard_filter(memory, query) if query else memory

    # PASS 2: Token overlap score
    scored = _pass_2_token_overlap_score(candidates, query)

    # PASS 3: Recency + frequency boost
    boosted = _pass_3_boost_recent_and_frequent(scored)

    # Rank and return top K
    boosted.sort(reverse=True, key=lambda x: x[0])
    return [m for _, m in boosted[:max_inject]]


def _candidate_memories(
    memories: list[dict[str, Any]], user_text: str
) -> list[dict[str, Any]]:
    """Backward compat: Stage A - cheap filter by tag overlap or type."""
    tokens = set((user_text or "").lower().split())
    out: list[dict[str, Any]] = []

    for m in memories:
        if not m:
            continue

        # Always include system + preference facts
        typ = str(m.get("type", "")).lower()
        if typ in {"system", "preference"}:
            out.append(m)
            continue

        # Include if tags overlap
        tags = m.get("tags") or []
        if any(t in tokens for t in tags):
            out.append(m)
            continue

    return out


def _score_memory(m: dict[str, Any], user_text: str) -> int:
    """Backward compat: Stage B - rank candidates by type, confidence, tag overlap."""
    score = 0

    typ = str(m.get("type", "")).lower()
    if typ == "system":
        score += 3
    elif typ == "preference":
        score += 2

    conf = str(m.get("confidence", "")).lower()
    if conf == "high":
        score += 2
    elif conf == "medium":
        score += 1

    tags = m.get("tags") or []
    text_lower = (user_text or "").lower()
    score += sum(1 for t in tags if t in text_lower)

    return score


def candidate_memories(
    memories: list[dict[str, Any]], user_text: str
) -> list[dict[str, Any]]:
    """Backward compat wrapper."""
    return _candidate_memories(memories, user_text)


def score_memory(m: dict[str, Any], user_text: str) -> int:
    """Backward compat wrapper."""
    return _score_memory(m, user_text)


def get_relevant_memories(
    user_text: str = "", max_inject: int = 5
) -> list[str]:
    """Return top K relevant memory strings using 3-pass retrieval."""
    # Use the new 3-pass system
    retrieved = retrieve_memories(query=user_text, max_inject=max_inject)

    # Update usage metadata for retrieved memories
    all_memory = load_long_memory()
    now = _now_iso()
    updated = False

    retrieved_ids = {m.get("id") for m in retrieved}

    for m in all_memory:
        if m.get("id") in retrieved_ids:
            m["last_used"] = now
            m["usage_count"] = (m.get("usage_count") or 0) + 1
            updated = True

    if updated:
        save_long_memory(all_memory)

    # Format for output
    formatted: list[str] = []
    for m in retrieved:
        c = (m.get("content") or "").strip()
        if not c:
            continue

        c_lower = c.lower()

        # Normalize output
        if c_lower.startswith("i am using ") or c_lower.startswith("i use "):
            formatted.append(c)
        elif c_lower.startswith("i like "):
            formatted.append(f"User likes {c[7:].strip()}")
        elif c_lower.startswith("i prefer "):
            formatted.append(f"User prefers {c[9:].strip()}")
        elif c_lower.startswith("user likes") or c_lower.startswith("user prefers") or c_lower.startswith("user dislikes"):
            formatted.append(c)
        else:
            formatted.append(c)

    # Dedupe
    seen = set()
    out = []
    for s in formatted:
        key = s.lower()
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def summarize_memories_human(memories: list[str]) -> str | None:
    """Turn formatted memory strings into a short, human-style profile summary."""
    if not memories:
        return None

    likes = []
    prefers = []
    dislikes = []
    system = []
    other = []

    for m in memories:
        t = (m or "").strip()
        if not t:
            continue
        lower = t.lower()
        if lower.startswith("user likes "):
            likes.append(t[len("User likes ") :].strip())
        elif lower.startswith("user prefers "):
            prefers.append(t[len("User prefers ") :].strip())
        elif lower.startswith("user dislikes "):
            dislikes.append(t[len("User dislikes ") :].strip())
        elif lower.startswith("i am using ") or lower.startswith("i use "):
            system.append(t)
        else:
            other.append(t)

    def _join(items: list[str], limit: int = 6) -> str:
        items = [x for x in items if x]
        if not items:
            return ""
        items = items[:limit]
        if len(items) == 1:
            return items[0]
        if len(items) == 2:
            return f"{items[0]} and {items[1]}"
        return ", ".join(items[:-1]) + f", and {items[-1]}"

    def _system_to_you(text: str) -> str:
        t = (text or "").strip().rstrip(".")
        lower = t.lower()
        if lower.startswith("i am using "):
            return "you're using " + t[len("I am using ") :].strip()
        if lower.startswith("i use "):
            return "you use " + t[len("I use ") :].strip()
        return t

    parts = []
    if system:
        parts.append(_system_to_you(system[0]))
    if likes:
        parts.append(f"you like {_join(likes)}")
    if prefers:
        parts.append(f"you prefer {_join(prefers)}")
    if dislikes:
        parts.append(f"you don't like {_join(dislikes)}")

    if parts:
        if len(parts) == 1:
            sentence = f"From what you've told me, {parts[0]}."
        else:
            sentence = "From what you've told me, " + ", and ".join(parts[:-1]) + f", and {parts[-1]}."
    else:
        sentence = "From what you've told me so far, I have a few notes about you."

    if other:
        sentence += " I also remember a couple of other small details."

    sentence += " If anything changed or you want me to remember something new, just tell me."
    return sentence


# ---------- Memory classification (determines what to store) ----------

def is_important_memory(text: str) -> dict[str, Any] | list[dict[str, Any]] | None:
    """Rule-based long-term memory detection. Returns entry or list of entries."""
    text = text.strip()
    lower = text.lower()

    if not text or lower.endswith("?") or lower in {"exit", "quit"}:
        return None

    forbidden = [
        "how smart",
        "how intelligent",
        "what can you do",
        "who are you",
        "your name",
    ]
    if any(p in lower for p in forbidden):
        return None

    if lower.startswith(("what ", "which ", "how ", "explain ", "define ")):
        return None

    # Preferences (positive)
    if lower.startswith("i like "):
        content = f"User likes {text[7:].strip().rstrip('.')}"
        return {"content": content, "type": "preference", "confidence": "high"}

    # Preferences (negative)
    if lower.startswith("i dont like ") or lower.startswith("i don't like "):
        if lower.startswith("i dont like "):
            rest = text[len("i dont like ") :].strip()
        else:
            rest = text[len("i don't like ") :].strip()

        rest_low = rest.lower()
        like_split = None
        idx = rest_low.find(" i like ")
        if idx != -1:
            like_split = rest[idx + len(" i like ") :].strip()
            rest = rest[:idx].strip()

        dislikes = _norm_item_list(rest)
        entries = []
        for item in dislikes:
            entries.append({"content": f"User dislikes {item}", "type": "preference", "confidence": "high"})

        if like_split:
            likes = _norm_item_list(like_split)
            for item in likes:
                entries.append({"content": f"User likes {item}", "type": "preference", "confidence": "high"})

        return entries if entries else None

    if lower.startswith("i prefer "):
        content = f"User prefers {text[9:].strip()}"
        return {"content": content, "type": "preference", "confidence": "high"}

    # System facts
    if lower.startswith(("i am using ", "i use ")):
        return {"content": text, "type": "system", "confidence": "high"}

    # Personal facts
    if lower.startswith("my "):
        return {"content": text, "type": "personal", "confidence": "medium"}

    return None
