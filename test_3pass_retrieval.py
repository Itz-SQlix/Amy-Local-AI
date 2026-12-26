#!/usr/bin/env python3
"""
Test the 3-pass memory retrieval system.
"""

import sys
import json
from datetime import datetime, timedelta

sys.path.insert(0, '/home/srt/ollama-models')

from memory import retrieve_memories, load_long_memory, _now_iso


def test_3pass_retrieval():
    """Test 3-pass retrieval: hard filter → token score → boost."""
    print("=" * 60)
    print("TEST: 3-Pass Tiered Retrieval System")
    print("=" * 60)

    # Load current memory
    memories = load_long_memory()
    print(f"\n✓ Loaded {len(memories)} memories from long_memory.json")

    # Test 1: Football query (should retrieve football-related memories)
    print("\n" + "-" * 60)
    print("TEST 1: Query 'what do I like about football?'")
    print("-" * 60)
    result = retrieve_memories("what do I like about football", max_inject=3)
    print(f"Retrieved {len(result)} memories:")
    for m in result:
        content = m.get("content", "")
        confidence = m.get("confidence", "?")
        tags = m.get("tags", [])
        print(f"  • {content[:60]}...")
        print(f"    confidence={confidence}, tags={tags}")

    # Test 2: System/tech query
    print("\n" + "-" * 60)
    print("TEST 2: Query 'what OS do I use?'")
    print("-" * 60)
    result = retrieve_memories("what OS do I use", max_inject=3)
    print(f"Retrieved {len(result)} memories:")
    for m in result:
        content = m.get("content", "")
        confidence = m.get("confidence", "?")
        print(f"  • {content}")
        print(f"    confidence={confidence}")

    # Test 3: Personal/family query
    print("\n" + "-" * 60)
    print("TEST 3: Query 'tell me about my family'")
    print("-" * 60)
    result = retrieve_memories("tell me about my family", max_inject=5)
    print(f"Retrieved {len(result)} memories:")
    for m in result:
        content = m.get("content", "")
        mem_type = m.get("type", "?")
        entities = m.get("entities", [])
        print(f"  • {content[:60]}...")
        print(f"    type={mem_type}, entities={entities[:2]}")

    # Test 4: Empty query (should return top memories by confidence/type)
    print("\n" + "-" * 60)
    print("TEST 4: Empty query (default ranking)")
    print("-" * 60)
    result = retrieve_memories("", max_inject=5)
    print(f"Retrieved {len(result)} memories (no filter applied):")
    for m in result:
        content = m.get("content", "")
        mem_type = m.get("type", "?")
        confidence = m.get("confidence", "?")
        print(f"  • {content[:50]}... ({mem_type}, {confidence})")

    # Test 5: Metadata verification
    print("\n" + "-" * 60)
    print("TEST 5: Memory Metadata Structure")
    print("-" * 60)
    sample = memories[0] if memories else {}
    print("\nSample memory entry structure:")
    for key in ["id", "type", "content", "tags", "entities", "source", "confidence", "created_at", "last_used", "usage_count"]:
        value = sample.get(key, "MISSING")
        print(f"  {key:15} : {value}")

    # Test 6: Usage tracking
    print("\n" + "-" * 60)
    print("TEST 6: Usage Tracking (after retrieval)")
    print("-" * 60)
    mem_before = load_long_memory()[0] if memories else {}
    usage_before = mem_before.get("usage_count", 0)

    # Do a retrieval that should hit the first memory
    retrieve_memories("arch linux system", max_inject=1)

    mem_after = load_long_memory()[0] if memories else {}
    usage_after = mem_after.get("usage_count", 0)
    last_used = mem_after.get("last_used")

    print(f"Memory: {mem_after.get('content', '')[:40]}...")
    print(f"  Usage before: {usage_before}")
    print(f"  Usage after:  {usage_after}")
    print(f"  Last used:    {last_used}")
    print(f"  ✓ Tracking works: usage_count incremented={usage_after > usage_before}, last_used updated={last_used is not None}")

    print("\n" + "=" * 60)
    print("✓ All 3-pass retrieval tests completed")
    print("=" * 60)


if __name__ == "__main__":
    test_3pass_retrieval()
