# chat_fast.py
import subprocess, time, json, os
from datetime import datetime
import re
import requests
from web_context import web_search
from memory import SHORT_TERM_LIMIT, add_long_memory, is_important_memory, get_relevant_memories, summarize_memories_human
from ui import show_user_message, show_amy_message, show_system_message

# ---------- Config ----------
MAX_LONG_MEMORIES_TO_INJECT = 5   # keep prompt small
WEB_CACHE_FILE = "web_cache.json" # simple cache
WEB_CACHE_TTL = 60 * 60 * 24      # 24 hours

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "amy")

# Style controls (tweak via env vars)
AMY_TEMPERATURE = float(os.environ.get("AMY_TEMPERATURE", "0.6"))
AMY_TOP_P = float(os.environ.get("AMY_TOP_P", "0.9"))
AMY_NUM_PREDICT = int(os.environ.get("AMY_NUM_PREDICT", "192"))
AMY_KEEP_ALIVE = os.environ.get("AMY_KEEP_ALIVE", "10m")

_HTTP = requests.Session()
_WEB_CACHE = None

BASE_SYSTEM = (
    "You are Amy, a private local AI assistant created by Srirudran. "
    "You are talking to the user (a human). "
    "Be warm, natural, and helpful. Answer directly. "
    "Do not invent facts. If unsure, say so and ask one short question. "
    "If asked who you are: say 'I'm Amy, your private local AI assistant.' "
    "If asked who created you: say 'I was created by Srirudran.' "
    "Keep replies concise by default (2–6 sentences)."
)


def is_info_request(text: str) -> bool:
    t = (text or "").strip().lower()
    return t.startswith(("what is ", "what are ", "how do ", "how does ", "explain ", "define ", "why "))


def is_shorten_request(text: str) -> bool:
    t = (text or "").strip().lower()
    return any(p in t for p in ["shorter", "make it shorter", "more concise", "summarize", "tl;dr"])


def looks_offtrack(reply: str) -> bool:
    low = (reply or "").lower()
    bad_markers = [
        "in this puzzle",
        "imagine a system",
        "let's assume",
        "each student",
        "secret code",
    ]
    return any(m in low for m in bad_markers)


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
        "time and date today",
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


# ---------- Helpers ----------
def start_ollama_server():
    try:
        r = subprocess.run(["ollama", "list"], capture_output=True, timeout=2)
        if r.returncode == 0:
            show_system_message("Ollama server already running.")
            return
    except Exception:
        pass
    show_system_message("Starting Ollama server…")
    subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    show_system_message("Ollama server started.")


def ollama_chat(messages) -> str:
    """Fast path: call local Ollama /api/chat (role-based) instead of spawning a subprocess."""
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
                    "stop": [
                        "## Instruction",
                        "### Instruction",
                        "## Instructions",
                        "### Instructions",
                    ],
                },
            },
            timeout=120,
        )
        r.raise_for_status()
        data = r.json()
        msg = data.get("message") or {}
        out = (msg.get("content") or "").strip()
        return out
    except Exception:
        return ""


def clean_model_reply(text: str) -> str:
    """Remove occasional meta/instruction spill and normalize formatting."""
    if not text:
        return ""
    t = text.strip()

    # Strip a leading speaker tag if it appears.
    if t.lower().startswith("amy:"):
        t = t.split(":", 1)[1].strip()

    # Truncate at common instruction-spill markers.
    markers = [
        "## Instruction",
        "### Instruction",
        "## Instructions",
        "### Instructions",
        "Who made me?",
        "Who created me?",
        "Who made you?",
        "Who created you?",
    ]
    low = t.lower()
    cut = None
    for m in markers:
        idx = low.find(m.lower())
        if idx != -1:
            cut = idx if cut is None else min(cut, idx)
    if cut is not None:
        t = t[:cut].rstrip()

    return t.strip()


