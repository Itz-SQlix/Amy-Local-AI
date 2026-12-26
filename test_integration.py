#!/usr/bin/env python3
"""Quick integration test for the three upgraded systems."""

from intents import classify_input
from memory import get_relevant_memories, add_long_memory, _auto_tag
from tools_registry import TOOLS, execute_tool


def test_intent_classification():
    """Test that all intent types are recognized."""
    print("Testing intent classification...")
    
    test_cases = [
        ("hi", "greeting"),
        ("what time is it", "time_date"),
        ("tools", "tool_list"),
        ("os info", "tool_propose"),
        ("cpu usage", "tool_propose"),
        ("i like football", "memory_write"),
        ("what do you know about me", "memory_read_profile"),
        ("remind me to call mom weekly", "task_add"),
        ("tasks", "task_list"),
        ("done 1", "task_done"),
        ("delete 1", "task_delete"),
        ("exit", "exit"),
    ]
    
    for user_input, expected_intent in test_cases:
        intent_name, payload = classify_input(user_input)
        status = "✓" if intent_name == expected_intent else "✗"
        print(f"  {status} '{user_input}' → {intent_name} (expected {expected_intent})")
        if intent_name != expected_intent:
            return False
    
    return True


def test_memory_2stage():
    """Test 2-stage memory filtering."""
    print("\nTesting memory 2-stage relevance...")
    
    # Add some test memories
    add_long_memory({
        "type": "preference",
        "content": "likes football",
        "confidence": "high",
        "source": "explicit",
    })
    add_long_memory({
        "type": "preference",
        "content": "prefers pizza",
        "confidence": "high",
        "source": "explicit",
    })
    add_long_memory({
        "type": "system",
        "content": "using Arch Linux",
        "confidence": "high",
        "source": "explicit",
    })
    
    # Test retrieval with user text
    relevant = get_relevant_memories("what do you know about sports", max_inject=5)
    print(f"  Found {len(relevant)} relevant memories for 'sports' query")
    
    if relevant:
        print(f"  Top result: {relevant[0][:60]}")
        return True
    
    return False


def test_auto_tagging():
    """Test automatic tag extraction."""
    print("\nTesting auto-tagging...")
    
    test_cases = [
        ("i like football", ["sports"]),
        ("my mom is great", ["family", "mom"]),
        ("i use python", ["technology", "programming"]),
    ]
    
    for text, expected_tags in test_cases:
        tags = _auto_tag(text, "preference")
        tag_set = set(tags)
        expected_set = set(expected_tags)
        
        has_all = expected_set.issubset(tag_set)
        status = "✓" if has_all else "✗"
        print(f"  {status} '{text}' → tags include {expected_tags}")
        
        if not has_all:
            print(f"      Got: {tags}")
            return False
    
    return True


def test_tools_registered():
    """Test that all 6 tools are registered."""
    print("\nTesting tool registry...")
    
    required_tools = {"get_os_info", "get_disk_usage", "read_file_head", "search_files", "cpu_mem_usage", "list_processes"}
    registered = set(TOOLS.keys())
    
    all_present = required_tools.issubset(registered)
    status = "✓" if all_present else "✗"
    print(f"  {status} {len(registered)} tools registered")
    
    for tool_name in sorted(TOOLS.keys()):
        spec = TOOLS[tool_name]
        print(f"      - {tool_name}: {spec.description}")
    
    return all_present


if __name__ == "__main__":
    results = [
        test_intent_classification(),
        test_auto_tagging(),
        test_tools_registered(),
        test_memory_2stage(),
    ]
    
    print("\n" + "="*60)
    if all(results):
        print("✓ All integration tests passed!")
        exit(0)
    else:
        print("✗ Some tests failed")
        exit(1)
