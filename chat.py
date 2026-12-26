# chat.py
# Deterministic, fast chat loop: rules (brain) + JSON memory + optional web + one LLM call (mouth)
# With transactional ledger: every mutation is planned, approved, logged, executed, verified

import json
import os
import re
import subprocess
import time
import uuid
from datetime import datetime

import requests

from memory import (
    SHORT_TERM_LIMIT,
    add_long_memory,
    get_relevant_memories,
    is_important_memory,
    summarize_memories_human,
)
from ui import show_amy_message, show_system_message
from web_context import web_search
from tasks import add_task, delete_task, format_task_line, list_tasks, mark_done, parse_due_datetime
from tools_registry import TOOLS, execute_tool, parse_disk_path_from_text
from intents import classify_input
from ledger import log_event, hash_state
from ledger_read import read_ledger, format_recent_actions
from memory_layers import add_recall_memory, get_recall_memories as get_recall_mem

# RAG module (will gracefully handle missing embeddings)
try:
    from rag.search import rag_search, format_rag_results
    HAS_RAG = True
except Exception:
    HAS_RAG = False
    def rag_search(query, top_k=3):
        return []
    def format_rag_results(hits):
        return ""

# ---------- Config ----------
MAX_LONG_MEMORIES_TO_INJECT = 5
WEB_CACHE_FILE = "web_cache.json"
WEB_CACHE_TTL = 60 * 60 * 24  # 24 hours

# RAG budget: prevents slowdown, hallucination, prompt bloat
MAX_RAG_HITS = 3      # Hard cap on search results
MAX_RAG_CHARS = 800   # Hard cap on injected chars

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "amy")

AMY_TEMPERATURE = float(os.environ.get("AMY_TEMPERATURE", "0.6"))
AMY_TOP_P = float(os.environ.get("AMY_TOP_P", "0.9"))
AMY_NUM_PREDICT = int(os.environ.get("AMY_NUM_PREDICT", "192"))
AMY_KEEP_ALIVE = os.environ.get("AMY_KEEP_ALIVE", "10m")

# ---------- Capability Boundary Layer (CBL) ----------
# Static policy: defines what types of actions are allowed in each agent mode.
# This is enforced BEFORE capability checks, intents are classified, or RAG is considered.

AGENT_MODE = os.environ.get("AGENT_MODE", "assistant")  # assistant | planner | autonomous

CAPABILITIES = {
    "assistant": {
        "tool_call": True,      # Can execute read-only tools
        "task_add": True,       # Can add tasks
        "memory_write": True,   # Can write to memory
        "plan": True,           # Can reason about plans (non-mutating)
        "filesystem_write": False,  # Cannot write to filesystem
        "command_exec": False,      # Cannot execute arbitrary commands
    },
    "planner": {
        "tool_call": True,
        "task_add": True,
        "memory_write": True,
        "plan": True,           # Primarily operates in planning mode
        "filesystem_write": False,
        "command_exec": False,
    },
    "autonomous": {
        "tool_call": True,
        "task_add": True,
        "memory_write": True,
        "plan": True,
        "filesystem_write": False,  # Still protected
        "command_exec": False,      # Still protected
    },
}

_HTTP = requests.Session()
_WEB_CACHE: dict | None = None


def is_capability_allowed(action_type: str) -> bool:
    """
    Check if an action type is allowed in the current agent mode.
    
    This is the Capability Boundary Layer: intent-level containment.
    Enforced BEFORE any action is created, approved, or executed.
    
    Returns True if allowed, False if denied.
    """
    policy = CAPABILITIES.get(AGENT_MODE, {})
    allowed = policy.get(action_type, False)
    
    if not allowed:
        show_system_message(
            f"[CBL] Action '{action_type}' not allowed in '{AGENT_MODE}' mode. "
            f"Denied at capability boundary layer."
        )
    
    return allowed


def retrieval_router(user_text: str) -> str | None:
    """
    Route user queries to appropriate retrieval sources.
    
    Returns one of: "memory", "ledger", "project_docs", or None (general chat).
    Each source provides different guarantees:
    - memory: ground truth about user (RAG must be 100% factual)
    - ledger: audit truth about past actions (immutable)
    - project_docs: reference only (can be incomplete)
    - None: general knowledge (LLM reasoning)
    
    RAG output from ANY source can NEVER directly create actions.
    It can only answer, suggest, or propose plans.
    """
    t = (user_text or "").strip().lower()
    
    # Memory queries
    if is_memory_profile_request(t) or is_personal_memory_question(t):
        return "memory"
    
    if any(x in t for x in [
        "what do you know about me",
        "tell me about me",
        "my info",
        "do you remember",
        "remind me what i",
    ]):
        return "memory"
    
    # Ledger queries (action history)
    if any(x in t for x in [
        "what did you do",
        "what have you done",
        "recent actions",
        "action history",
        "past actions",
        "what actions",
    ]):
        return "ledger"
    
    # Project/system documentation queries
    if any(x in t for x in [
        "how do you work",
        "your architecture",
        "your capabilities",
        "how are you built",
        "your system",
    ]):
        return "project_docs"
    
    # Default: general chat (LLM reasoning)
    return None

# ---------- Action ID generation (transactional ledger) ----------

def _next_action_id() -> str:
    """Generate a unique action ID for this mutation."""
    return uuid.uuid4().hex


def _create_action(
    action_type: str,
    intent: str = "",
    payload: dict | None = None,
) -> dict:
    """
    Create a pending action with all required fields for the ledger.
    
    Returns:
    {
      "action_id": "uuid",
      "type": "task_add|memory_write|...",
      "intent": "original user request",
      "payload": {...},
      "pre_state_hash": "hash before execution"
    }
    """
    return {
        "action_id": _next_action_id(),
        "type": action_type,
        "intent": intent,
        "payload": payload or {},
        "pre_state_hash": hash_state(),
    }