def format_personal_context(relevant_memories) -> str:
    """Turn relevant memory strings into a compact, human-readable context line."""
    if not relevant_memories:
        return ""
    # Keep it short and non-listy.
    likes = []
    system = []
    other = []
    for m in relevant_memories:
        t = (m or "").strip()
        if not t:
            continue
        low = t.lower()
        if low.startswith("user likes "):
            likes.append(t[len("User likes "):].strip())
        elif low.startswith("i am using ") or low.startswith("i use "):
            system.append(t)
        else:
            other.append(t)

    parts = []
    if system:
        parts.append(system[0].rstrip("."))
    if likes:
        parts.append("likes " + ", ".join(likes[:4]))
    if other:
        parts.append(other[0])

    if not parts:
        return ""
    return "User context: " + "; ".join(parts)


def needs_web_rule(text: str) -> bool:
    # Heuristic trigger for queries that are likely time-sensitive.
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
        # sports / live-result-ish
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
    # Token match for short keywords so we don't trigger on substrings
    # e.g. "know" contains "now".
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
    # Questions that should be answered from the user's stored personal facts,
    # not from the public web.
    starts = (
        "what do you know about ",
        "what do u know about ",
        "tell me about ",
        "what do you remember about ",
        "what do u remember about ",
    )
    if t.startswith(starts) and "my " in t:
        return True

    # Common family terms.
    family_markers = ["my mom", "my mother", "my dad", "my father", "my brother", "my lil brother", "my little brother", "my sister"]
    if any(m in t for m in family_markers) and ("what" in t or "tell" in t or "know" in t or "remember" in t):
        return True
    return False


def select_personal_facts_for_question(user_text: str, memories):
    """Pick relevant personal facts ("my …") for questions about user's life."""
    t = (user_text or "").strip().lower()
    personal = [m for m in (memories or []) if (m or "").strip().lower().startswith("my ")]
    if not personal:
        return []

    # Subject filter to avoid mixing unrelated facts (e.g., brother question returning mom fact).
    candidates = personal
    if "brother" in t:
        candidates = [m for m in personal if "brother" in m.lower()]
    elif "sister" in t:
        candidates = [m for m in personal if "sister" in m.lower()]
    elif "mom" in t or "mother" in t:
        candidates = [m for m in personal if ("mom" in m.lower() or "mother" in m.lower())]
    elif "dad" in t or "father" in t:
        candidates = [m for m in personal if ("dad" in m.lower() or "father" in m.lower())]

    # Prefer recency within the subject bucket (new facts should show up immediately).
    # Special-case "brother" to include both "my brother" and "my lil/little brother" facts.
    if "brother" in t:
        bro = [m for m in candidates if "my brother" in m.lower()]
        lil = [m for m in candidates if ("my lil brother" in m.lower() or "my little brother" in m.lower())]

        out = []
        out.extend(list(reversed(bro[-3:])))  # newest first
        # Ensure we still mention the lil-brother fact even if it's older.
        if lil:
            out.append(lil[-1])
        # De-dupe while preserving order
        seen = set()
        uniq = []
        for x in out:
            k = x.lower().strip()
            if k not in seen:
                seen.add(k)
                uniq.append(x)
        return uniq

    tail = candidates[-3:]
    tail.reverse()
    return tail


