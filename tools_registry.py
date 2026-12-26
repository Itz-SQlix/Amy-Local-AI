# tools_registry.py
# Deterministic, permissioned, read-only tools.

from __future__ import annotations

import os
import platform
import re
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    # params_schema is descriptive only; validation happens in normalize_params.
    params_schema: dict[str, str]
    permission_level: str  # read_only | dangerous
    executor: Callable[[dict[str, Any]], str]


def _allowed_roots() -> list[str]:
    """Allowed roots for any path-based tools.

    Default: just the project directory.
    You can extend by setting AMY_ALLOWED_ROOTS to a ':'-separated list.
    """
    roots = [BASE_DIR]
    extra = os.environ.get("AMY_ALLOWED_ROOTS", "").strip()
    if extra:
        for part in extra.split(":"):
            part = part.strip()
            if not part:
                continue
            roots.append(os.path.abspath(os.path.expanduser(part)))
    # de-dupe while preserving order
    out: list[str] = []
    seen = set()
    for r in roots:
        r2 = os.path.abspath(r)
        if r2 not in seen:
            seen.add(r2)
            out.append(r2)
    return out


def _assert_safe_path(path: str) -> str:
    if not path:
        raise ValueError("Missing path")

    expanded = os.path.abspath(os.path.expanduser(path))
    roots = _allowed_roots()

    for root in roots:
        root_abs = os.path.abspath(root)
        # Must be inside root (or equal)
        if expanded == root_abs or expanded.startswith(root_abs + os.sep):
            return expanded

    raise ValueError(
        "Path is outside allowed roots. "
        "Set AMY_ALLOWED_ROOTS to allow more locations (colon-separated)."
    )


def tool_get_os_info(_: dict[str, Any]) -> str:
    now = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z")
    try:
        uname = os.uname()
        kernel = f"{uname.sysname} {uname.release}"
        node = uname.nodename
    except Exception:
        kernel = platform.platform()
        node = platform.node() or "(unknown)"

    py = platform.python_version()
    machine = platform.machine() or "(unknown)"
    cwd = os.getcwd()

    return (
        f"Host: {node}\n"
        f"OS: {platform.system()} {platform.release()}\n"
        f"Kernel: {kernel}\n"
        f"Arch: {machine}\n"
        f"Python: {py}\n"
        f"CWD: {cwd}\n"
        f"Time: {now}"
    )


def tool_get_disk_usage(params: dict[str, Any]) -> str:
    path = str(params.get("path") or BASE_DIR)
    safe = _assert_safe_path(path)

    usage = shutil.disk_usage(safe)

    def _gb(n: int) -> str:
        return f"{n / (1024**3):.2f} GB"

    total = usage.total
    used = usage.used
    free = usage.free
    pct = (used / total * 100.0) if total else 0.0

    return (
        f"Disk usage for: {safe}\n"
        f"Total: {_gb(total)}\n"
        f"Used:  {_gb(used)} ({pct:.1f}%)\n"
        f"Free:  {_gb(free)}"
    )


def tool_read_file_head(params: dict[str, Any]) -> str:
    path = str(params.get("path") or "")
    if not path:
        raise ValueError("Missing path parameter")

    safe = _assert_safe_path(path)

    if not os.path.isfile(safe):
        raise ValueError(f"Not a file: {safe}")

    lines = int(params.get("lines", 20))
    if lines < 1 or lines > 200:
        lines = 20

    try:
        with open(safe, "r", encoding="utf-8", errors="replace") as f:
            content = "".join(f.readline() for _ in range(lines))
        return content or "(file is empty)"
    except Exception as e:
        raise ValueError(f"Cannot read file: {e}")


def tool_search_files(params: dict[str, Any]) -> str:
    pattern = str(params.get("pattern") or "").strip()
    if not pattern:
        raise ValueError("Missing search pattern")

    root = str(params.get("root") or BASE_DIR)
    safe_root = _assert_safe_path(root)

    if not os.path.isdir(safe_root):
        raise ValueError(f"Not a directory: {safe_root}")

    matches: list[str] = []
    try:
        for dirpath, dirnames, filenames in os.walk(safe_root):
            for fname in filenames:
                if pattern.lower() in fname.lower():
                    full = os.path.join(dirpath, fname)
                    matches.append(os.path.relpath(full, safe_root))
            if len(matches) > 100:
                break
    except Exception as e:
        raise ValueError(f"Search failed: {e}")

    if not matches:
        return f"No files matching '{pattern}' found in {safe_root}"

    return "\n".join(matches[:50])