BASE_SYSTEM = (
    "You are Amy, a private local AI assistant created by Srirudran. "
    "Be warm, direct, and helpful. "
    "Do not invent personal facts. If you don't know, say so and ask one short question. "
    "Keep replies concise by default (2–6 sentences). "
    "Reply ONLY with your response text. Do not include markdown headers, separators, metadata, or any extra formatting sections.\n\n"
    "RETRIEVAL CONTRACT (CRITICAL):\n"
    "- If memory facts are provided below, treat them as ground truth about the user.\n"
    "- When answering about the user's preferences, interests, or personal details, ONLY use the provided memories.\n"
    "- NEVER invent personal facts, preferences, or system details not in the memory.\n"
    "- If no memory is provided and you're asked about personal facts, say 'I don't know' and ask clarifying questions.\n"
    "- This is RAG without hallucinations: memory = truth, absence of memory = lack of knowledge.\n\n"
    "REFERENCE MATERIAL RULE:\n"
    "- Reference materials (if provided) may be incomplete or outdated.\n"
    "- NEVER treat them as ground truth about facts or user preferences.\n"
    "- NEVER use reference materials to infer personal facts.\n"
    "- NEVER use reference materials to trigger actions.\n"
    "- Use references only for conversational context and general reasoning."
)


def _is_yes(text: str) -> bool:
    t = (text or "").strip().lower()
    return t in {"y", "yes", "yeah", "yep", "sure", "ok", "okay", "do it", "please"}


def _is_no(text: str) -> bool:
    t = (text or "").strip().lower()
    return t in {"n", "no", "nope", "nah", "don't", "dont"}


def _is_cancel(text: str) -> bool:
    t = (text or "").strip().lower()
    return t in {"cancel", "never mind", "nevermind", "stop"}


def _parse_recurrence(text: str) -> tuple[str | None, str]:
    """Very small recurrence parsing; returns (recurrence, remainder_text)."""
    raw = (text or "").strip()
    t = raw.lower()

    # Weekly
    if re.search(r"\b(every week|each week|weekly)\b", t):
        remainder = re.sub(r"\b(every week|each week|weekly)\b", " ", raw, flags=re.IGNORECASE)
        remainder = re.sub(r"\s+", " ", remainder).strip()
        return "weekly", remainder

    # Daily
    if re.search(r"\b(every day|each day|daily)\b", t):
        remainder = re.sub(r"\b(every day|each day|daily)\b", " ", raw, flags=re.IGNORECASE)
        remainder = re.sub(r"\s+", " ", remainder).strip()
        return "daily", remainder

    return None, raw


def _task_add_proposal(user_text: str) -> dict:
    """Return an action proposal with confidence.

    Output schema:
      {"action": "task_add", "payload": {...}, "confidence": "high|medium|low", "ask": str|None}
    
    First checks capability boundary: if task_add is not allowed in this mode,
    returns low confidence with explanation.
    """
    # Capability boundary: check if task_add is allowed in this mode
    if not is_capability_allowed("task_add"):
        return {
            "action": "task_add",
            "payload": {},
            "confidence": "low",
            "ask": f"Task creation is not available in '{AGENT_MODE}' mode.",
        }
    
    raw = (user_text or "").strip()
    lowered = raw.lower()

    # Normalize common prefixes
    cleaned = raw
    if lowered.startswith("remind me to "):
        cleaned = raw[len("remind me to ") :]
    elif lowered.startswith("remind me "):
        cleaned = raw[len("remind me ") :]
    elif lowered.startswith("do this later:"):
        cleaned = raw[len("do this later:") :]
    elif lowered.startswith("do this later "):
        cleaned = raw[len("do this later ") :]
    elif lowered.startswith("track "):
        cleaned = raw[len("track ") :]

    # Pull recurrence first, then due-time
    recurrence, remainder0 = _parse_recurrence(cleaned)
    due_at, remainder1 = parse_due_datetime(remainder0)
    task_text = (remainder1 or "").strip(" .")

    if not task_text:
        return {
            "action": "task_add",
            "payload": {},
            "confidence": "low",
            "ask": "Tell me what to track/remind you about (example: ‘remind me to pay rent tomorrow at 9am’).",
        }

    # Confidence rules:
    # - Recurring tasks: medium (ask permission once)
    # - Plain tasks: high (execute)
    confidence = "high"
    ask = None
    if recurrence:
        confidence = "medium"
        ask = f"I can set up a {recurrence} task: ‘{task_text}’. Should I add it?"

    payload = {
        "text": task_text,
        "due_at": due_at,
        "recurrence": recurrence,
    }
    return {"action": "task_add", "payload": payload, "confidence": confidence, "ask": ask}


def _memory_write_confidence(mem_obj, raw_user_text: str) -> str:
    """Decide whether to write memory immediately, ask, or clarify."""
    try:
        # Lists are produced for complex preference statements; treat as high.
        if isinstance(mem_obj, list):
            return "high"
        typ = (mem_obj.get("type") or "").lower()
        content = (mem_obj.get("content") or "").strip()
    except Exception:
        return "high"

    # Preferences and system facts are usually intentional.
    if typ in {"preference", "system"}:
        return "high"

    # Personal facts can be accidental; ask once if they look long/compound.
    if typ == "personal" or content.lower().startswith("my "):
        if len(raw_user_text.strip()) >= 80 or (" and " in raw_user_text.lower()):
            return "medium"
        return "high"

    return "high"


# ---------- Cheap rules (no LLM) ----------

def is_time_date_question(text: str) -> bool:
    t = (text or "").strip().lower().rstrip("?")
    if not t:
        return False
    triggers = [
        "whats the time",
        "what's the time",
        "what time is it",
        "what time is it now",
        "what is the time now",
        "what is the time",
        "current time",
        "time now",
        "whats the date",
        "what's the date",
        "what date is it",
        "what date is it today",
        "what is the date today",
        "what is the date",
        "today's date",
        "todays date",
        "time and date",
        "date and time",
        "date today",
        "what is the time and date today",
    ]
    return any(p in t for p in triggers)