def answer_personal_memory_question(user_text: str, facts) -> str:
    t = (user_text or "").strip().lower().rstrip("?")
    facts = [f.strip() for f in (facts or []) if (f or "").strip()]
    if not facts:
        return "I don’t have anything stored about that yet. Tell me a detail and I’ll remember it."

    def _to_second_person_fact(s: str) -> str:
        """Convert stored personal fact phrasing into a natural second-person clause."""
        s = (s or "").strip().strip(".?!")
        low0 = s.lower()

        # Tiny normalizations for common typos / proper names.
        fixes = {
            "vollyball": "volleyball",
            "valorant": "Valorant",
            "clash royal": "Clash Royale",
        }
        for bad, good in fixes.items():
            s = re.sub(rf"\b{re.escape(bad)}\b", good, s, flags=re.IGNORECASE)

        low = s.lower()
        if low.startswith("my "):
            # "my X" -> "your X"
            s = "your " + s[3:].lstrip()
        elif low.startswith("i am "):
            s = "you are " + s[5:].lstrip()
        elif low.startswith("i'm "):
            s = "you are " + s[4:].lstrip()
        elif low.startswith("i use "):
            s = "you use " + s[6:].lstrip()
        return s

    def _join_clauses(items):
        items = [x for x in items if x]
        if not items:
            return ""
        if len(items) == 1:
            return items[0]
        if len(items) == 2:
            return f"{items[0]} and {items[1]}"
        return ", ".join(items[:-1]) + f", and {items[-1]}"

    # Dish/food questions about mom: extract the dish name from stored fact.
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

    # Brother/sister questions: answer directly with the most relevant fact.
    if "brother" in t or "sister" in t:
        clauses = [_to_second_person_fact(f) for f in facts[:4]]
        if not clauses:
            return "I don’t have anything stored about that yet. Tell me a detail and I’ll remember it."

        # Group clauses so we can produce smoother English.
        bro = []
        lil = []
        other = []
        for c in clauses:
            cl = c.lower()
            if cl.startswith("your lil brother") or cl.startswith("your little brother"):
                lil.append(c)
            elif cl.startswith("your brother"):
                bro.append(c)
            else:
                other.append(c)

        sentences = []
        if bro:
            # Convert "your brother X" -> just "X" so we don't repeat.
            bro_bits = []
            for b in bro:
                if b.lower().startswith("your brother "):
                    bro_bits.append(b[len("your brother "):].strip())
                else:
                    bro_bits.append(b)
            sentences.append("You told me that your brother " + _join_clauses(bro_bits) + ".")
        if lil:
            lil_bits = []
            for b in lil:
                if b.lower().startswith("your lil brother "):
                    lil_bits.append(b[len("your lil brother "):].strip())
                elif b.lower().startswith("your little brother "):
                    lil_bits.append(b[len("your little brother "):].strip())
                else:
                    lil_bits.append(b)
            sentences.append("You told me that your lil brother " + _join_clauses(lil_bits) + ".")
        for o in other:
            sentences.append("You told me that " + o + ".")

        return " ".join(sentences)

    # Generic: return 1–2 short facts, no bullet dump.
    if len(facts) == 1:
        return "You told me that " + _to_second_person_fact(facts[0]) + "."
    return "You told me that " + _to_second_person_fact(facts[0]) + ". Also, you told me that " + _to_second_person_fact(facts[1]) + "."


def _truncate(s: str, n: int) -> str:
    s = (s or "").strip().replace("\n", " ")
    if len(s) <= n:
        return s
    return s[: max(0, n - 1)].rstrip() + "…"


def format_web_results(results, limit: int = 3) -> str:
    if not results:
        return ""
    lines = []
    for r in results[:limit]:
        title = _truncate(r.get("title", ""), 90)
        url = r.get("url", "")
        snippet = _truncate(r.get("snippet", ""), 220)
        if url:
            lines.append(f"- {title} ({url})\n  {snippet}")
        else:
            lines.append(f"- {title}\n  {snippet}")
    return "\n".join(lines).strip()


def format_web_results_no_links(results, limit: int = 3) -> str:
    """Compact web context without URLs (for Gemini-style summaries)."""
    if not results:
        return ""
    lines = []
    for r in results[:limit]:
        title = _truncate(r.get("title", ""), 90)
        snippet = _truncate(r.get("snippet", ""), 240)
        if snippet:
            lines.append(f"- {title}: {snippet}")
        else:
            lines.append(f"- {title}")
    return "\n".join(lines).strip()


def simple_relevance(user_text: str, memories):
    """Return top K relevant memory strings by token overlap (very cheap)."""
    user_tokens = set(user_text.lower().split())
    scored = []
    for m in memories:
        m_tokens = set(m.lower().split())
        score = len(user_tokens & m_tokens)
        if score > 0:
            scored.append((score, m))
    scored.sort(reverse=True)
    return [m for s, m in scored][:MAX_LONG_MEMORIES_TO_INJECT]


# Simple web cache to avoid repeated searches
def load_web_cache():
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


def save_web_cache(cache):
    with open(WEB_CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)


