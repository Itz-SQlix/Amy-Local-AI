#!/usr/bin/env python3
"""Test the intent classification for CPU/memory tools."""

from intents import classify_input
from tools_registry import TOOLS

# Test that CPU/memory tool triggers work
test_cases = [
    ("os info", "tool_propose", "get_os_info"),
    ("cpu usage", "tool_propose", "cpu_mem_usage"),
    ("memory usage", "tool_propose", "cpu_mem_usage"),
    ("ram usage", "tool_propose", "cpu_mem_usage"),
    ("processes", "tool_propose", "list_processes"),
    ("top processes", "tool_propose", "list_processes"),
]

print("Testing intent classification for tool triggers:")
print("=" * 60)

for user_input, expected_intent, expected_tool in test_cases:
    intent, payload = classify_input(user_input)
    tool_name = payload.get("tool") if intent == "tool_propose" else None
    
    intent_ok = intent == expected_intent
    tool_ok = tool_name == expected_tool if expected_tool else True
    
    status = "✓" if (intent_ok and tool_ok) else "✗"
    
    print(f"{status} '{user_input}'")
    print(f"   Intent: {intent} (expected {expected_intent})")
    
    if intent == "tool_propose":
        tool_spec = TOOLS.get(tool_name)
        if tool_spec:
            print(f"   Tool: {tool_name} - {tool_spec.description}")
        else:
            print(f"   Tool: {tool_name} (NOT FOUND IN REGISTRY!)")
    
    print()

print("=" * 60)
print("\nAll tools in registry:")
for name, spec in sorted(TOOLS.items()):
    print(f"  - {name}: {spec.description}")