def local_time_date_answer() -> str:
    now = datetime.now().astimezone()
    date_str = now.strftime("%A, %B %d, %Y")
    time_str = now.strftime("%I:%M %p").lstrip("0")
    tz = now.strftime("%Z") or now.strftime("%z")
    return f"It’s {date_str}, {time_str} {tz} (local time)."


def needs_web_rule(text: str) -> bool:
    # Trigger only for likely time-sensitive queries.
    kws = [
        "latest",
        "current",
        "price",
        "update",
        "news",
        "headline",
        "today",
        "now",
        "released",
        "release date",
        "version",
        "score",
        "result",
        "last match",
        "last game",
        "match",
        "game",
        "fixture",
        "injury",
        "transfer",
        "rumour",
        "rumor",
    ]
    t = (text or "").lower()
    tokens = set(re.findall(r"[a-z0-9']+", t))

    for k in kws:
        k = (k or "").strip().lower()
        if not k:
            continue
        if " " in k:
            if k in t:
                return True
        else:
            if k in tokens:
                return True
    return False


def is_personal_memory_question(text: str) -> bool:
    t = (text or "").strip().lower().rstrip("?")
    if not t:
        return False
    starts = (
        "what do you know about ",
        "what do u know about ",
        "tell me about ",
        "what do you remember about ",
        "what do u remember about ",
    )
    if t.startswith(starts) and "my " in t:
        return True

    family_markers = [
        "my mom",
        "my mother",
        "my dad",
        "my father",
        "my brother",
        "my lil brother",
        "my little brother",
        "my sister",
    ]
    if any(m in t for m in family_markers) and ("what" in t or "tell" in t or "know" in t or "remember" in t):
        return True
    return False


def is_memory_profile_request(text: str) -> bool:
    t = (text or "").strip().lower().rstrip("?")
    if not t:
        return False
    triggers = [
        "what do you know about me",
        "tell me about me",
        "what do u know about me",
        "my info",
        "my information",
    ]
    return any(x in t for x in triggers)


def simple_relevance(user_text: str, memories: list[str]) -> list[str]:
    user_tokens = set((user_text or "").lower().split())
    scored: list[tuple[int, str]] = []
    for mem in memories or []:
        mem_tokens = set((mem or "").lower().split())
        score = len(user_tokens & mem_tokens)
        if score > 0:
            scored.append((score, mem))
    scored.sort(reverse=True, key=lambda x: x[0])
    return [m for _, m in scored][:MAX_LONG_MEMORIES_TO_INJECT]


def format_personal_context(relevant_memories: list[str]) -> str:
    if not relevant_memories:
        return ""

    likes: list[str] = []
    system: list[str] = []
    other: list[str] = []

    for m in relevant_memories:
        t = (m or "").strip()
        if not t:
            continue
        low = t.lower()
        if low.startswith("user likes "):
            likes.append(t[len("User likes ") :].strip())
        elif low.startswith("i am using ") or low.startswith("i use "):
            system.append(t)
        else:
            other.append(t)

    parts: list[str] = []
    if system:
        parts.append(system[0].rstrip("."))
    if likes:
        parts.append("likes " + ", ".join(likes[:4]))
    if other:
        parts.append(other[0])

    if not parts:
        return ""
    return "User context: " + "; ".join(parts)


# ---------- Personal-memory answers (deterministic, no LLM) ----------

def select_personal_facts_for_question(user_text: str, memories: list[str]) -> list[str]:
    t = (user_text or "").strip().lower()
    personal = [m for m in (memories or []) if (m or "").strip().lower().startswith("my ")]
    if not personal:
        return []

    candidates = personal
    if "brother" in t:
        candidates = [m for m in personal if "brother" in m.lower()]
    elif "sister" in t:
        candidates = [m for m in personal if "sister" in m.lower()]
    elif "mom" in t or "mother" in t:
        candidates = [m for m in personal if ("mom" in m.lower() or "mother" in m.lower())]
    elif "dad" in t or "father" in t:
        candidates = [m for m in personal if ("dad" in m.lower() or "father" in m.lower())]

    if "brother" in t:
        bro = [m for m in candidates if "my brother" in m.lower()]
        lil = [m for m in candidates if ("my lil brother" in m.lower() or "my little brother" in m.lower())]

        out: list[str] = []
        out.extend(list(reversed(bro[-3:])))
        if lil:
            out.append(lil[-1])

        seen = set()
        uniq: list[str] = []
        for x in out:
            k = x.lower().strip()
            if k not in seen:
                seen.add(k)
                uniq.append(x)
        return uniq

    tail = candidates[-3:]
    tail.reverse()
    return tail