def cached_web_search(query):
    cache = load_web_cache()
    now = int(time.time())
    key = query.strip().lower()
    entry = cache.get(key)
    if entry and now - entry.get("ts", 0) < WEB_CACHE_TTL:
        return entry["results"]
    results = web_search(query, max_results=3)  # your existing function
    cache[key] = {"ts": now, "results": results}
    save_web_cache(cache)
    return results


# ---------- Chat loop (single-LLM call strategy) ----------
def chat():
    start_ollama_server()
    show_system_message("Amy is running. Type 'exit' to quit.")
    history = []  # role-based chat history: [{role, content}, ...]


    while True:
        try:
            user = input("You> ").strip()
        except EOFError:
            break
        if not user:
            continue

        if user.lower() in ["exit", "quit"]:
            break

        # Deterministic time/date (avoid web/LLM placeholders)
        if is_time_date_question(user):
            out = local_time_date_answer()
            show_amy_message(out)
            history.append({"role": "user", "content": user})
            history.append({"role": "assistant", "content": out})
            history = history[-(SHORT_TERM_LIMIT * 2):]
            continue

        # FAST responses (no LLM)
        lower = user.lower()
        if lower in ["hi", "hello", "hey"]:
            out = "Hey! I'm Amy."
            show_amy_message(out)
            history.append({"role": "user", "content": user})
            history.append({"role": "assistant", "content": out})
            continue
        if lower in ["what's your name", "what is your name", "who are you"]:
            out = "My name is Amy."
            show_amy_message(out)
            history.append({"role": "user", "content": user})
            history.append({"role": "assistant", "content": out})
            continue

        # Origin / creator (no LLM)
        if lower in [
            "who created you",
            "who made you",
            "who built you",
            "who is your creator",
            "who is ur creator",
            "who created you?",
            "who made you?",
            "who built you?",
        ]:
            out = "I was created by Srirudran. How can I help you today?"
            show_amy_message(out)
            history.append({"role": "user", "content": user})
            history.append({"role": "assistant", "content": out})
            continue

        # MEMORY RECALL (deterministic, no LLM)
        recall_triggers = [
            "what do you know about me",
            "tell me about me",
            "what do u know about me",
            "my info",
            "my information",
        ]
        if any(t in lower.rstrip("?") for t in recall_triggers):
            all_mem = get_relevant_memories()
            summary = summarize_memories_human(all_mem)
            if summary:
                show_amy_message(summary)
                history.append({"role": "user", "content": user})
                history.append({"role": "assistant", "content": summary})
            else:
                out = "I don't have any stored information about you yet. Tell me something and I'll remember it."
                show_amy_message(out)
                history.append({"role": "user", "content": user})
                history.append({"role": "assistant", "content": out})
            continue

        # Personal-memory questions (about family/personal facts): answer from stored memories, not the web.
        if is_personal_memory_question(user):
            all_mem = get_relevant_memories()
            facts = select_personal_facts_for_question(user, all_mem)
            out = answer_personal_memory_question(user, facts)
            show_amy_message(out)
            history.append({"role": "user", "content": user})
            history.append({"role": "assistant", "content": out})
            history = history[-(SHORT_TERM_LIMIT * 2):]
            continue

        # add user message to rolling history
        history.append({"role": "user", "content": user})
        # keep history bounded (SHORT_TERM_LIMIT is small; treat as turns)
        history = history[-(SHORT_TERM_LIMIT * 2):]

        # attempt to write long-term memory (rules only)
        mem_obj = is_important_memory(user)
        if mem_obj:
            if isinstance(mem_obj, list):
                for one in mem_obj:
                    add_long_memory(one)
            else:
                add_long_memory(mem_obj)
            show_system_message("Saved to long-term memory.")

            # If the user shared a personal or system fact, reply instantly (faster + avoids model drift).
            if not isinstance(mem_obj, list):
                typ = (mem_obj.get("type") or "").lower()
                content = (mem_obj.get("content") or "").strip()
                if typ in {"personal", "system"} or content.lower().startswith("my "):
                    out = "Got it — I’ll remember that."
                    show_amy_message(out)
                    history.append({"role": "assistant", "content": out})
                    history = history[-(SHORT_TERM_LIMIT * 2):]
                    continue

            # If the user just shared a simple preference, respond instantly (more human + faster).
            lower = user.lower().strip()
            if lower.startswith("i like "):
                thing = user[7:].strip().rstrip(".")
                out = f"Got it — I’ll remember you like {thing}. What do you like most about it?"
                show_amy_message(out)
                history.append({"role": "assistant", "content": out})
                history = history[-(SHORT_TERM_LIMIT * 2):]
                continue
            if lower.startswith("i prefer "):
                thing = user[9:].strip().rstrip(".")
                out = f"Noted — I’ll remember you prefer {thing}. What made you prefer that?"
                show_amy_message(out)
                history.append({"role": "assistant", "content": out})
                history = history[-(SHORT_TERM_LIMIT * 2):]
                continue

        # decide whether to use web (rule-only)
        web_context = ""
        if needs_web_rule(user) and not is_personal_memory_question(user):
            show_system_message("Fetching web context…")
            results = cached_web_search(user)

            # Gemini-style web: summarize the fetched snippets (no links).
            web_context = format_web_results_no_links(results, limit=3)
            if not web_context:
                out = "I couldn’t fetch any web results right now. Try rephrasing the query or ask again in a moment."
                show_amy_message(out)
                history.append({"role": "assistant", "content": out})
                history = history[-(SHORT_TERM_LIMIT * 2):]
                continue

            web_prompt = (
                "You are Amy. Summarize the following web search snippets into 3-6 concise bullets. "
                "ONLY use the provided snippets; if the snippets don't contain the answer, say so. "
                "Do NOT include links. Do NOT claim you checked live sources.\n\n"
                f"User question: {user}\n\n"
                f"Web snippets:\n{web_context}\n"
            )
            out = clean_model_reply(ollama_chat([{ "role": "system", "content": BASE_SYSTEM }, {"role": "user", "content": web_prompt}]))
            if not out:
                # Fallback: show the snippets (still no links)
                out = "Here’s what I found on the web:\n" + web_context
            show_amy_message(out)
            history.append({"role": "assistant", "content": out})
            history = history[-(SHORT_TERM_LIMIT * 2):]
            continue

        # fetch relevant long-term memories (small set)
        all_long = get_relevant_memories()
        relevant = simple_relevance(user, all_long)

        # build a minimal prompt (ONE LLM call)
        memory_block = ""
        if relevant:
            memory_block = "Relevant memory:\n" + "\n".join(f"- {m}" for m in relevant) + "\n"

        web_block = ""
        if web_context:
            web_block = "[WEB CONTEXT]\n" + web_context + "\n[END WEB CONTEXT]\n"

        # Build system context for this turn (keep it short)
        system_bits = []
        if relevant:
            ctx_line = format_personal_context(relevant)
            if ctx_line:
                system_bits.append(ctx_line)
        if web_context:
            system_bits.append("Web context (may be outdated; verify if unsure):\n" + web_context)
        system_ctx = "\n\n".join(system_bits).strip()

        # Add intent hints to keep small models on track.
        intent_bits = []
        if is_info_request(user):
            intent_bits.append("Intent: This is an informational question. Answer directly. Do NOT treat it as a preference or memory.")
        if is_shorten_request(user):
            intent_bits.append("Intent: Rewrite your previous reply to be shorter, keeping the same meaning.")
        intent_ctx = "\n".join(intent_bits).strip()

        messages = []
        # Always include a small base system instruction; add memory/web context if present.
        combined = "\n\n".join([x for x in [BASE_SYSTEM, intent_ctx, system_ctx] if x]).strip()
        if combined:
            messages.append({"role": "system", "content": combined})
        else:
            messages.append({"role": "system", "content": BASE_SYSTEM})
        messages.extend(history)

        # single LLM call (fast HTTP path)
        out = ollama_chat(messages)
        out = clean_model_reply(out)
        if not out:
            out = "Sorry, I couldn't generate an answer."
        show_amy_message(out)
        history.append({"role": "assistant", "content": out})
        history = history[-(SHORT_TERM_LIMIT * 2):]


if __name__ == "__main__":
    chat()