def tool_cpu_mem_usage(params: dict[str, Any]) -> str:
    try:
        import psutil

        cpu_pct = psutil.cpu_percent(interval=0.5)
        mem = psutil.virtual_memory()
        uptime = datetime.now() - datetime.fromtimestamp(time.time() - time.monotonic())

        return (
            f"CPU usage: {cpu_pct:.1f}%\n"
            f"Memory: {mem.percent:.1f}% ({mem.used // (1024**3)} GB / {mem.total // (1024**3)} GB)\n"
            f"Uptime: {str(uptime).split('.')[0]}"
        )
    except ImportError:
        # Fallback for systems without psutil
        try:
            import os

            if os.path.exists("/proc/cpuinfo"):
                with open("/proc/stat") as f:
                    return "CPU/Memory info available via psutil (install: pip install psutil)"
        except Exception:
            pass

        return "CPU/Memory info unavailable (try: pip install psutil)"


def tool_list_processes(params: dict[str, Any]) -> str:
    try:
        import psutil

        top_n = int(params.get("count", 10))
        if top_n < 1 or top_n > 50:
            top_n = 10

        procs = []
        for p in psutil.process_iter(["pid", "name", "memory_percent"]):
            try:
                mem = p.info.get("memory_percent", 0) or 0
                procs.append((p.info["pid"], p.info["name"], mem))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        procs.sort(key=lambda x: x[2], reverse=True)
        lines = [f"Top {top_n} processes by memory:"]
        for pid, name, mem in procs[:top_n]:
            lines.append(f"{pid:6d} {name:30s} {mem:6.2f}%")
        return "\n".join(lines)
    except ImportError:
        return "Process info available via psutil (install: pip install psutil)"
    except Exception as e:
        raise ValueError(f"Cannot list processes: {e}")


TOOLS: dict[str, ToolSpec] = {
    "get_os_info": ToolSpec(
        name="get_os_info",
        description="Show basic OS/system information (read-only).",
        params_schema={},
        permission_level="read_only",
        executor=tool_get_os_info,
    ),
    "get_disk_usage": ToolSpec(
        name="get_disk_usage",
        description="Show disk usage for an allowed path (read-only).",
        params_schema={"path": "Optional. Defaults to project directory."},
        permission_level="read_only",
        executor=tool_get_disk_usage,
    ),
    "read_file_head": ToolSpec(
        name="read_file_head",
        description="Read first N lines of a text file (read-only).",
        params_schema={"path": "File path (required).", "lines": "Number of lines (1-200, default 20)."},
        permission_level="read_only",
        executor=tool_read_file_head,
    ),
    "search_files": ToolSpec(
        name="search_files",
        description="Find files by substring match (read-only, no recursion limit).",
        params_schema={"pattern": "Filename substring to search (required).", "root": "Search root (default project dir)."},
        permission_level="read_only",
        executor=tool_search_files,
    ),
    "cpu_mem_usage": ToolSpec(
        name="cpu_mem_usage",
        description="Show CPU usage, memory usage, and uptime (read-only).",
        params_schema={},
        permission_level="read_only",
        executor=tool_cpu_mem_usage,
    ),
    "list_processes": ToolSpec(
        name="list_processes",
        description="Show top N processes by memory usage (read-only).",
        params_schema={"count": "Number of processes (1-50, default 10)."},
        permission_level="read_only",
        executor=tool_list_processes,
    ),
}


def normalize_params(tool_name: str, raw_params: dict[str, Any] | None) -> dict[str, Any]:
    """Strict param normalization per tool (deterministic)."""
    raw_params = raw_params or {}

    if tool_name == "get_os_info":
        return {}

    if tool_name == "get_disk_usage":
        out: dict[str, Any] = {}
        if "path" in raw_params and raw_params["path"] is not None:
            p = str(raw_params["path"]).strip()
            if p:
                out["path"] = p
        return out

    if tool_name == "read_file_head":
        out = {}
        if "path" in raw_params:
            p = str(raw_params["path"]).strip()
            if p:
                out["path"] = p
        if "lines" in raw_params:
            try:
                out["lines"] = int(raw_params["lines"])
            except (ValueError, TypeError):
                pass
        return out

    if tool_name == "search_files":
        out = {}
        if "pattern" in raw_params:
            p = str(raw_params["pattern"]).strip()
            if p:
                out["pattern"] = p
        if "root" in raw_params:
            r = str(raw_params["root"]).strip()
            if r:
                out["root"] = r
        return out

    if tool_name in {"cpu_mem_usage", "list_processes"}:
        out = {}
        if tool_name == "list_processes" and "count" in raw_params:
            try:
                out["count"] = int(raw_params["count"])
            except (ValueError, TypeError):
                pass
        return out

    return {}


def execute_tool(tool_name: str, params: dict[str, Any] | None = None) -> str:
    spec = TOOLS.get(tool_name)
    if not spec:
        raise ValueError("Unknown tool")

    normalized = normalize_params(tool_name, params)
    return spec.executor(normalized)


def parse_disk_path_from_text(text: str) -> str | None:
    """Extract a path after simple markers: 'for X', 'in X', 'at X'."""
    t = (text or "").strip()
    m = re.search(r"\b(?:for|in|at)\s+([^\n]+)$", t, flags=re.IGNORECASE)
    if not m:
        return None
    p = m.group(1).strip().strip('"\'')
    return p or None