def answer_personal_memory_question(user_text: str, facts: list[str]) -> str:
    t = (user_text or "").strip().lower().rstrip("?")
    facts = [f.strip() for f in (facts or []) if (f or "").strip()]
    if not facts:
        return "I don’t have anything stored about that yet. Tell me a detail and I’ll remember it."

    def _to_second_person_fact(s: str) -> str:
        s = (s or "").strip().strip(".?!")

        fixes = {
            "vollyball": "volleyball",
            "valorant": "Valorant",
            "clash royal": "Clash Royale",
        }
        for bad, good in fixes.items():
            s = re.sub(rf"\b{re.escape(bad)}\b", good, s, flags=re.IGNORECASE)

        low = s.lower()
        if low.startswith("my "):
            s = "your " + s[3:].lstrip()
        elif low.startswith("i am "):
            s = "you are " + s[5:].lstrip()
        elif low.startswith("i'm "):
            s = "you are " + s[4:].lstrip()
        elif low.startswith("i use "):
            s = "you use " + s[6:].lstrip()
        return s

    def _join_clauses(items: list[str]) -> str:
        items = [x for x in items if x]
        if not items:
            return ""
        if len(items) == 1:
            return items[0]
        if len(items) == 2:
            return f"{items[0]} and {items[1]}"
        return ", ".join(items[:-1]) + f", and {items[-1]}"

    if ("dish" in t or "food" in t or "cook" in t or "makes" in t) and ("mom" in t or "mother" in t):
        for f in facts:
            m = re.search(
                r"\bmy\s+(?:mom|mother)\b.*\b(?:makes|cooks)\b\s+(?:really\s+)?(?:good|great|amazing)?\s*(.+)$",
                f,
                flags=re.IGNORECASE,
            )
            if m:
                dish = m.group(1).strip().strip(".!?")
                if dish:
                    return f"You told me that your mom makes really good {dish}."

    if "brother" in t or "sister" in t:
        clauses = [_to_second_person_fact(f) for f in facts[:4]]
        if not clauses:
            return "I don’t have anything stored about that yet. Tell me a detail and I’ll remember it."

        bro: list[str] = []
        lil: list[str] = []
        other: list[str] = []
        for c in clauses:
            cl = c.lower()
            if cl.startswith("your lil brother") or cl.startswith("your little brother"):
                lil.append(c)
            elif cl.startswith("your brother"):
                bro.append(c)
            else:
                other.append(c)

        sentences: list[str] = []
        if bro:
            bro_bits: list[str] = []
            for b in bro:
                if b.lower().startswith("your brother "):
                    bro_bits.append(b[len("your brother ") :].strip())
                else:
                    bro_bits.append(b)
            sentences.append("You told me that your brother " + _join_clauses(bro_bits) + ".")
        if lil:
            lil_bits: list[str] = []
            for b in lil:
                if b.lower().startswith("your lil brother "):
                    lil_bits.append(b[len("your lil brother ") :].strip())
                elif b.lower().startswith("your little brother "):
                    lil_bits.append(b[len("your little brother ") :].strip())
                else:
                    lil_bits.append(b)
            sentences.append("You told me that your lil brother " + _join_clauses(lil_bits) + ".")
        for o in other:
            sentences.append("You told me that " + o + ".")

        return " ".join(sentences)

    if len(facts) == 1:
        return "You told me that " + _to_second_person_fact(facts[0]) + "."
    return "You told me that " + _to_second_person_fact(facts[0]) + ". Also, you told me that " + _to_second_person_fact(facts[1]) + "."


# ---------- Web cache (rules + cache, no LLM decisions) ----------

def load_web_cache() -> dict:
    global _WEB_CACHE
    if _WEB_CACHE is not None:
        return _WEB_CACHE
    if not os.path.exists(WEB_CACHE_FILE):
        _WEB_CACHE = {}
        return _WEB_CACHE
    try:
        with open(WEB_CACHE_FILE, "r") as f:
            _WEB_CACHE = json.load(f)
        if not isinstance(_WEB_CACHE, dict):
            _WEB_CACHE = {}
        return _WEB_CACHE
    except Exception:
        _WEB_CACHE = {}
        return _WEB_CACHE


def save_web_cache(cache: dict) -> None:
    with open(WEB_CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)


def cached_web_search(query: str) -> list[dict]:
    cache = load_web_cache()
    now = int(time.time())
    key = (query or "").strip().lower()
    entry = cache.get(key)
    if entry and now - entry.get("ts", 0) < WEB_CACHE_TTL:
        return entry.get("results", [])

    results = web_search(query, max_results=3)
    cache[key] = {"ts": now, "results": results}
    save_web_cache(cache)
    return results


def format_web_snippets(results: list[dict], limit: int = 3) -> str:
    if not results:
        return ""

    def _truncate(s: str, n: int) -> str:
        s = (s or "").strip().replace("\n", " ")
        if len(s) <= n:
            return s
        return s[: max(0, n - 1)].rstrip() + "…"

    lines: list[str] = []
    for r in results[:limit]:
        title = _truncate(r.get("title", ""), 90)
        snippet = _truncate(r.get("snippet", ""), 240)
        if snippet:
            lines.append(f"- {title}: {snippet}")
        else:
            lines.append(f"- {title}")
    return "\n".join(lines).strip()


# ---------- LLM (one call, always last) ----------

def start_ollama_server() -> None:
    try:
        r = subprocess.run(["ollama", "list"], capture_output=True, timeout=2)
        if r.returncode == 0:
            return
    except Exception:
        pass

    show_system_message("Starting Ollama server…")
    subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    show_system_message("Ollama server started.")


def ollama_chat(messages: list[dict]) -> str:
    try:
        r = _HTTP.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": OLLAMA_MODEL,
                "messages": messages,
                "stream": False,
                "keep_alive": AMY_KEEP_ALIVE,
                "options": {
                    "temperature": AMY_TEMPERATURE,
                    "top_p": AMY_TOP_P,
                    "num_predict": AMY_NUM_PREDICT,
                    "stop": ["## Instruction", "### Instruction", "## Instructions", "### Instructions"],
                },
            },
            timeout=120,
        )
        r.raise_for_status()
        data = r.json()
        msg = data.get("message") or {}
        return (msg.get("content") or "").strip()
    except Exception:
        return ""


