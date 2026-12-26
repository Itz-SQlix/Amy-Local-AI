#!/usr/bin/env python3
"""
Migrate long_memory.json to new format with full metadata.
This handles old, partial, and new format entries seamlessly.
"""

import json
import os
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LONG_MEMORY_FILE = os.path.join(BASE_DIR, "long_memory.json")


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

    if any(x in text for x in ["food", "cook", "makes", "recipe", "eat", "dish", "biryani", "pizza", "pasta"]):
        tags.append("food")

    if "like" in text:
        tags.append("preference")
    if "prefer" in text:
        tags.append("preference")
    if "dislike" in text:
        tags.append("preference")

    return list(dict.fromkeys(tags))


def _extract_entities(content: str) -> list[str]:
    """Extract named entities from content."""
    entities: list[str] = []
    text = (content or "").lower()

    sports_entities = [
        "football", "soccer", "cricket", "basketball", "tennis", "volleyball",
        "vollyball", "gym", "workout", "exercise", "chess", "valorant", "clash royal"
    ]
    for entity in sports_entities:
        if entity in text:
            entities.append(entity)

    food_entities = [
        "biryani", "pizza", "pasta", "food", "cooking", "recipe", "chicken", "monster"
    ]
    for entity in food_entities:
        if entity in text:
            entities.append(entity)

    tech_entities = [
        "python", "rust", "typescript", "javascript", "go",
        "linux", "arch", "ubuntu", "windows", "macos", "ollama", "dark mode"
    ]
    for entity in tech_entities:
        if entity in text:
            entities.append(entity)

    music_entities = ["weeknd", "music", "song", "artist"]
    for entity in music_entities:
        if entity in text:
            entities.append(entity)

    team_entities = ["barca", "barcelona", "arsenal", "real madrid", "manchester united"]
    for entity in team_entities:
        if entity in text:
            entities.append(entity)

    return list(dict.fromkeys(entities))


def migrate():
    """Migrate memory to new format."""
    if not os.path.exists(LONG_MEMORY_FILE):
        print("No memory file found.")
        return

    with open(LONG_MEMORY_FILE, "r") as f:
        old_data = json.load(f)

    if not isinstance(old_data, list):
        print("Invalid memory format.")
        return

    # Track IDs we've seen to avoid duplicates
    seen_contents = set()
    migrated: list[dict] = []
    next_id = 1

    for entry in old_data:
        if not isinstance(entry, dict):
            continue

        content = (entry.get("content") or "").strip()
        if not content:
            continue

        # Deduplicate by content
        content_canon = " ".join(content.lower().split())
        if content_canon in seen_contents:
            continue
        seen_contents.add(content_canon)

        # Extract fields
        mem_type = entry.get("type", "general").lower()
        confidence = entry.get("confidence", "medium")
        source = entry.get("source", "explicit")
        created_at = entry.get("created_at")

        # Generate missing fields
        if not created_at:
            created_at = datetime.now().astimezone().isoformat(timespec="seconds")

        existing_id = entry.get("id")
        if existing_id:
            mem_id = existing_id
        else:
            mem_id = f"mem_{next_id:04d}"
            next_id += 1

        tags = entry.get("tags")
        if not tags:
            tags = _auto_tag(content, mem_type)

        entities = entry.get("entities")
        if not entities:
            entities = _extract_entities(content)

        # Build new entry with full metadata
        new_entry = {
            "id": mem_id,
            "type": mem_type,
            "content": content,
            "tags": tags,
            "entities": entities,
            "source": source,
            "confidence": confidence,
            "created_at": created_at,
            "last_used": entry.get("last_used"),
            "usage_count": entry.get("usage_count", 0),
        }

        migrated.append(new_entry)

    # Write back
    with open(LONG_MEMORY_FILE, "w") as f:
        json.dump(migrated, f, indent=2)

    print(f"✓ Migrated {len(migrated)} memory entries")
    print(f"✓ Deduplicated ({len(old_data) - len(migrated)} duplicates removed)")
    print(f"✓ Added metadata: tags, entities, usage_count, last_used")


if __name__ == "__main__":
    migrate()
