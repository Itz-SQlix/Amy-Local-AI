try:
    # Preferred (duckduckgo-search)
    from duckduckgo_search import DDGS  # type: ignore
except Exception:
    # Older/alternate package name
    try:
        from ddgs import DDGS  # type: ignore
    except Exception:
        DDGS = None

def web_search(query, max_results=3):
    if DDGS is None:
        # Dependency not installed; return no results rather than crashing.
        return []
    results = []
    with DDGS() as ddgs:
        for r in ddgs.text(query, max_results=max_results, safesearch="moderate"):
            results.append({
                "title": r.get("title", ""),
                "url": r.get("href", ""),
                "snippet": r.get("body", "")
            })
    return results