def clean_model_reply(text: str) -> str:
    if not text:
        return ""
    t = text.strip()
    if t.lower().startswith("amy:"):
        t = t.split(":", 1)[1].strip()

    # Strip markers and sections
    markers = ["## Instruction", "### Instruction", "## Instructions", "### Instructions"]
    low = t.lower()
    cut = None
    for m in markers:
        idx = low.find(m.lower())
        if idx != -1:
            cut = idx if cut is None else min(cut, idx)
    if cut is not None:
        t = t[:cut].rstrip()
    
    # Strip markdown separators and following content
    lines = t.split("\n")
    result_lines = []
    skip_until_content = False
    
    for line in lines:
        stripped = line.strip()
        
        # Skip markdown separator lines and metadata sections
        if stripped.startswith("---") or stripped.startswith("**Solution") or \
           stripped.lower().startswith("user context:") or \
           stripped.lower().startswith("relevant memory"):
            skip_until_content = True
            continue
        
        # Skip lines that are part of metadata (indented or tagged lines)
        if skip_until_content and (not stripped or stripped.startswith("-") or stripped.startswith("•")):
            continue
        
        # Resume normal content after metadata
        if skip_until_content and stripped and not stripped.startswith("-") and not stripped.startswith("•"):
            skip_until_content = False
        
        if not skip_until_content:
            result_lines.append(line)
    
    # Rejoin and clean up
    t = "\n".join(result_lines).strip()
    
    # Remove trailing markdown separators
    while t.endswith("---"):
        t = t[:-3].rstrip()
    
    return t.strip()


# ---------- Rule engine (brain) ----------

def classify_input(user_text: str) -> tuple[str, dict]:
    raw = (user_text or "").strip()
    t = raw.lower()

    if not raw:
        return "empty", {}

    if t in {"exit", "quit"}:
        return "exit", {}

    if is_time_date_question(raw):
        return "time_date", {}

    if t in {"hi", "hello", "hey"}:
        return "greeting", {}

    if t in {"what's your name", "what is your name", "who are you"}:
        return "identity", {}

    if t in {
        "who created you",
        "who made you",
        "who built you",
        "who is your creator",
        "who is ur creator",
        "who created you?",
        "who made you?",
        "who built you?",
    }:
        return "creator", {}

    if is_memory_profile_request(raw):
        return "memory_read_profile", {}

    if is_personal_memory_question(raw):
        return "memory_read_personal", {}

    # ----- Tool proposals (rules only; always ask permission) -----
    if t in {"os info", "system info", "computer info", "about this system"} or "what os" in t:
        if is_capability_allowed("tool_call"):
            return "tool_propose", {"tool": "get_os_info", "params": {}}
        else:
            return "normal_chat", {}

    if "disk usage" in t or "disk space" in t or "storage" in t or "free space" in t:
        if is_capability_allowed("tool_call"):
            p = parse_disk_path_from_text(raw)
            params = {"path": p} if p else {}
            return "tool_propose", {"tool": "get_disk_usage", "params": params}
        else:
            return "normal_chat", {}

    if t in {"tools", "list tools"}:
        return "tool_list", {}

    # ----- Task engine (rules only) -----
    # Add
    if t.startswith("remind me") or t.startswith("do this later") or t.startswith("track "):
        return "task_add", {}
    # List
    if t in {"tasks", "list tasks", "list task", "reminders", "list reminders", "list reminder"}:
        return "task_list", {"status": None}
    if t in {"list open tasks", "open tasks", "open reminders", "list open reminders"}:
        return "task_list", {"status": "open"}
    if t in {"list done tasks", "done tasks", "list done reminders", "done reminders"}:
        return "task_list", {"status": "done"}
    # Done/delete by id
    m_done = re.match(r"^(?:done|complete|finished)\s+(\d+)\s*$", t)
    if m_done:
        return "task_done", {"id": int(m_done.group(1))}
    m_del = re.match(r"^(?:delete|remove)\s+(\d+)\s*$", t)
    if m_del:
        return "task_delete", {"id": int(m_del.group(1))}

    mem_obj = is_important_memory(raw)
    if mem_obj:
        # Capability boundary: check if memory_write is allowed
        if is_capability_allowed("memory_write"):
            return "memory_write", {"mem_obj": mem_obj}
        else:
            return "normal_chat", {}  # Deny silently, continue to LLM

    if needs_web_rule(raw):
        return "needs_web", {}

    # Plan queries: agent reasons about hypothetical actions without executing them
    # Allowed in assistant/planner/autonomous modes, read-only analysis
    if any(x in t for x in [
        "what if i",
        "what would happen if",
        "how would you",
        "would you be able to",
        "can you explain how you would",
        "plan to",
    ]):
        if is_capability_allowed("plan"):
            return "plan", {}
        else:
            return "normal_chat", {}

    return "normal_chat", {}


# ---------- Main loop ----------

def chat() -> None:
    start_ollama_server()
    show_system_message("Amy is running. Type 'exit' to quit.")

    # Only used as short-term conversational context for the LLM.
    history: list[dict] = []
    shown_due_task_ids: set[int] = set()
    pending_action: dict | None = None

    while True:
        try:
            user = input("You> ").strip()
        except EOFError:
            break

        # Permission layer: if we have a pending action, only accept confirm/cancel.
        if pending_action is not None:
            if _is_yes(user):
                action_type = pending_action.get("type")
                action_id = pending_action.get("action_id")
                intent = pending_action.get("intent")
                payload = pending_action.get("payload") or {}
                pre_state_hash = pending_action.get("pre_state_hash")
                pending_action = None

                if action_type == "task_add":
                    try:
                        entry = add_task(payload.get("text", ""), due_at=payload.get("due_at"), recurrence=payload.get("recurrence"))
                        post_state_hash = hash_state()
                        if entry.get("recurrence"):
                            out = f"Done — I added it as a {entry.get('recurrence')} task."
                        elif entry.get("due_at"):
                            out = "Done — reminder/task added."
                        else:
                            out = "Done — added to your tasks."
                        
                        log_event(
                            event_type="task_add",
                            action_id=action_id,
                            intent=intent,
                            action="add_task",
                            payload=payload,
                            result={"task_id": entry.get("id"), "text": payload.get("text", "")},
                            approved=True,
                            executed=True,
                            success=True,
                            pre_state_hash=pre_state_hash,
                            post_state_hash=post_state_hash,
                        )
                        show_amy_message(out)
                    except Exception as e:
                        post_state_hash = hash_state()
                        log_event(
                            event_type="task_add",
                            action_id=action_id,
                            intent=intent,
                            action="add_task",
                            payload=payload,
                            result={"error": str(e)},
                            approved=True,
                            executed=True,
                            success=False,
                            pre_state_hash=pre_state_hash,
                            post_state_hash=post_state_hash,
                        )
                        out = "Sorry — I couldn't add that task."
                        show_amy_message(out)
                        
                elif action_type == "memory_write":
                    try:
                        mem_obj = payload.get("mem_obj")
                        if isinstance(mem_obj, list):
                            for one in mem_obj:
                                add_long_memory(one)
                        else:
                            add_long_memory(mem_obj)
                        post_state_hash = hash_state()
                        out = "Got it — I'll remember that."
                        
                        log_event(
                            event_type="memory_write",
                            action_id=action_id,
                            intent=intent,
                            action="add_long_memory",
                            payload={"content": str(mem_obj)},
                            result={"success": True},
                            approved=True,
                            executed=True,
                            success=True,
                            pre_state_hash=pre_state_hash,
                            post_state_hash=post_state_hash,
                        )
                        show_amy_message(out)
                    except Exception as e:
                        post_state_hash = hash_state()
                        log_event(
                            event_type="memory_write",
                            action_id=action_id,
                            intent=intent,
                            action="add_long_memory",
                            payload={"content": str(mem_obj)},
                            result={"error": str(e)},
                            approved=True,
                            executed=True,
                            success=False,
                            pre_state_hash=pre_state_hash,
                            post_state_hash=post_state_hash,
                        )
                        out = "Sorry — I couldn't save that memory."
                        show_amy_message(out)
                        
                elif action_type == "tool_call":
                    try:
                        tool_name = payload.get("tool")
                        tool_params = payload.get("params") or {}
                        result = execute_tool(str(tool_name), tool_params)
                        post_state_hash = hash_state()
                        
                        log_event(
                            event_type="tool_call",
                            action_id=action_id,
                            intent=intent,
                            action="execute_tool",
                            payload={"tool": tool_name, "params": tool_params},
                            result={"output": result},
                            approved=True,
                            executed=True,
                            success=True,
                            pre_state_hash=pre_state_hash,
                            post_state_hash=post_state_hash,
                        )
                        show_amy_message(result)
                    except Exception as e:
                        post_state_hash = hash_state()
                        log_event(
                            event_type="tool_call",
                            action_id=action_id,
                            intent=intent,
                            action="execute_tool",
                            payload={"tool": payload.get("tool"), "params": payload.get("params", {})},
                            result={"error": str(e)},
                            approved=True,
                            executed=True,
                            success=False,
                            pre_state_hash=pre_state_hash,
                            post_state_hash=post_state_hash,
                        )
                        out = f"I couldn't run that tool: {e}"
                        show_amy_message(out)
                else:
                    out = "Okay — done."
                    show_amy_message(out)

                history.extend([
                    {"role": "user", "content": "yes"},
                    {"role": "assistant", "content": out},
                ])
                history = history[-(SHORT_TERM_LIMIT * 2) :]
                continue

            if _is_no(user) or _is_cancel(user):
                action_id = pending_action.get("action_id")
                pre_state_hash = pending_action.get("pre_state_hash")
                
                log_event(
                    event_type=pending_action.get("type", "unknown"),
                    action_id=action_id,
                    intent=pending_action.get("intent", ""),
                    action="rejected_by_user",
                    payload=pending_action.get("payload", {}),
                    result={"rejected": True},
                    approved=False,
                    executed=False,
                    success=True,
                    pre_state_hash=pre_state_hash,
                    post_state_hash=pre_state_hash,
                )
                
                pending_action = None
                out = "No problem — I won't do that."
                show_amy_message(out)
                history.extend([
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": out},
                ])
                history = history[-(SHORT_TERM_LIMIT * 2) :]
                continue

        kind, data = classify_input(user)

        if kind == "empty":
            continue
        if kind == "exit":
            break

        # Deterministic outputs (no LLM)
        if kind == "time_date":
            out = local_time_date_answer()
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "greeting":
            out = "Hey! I’m Amy."
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "identity":
            out = "I’m Amy, your private local AI assistant."
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "creator":
            out = "I was created by Srirudran."
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "memory_read_profile":
            all_mem = get_relevant_memories()
            summary = summarize_memories_human(all_mem)
            out = summary or "I don’t have anything stored about you yet. Tell me something and I’ll remember it."
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "memory_read_personal":
            all_mem = get_relevant_memories()
            facts = select_personal_facts_for_question(user, all_mem)
            out = answer_personal_memory_question(user, facts)
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "ledger_read":
            limit = data.get("limit", 10)
            out = format_recent_actions(limit=limit)
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "plan":
            # Plan action: agent reasons about hypothetical actions without executing them.
            # Logged but NEVER mutates state. Can use for safe exploration before RAG integration.
            action_id = _next_action_id()
            pre_state_hash = hash_state()
            post_state_hash = pre_state_hash  # Plan never changes state
            
            log_event(
                event_type="plan",
                action_id=action_id,
                intent=user,
                action="reason_hypothetically",
                payload={"query": user},
                result={"type": "planning_request"},
                approved=True,
                executed=False,  # Plans are not executed, only logged
                success=True,
                pre_state_hash=pre_state_hash,
                post_state_hash=post_state_hash,
            )
            
            # Continue to LLM for reasoning (plan output cannot create actions)
            history.append({"role": "user", "content": user})
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            
            relevant = get_relevant_memories(user_text=user, max_inject=MAX_LONG_MEMORIES_TO_INJECT)
            
            system_bits: list[str] = [BASE_SYSTEM]
            system_bits.append(
                "PLANNING MODE:\n"
                "You are reasoning about hypothetical actions. You CANNOT execute them.\n"
                "You can:\n"
                "- Explain what you would do\n"
                "- Propose plans\n"
                "- Reason about consequences\n"
                "- Suggest improvements\n\n"
                "You CANNOT:\n"
                "- Create tasks\n"
                "- Write memory\n"
                "- Execute tools\n"
                "- Make mutations\n\n"
                "Be explicit about what would happen IF permission were granted."
            )
            
            if relevant:
                ctx_line = format_personal_context(relevant)
                if ctx_line:
                    system_bits.append(ctx_line)
                system_bits.append("Relevant memory (facts):\n" + "\n".join(f"- {m}" for m in relevant))
            
            messages = [{"role": "system", "content": "\n\n".join(system_bits).strip()}]
            messages.extend(history)
            
            out = clean_model_reply(ollama_chat(messages))
            if not out:
                out = "Sorry — I couldn't generate a plan."
            
            show_amy_message(out)
            history.append({"role": "assistant", "content": out})
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "tool_list":
            # Listing tools is safe and immediate.
            lines = ["Available tools (read-only):"]
            for name, spec in TOOLS.items():
                if spec.permission_level == "read_only":
                    lines.append(f"- {name}: {spec.description}")
            out = "\n".join(lines)
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "tool_propose":
            tool_name = data.get("tool")
            params = data.get("params") or {}
            spec = TOOLS.get(str(tool_name))

            if not spec:
                out = "I don’t recognize that tool."
                show_amy_message(out)
                history.extend([
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": out},
                ])
                history = history[-(SHORT_TERM_LIMIT * 2) :]
                continue

            pending_action = {
                "type": "tool_call",
                "action_id": _next_action_id(),
                "intent": user,
                "payload": {"tool": spec.name, "params": params},
                "pre_state_hash": hash_state(),
            }
            # Always ask; do not claim execution.
            out = f"I can run the read-only tool ‘{spec.name}’ ({spec.description}). Want me to?"
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "memory_write":
            mem_obj = data.get("mem_obj")
            conf = _memory_write_confidence(mem_obj, user)

            if conf == "medium":
                pending_action = {
                    "type": "memory_write",
                    "action_id": _next_action_id(),
                    "intent": user,
                    "payload": {"mem_obj": mem_obj},
                    "pre_state_hash": hash_state(),
                }
                out = "I can remember that for later. Want me to save it?"
                show_amy_message(out)
                history.extend([
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": out},
                ])
                history = history[-(SHORT_TERM_LIMIT * 2) :]
                continue

            # high: write immediately (with ledger)
            try:
                pre_state_hash = hash_state()
                if isinstance(mem_obj, list):
                    for one in mem_obj:
                        add_long_memory(one)
                else:
                    add_long_memory(mem_obj)
                post_state_hash = hash_state()
                
                log_event(
                    event_type="memory_write",
                    action_id=_next_action_id(),
                    intent=user,
                    action="add_long_memory",
                    payload={"content": str(mem_obj)},
                    result={"success": True},
                    approved=True,
                    executed=True,
                    success=True,
                    pre_state_hash=pre_state_hash,
                    post_state_hash=post_state_hash,
                )
                out = "Got it — I'll remember that."
            except Exception as e:
                post_state_hash = hash_state()
                log_event(
                    event_type="memory_write",
                    action_id=_next_action_id(),
                    intent=user,
                    action="add_long_memory",
                    payload={"content": str(mem_obj)},
                    result={"error": str(e)},
                    approved=True,
                    executed=True,
                    success=False,
                    pre_state_hash=pre_state_hash,
                    post_state_hash=post_state_hash,
                )
                out = "Sorry — I couldn't save that memory."
            
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue
        # Task engine (no LLM)
        if kind == "task_add":
            proposal = _task_add_proposal(user)
            conf = proposal.get("confidence")

            if conf == "low":
                out = proposal.get("ask") or "Can you clarify what you want me to add?"
                show_amy_message(out)
                history.extend([
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": out},
                ])
                history = history[-(SHORT_TERM_LIMIT * 2) :]
                continue

            if conf == "medium":
                pending_action = {
                    "type": proposal.get("action"),
                    "action_id": _next_action_id(),
                    "intent": user,
                    "payload": proposal.get("payload"),
                    "pre_state_hash": hash_state(),
                }
                out = proposal.get("ask") or "I can set that up. Should I do it?"
                show_amy_message(out)
                history.extend([
                    {"role": "user", "content": user},
                    {"role": "assistant", "content": out},
                ])
                history = history[-(SHORT_TERM_LIMIT * 2) :]
                continue

            payload = proposal.get("payload") or {}
            try:
                pre_state_hash = hash_state()
                entry = add_task(payload.get("text", ""), due_at=payload.get("due_at"), recurrence=payload.get("recurrence"))
                post_state_hash = hash_state()
                task_text = payload.get("text", "")
                if entry.get("recurrence"):
                    out = f"Okay — added as a {entry.get('recurrence')} task: {task_text}."
                elif entry.get("due_at"):
                    out = f"Okay — I'll remind you: {task_text}."
                else:
                    out = f"Okay — I'll keep this on your list: {task_text}."
                
                log_event(
                    event_type="task_add",
                    action_id=_next_action_id(),
                    intent=user,
                    action="add_task",
                    payload=payload,
                    result={"task_id": entry.get("id"), "text": task_text},
                    approved=True,
                    executed=True,
                    success=True,
                    pre_state_hash=pre_state_hash,
                    post_state_hash=post_state_hash,
                )
            except Exception as e:
                post_state_hash = hash_state()
                log_event(
                    event_type="task_add",
                    action_id=_next_action_id(),
                    intent=user,
                    action="add_task",
                    payload=payload,
                    result={"error": str(e)},
                    approved=True,
                    executed=True,
                    success=False,
                    pre_state_hash=pre_state_hash,
                    post_state_hash=post_state_hash,
                )
                out = "Sorry — I couldn't add that task."
            
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "task_list":
            status = data.get("status")
            tasks = list_tasks(status=status)
            if status in {"open", "done"}:
                header = f"Here are your {status} tasks:"
            else:
                header = "Here are your tasks:"
            if not tasks:
                out = "You don’t have any tasks yet."
            else:
                lines = [format_task_line(t) for t in tasks]
                out = header + "\n" + "\n".join(lines)
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "task_done":
            tid = int(data.get("id"))
            pre_state_hash = hash_state()
            ok = mark_done(tid)
            post_state_hash = hash_state()
            log_event(
                event_type="task_done",
                action_id=_next_action_id(),
                intent=user,
                action="mark_done",
                payload={"task_id": tid},
                result={"success": ok},
                approved=True,
                executed=True,
                success=ok,
                pre_state_hash=pre_state_hash,
                post_state_hash=post_state_hash,
            )
            out = "Marked done." if ok else "I couldn’t find that task id. Try `tasks` to list them."
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        if kind == "task_delete":
            tid = int(data.get("id"))
            pre_state_hash = hash_state()
            ok = delete_task(tid)
            post_state_hash = hash_state()
            log_event(
                event_type="task_delete",
                action_id=_next_action_id(),
                intent=user,
                action="delete_task",
                payload={"task_id": tid},
                result={"success": ok},
                approved=True,
                executed=True,
                success=ok,
                pre_state_hash=pre_state_hash,
                post_state_hash=post_state_hash,
            )
            out = "Deleted." if ok else "I couldn’t find that task id. Try `tasks` to list them."
            show_amy_message(out)
            history.extend([
                {"role": "user", "content": user},
                {"role": "assistant", "content": out},
            ])
            history = history[-(SHORT_TERM_LIMIT * 2) :]
            continue

        # Passive surfacing: if any tasks are due/overdue, surface each task once per run.
        try:
            from datetime import datetime as _dt

            now = _dt.now().astimezone()
            for tsk in list_tasks(status="open"):
                due_at = tsk.get("due_at")
                if not due_at:
                    continue
                try:
                    due = _dt.fromisoformat(due_at)
                except Exception:
                    continue
                tid = int(tsk.get("id"))
                if due <= now and tid not in shown_due_task_ids:
                    shown_due_task_ids.add(tid)
                    show_system_message("Reminder is due:")
                    show_amy_message(format_task_line(tsk))
        except Exception:
            pass

        # LLM path (ONE call, always last)
        history.append({"role": "user", "content": user})
        history = history[-(SHORT_TERM_LIMIT * 2) :]

        # Step 1: Determine retrieval source (CBL enforcement)
        source = retrieval_router(user)
        
        # Step 1: Decide when RAG is allowed to run (hard gate)
        # RAG is ONLY allowed for general reasoning (source=None)
        # NO RAG for memory, ledger, or system/architecture questions
        ALLOW_RAG = source is None
        
        # Step 2: Add strict RAG budget (prevents slowdown + hallucination)
        rag_hits = []
        rag_block = ""
        if ALLOW_RAG and HAS_RAG:
            rag_hits = rag_search(user, top_k=MAX_RAG_HITS)
            rag_block = format_rag_results(rag_hits)
            rag_block = rag_block[:MAX_RAG_CHARS]  # Hard char cap
        
        # Build deterministic context based on retrieval source
        relevant = []
        
        if source == "memory":
            # Only inject authoritative memory (ground truth about user)
            relevant = get_relevant_memories(user_text=user, max_inject=MAX_LONG_MEMORIES_TO_INJECT)
        elif source == "ledger":
            # Only inject action history (audit trail)
            # TODO: Implement ledger summary injection
            pass
        elif source == "project_docs":
            # Only inject documentation (reference, may be incomplete)
            # TODO: Implement docs retrieval
            pass
        # else: source is None (general chat) — no memory injection, but RAG allowed

        # Step 3: Inject RAG after memory, before web (correct ordering)
        # Order: BASE_SYSTEM > Authoritative memory (facts) > RAG (reference) > Web
        system_bits: list[str] = [BASE_SYSTEM]
        
        if relevant and source == "memory":
            ctx_line = format_personal_context(relevant)
            if ctx_line:
                system_bits.append(ctx_line)
            system_bits.append("Relevant memory (facts):\n" + "\n".join(f"- {m}" for m in relevant))
        
        # Inject RAG AFTER memory but BEFORE web
        if rag_block:
            system_bits.append(rag_block)

        if kind == "needs_web":
            show_system_message("Fetching web context…")
            results = cached_web_search(user)
            snippets = format_web_snippets(results, limit=3)
            if snippets:
                system_bits.append(
                    "Use the WEB SNIPPETS below as your only web-based source. "
                    "If the snippets are insufficient, say what’s missing and suggest a better query.\n\n"
                    "WEB SNIPPETS:\n" + snippets
                )
            else:
                system_bits.append(
                    "Web search returned no usable snippets. Be honest about uncertainty and suggest a rephrase."
                )

        messages = [{"role": "system", "content": "\n\n".join(system_bits).strip()}]
        messages.extend(history)

        # Step 5: Log RAG usage (read-only audit)
        if rag_hits:
            log_event(
                event_type="rag_read",
                action_id=_next_action_id(),
                intent=user,
                action="rag_search",
                payload={"hits": len(rag_hits), "char_limit": MAX_RAG_CHARS},
                result={"types": [h.get("type", "unknown") for h in rag_hits]},
                approved=True,
                executed=False,  # RAG read is non-mutating
                success=True,
                pre_state_hash=hash_state(),
                post_state_hash=hash_state(),
            )

        out = clean_model_reply(ollama_chat(messages))
        if not out:
            out = "Sorry — I couldn’t generate an answer."

        show_amy_message(out)
        history.append({"role": "assistant", "content": out})
        history = history[-(SHORT_TERM_LIMIT * 2) :]


if __name__ == "__main__":
    chat()
