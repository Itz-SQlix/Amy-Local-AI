#!/usr/bin/env python3
"""Test permission layer with new CPU/memory tool."""

from intents import classify_input
from tools_registry import TOOLS, execute_tool

# Simulate the flow
print("Simulating permission layer for 'cpu usage' request:")
print("=" * 60)

user_input = "cpu usage"
print(f"\n1. User says: '{user_input}'")

# Step 1: Classify intent
intent, payload = classify_input(user_input)
print(f"\n2. Intent classification: {intent}")
print(f"   Payload: {payload}")

# Step 2: Verify tool exists
if intent == "tool_propose":
    tool_name = payload.get("tool")
    params = payload.get("params") or {}
    spec = TOOLS.get(tool_name)
    
    if spec:
        print(f"\n3. Tool found: {tool_name}")
        print(f"   Description: {spec.description}")
        print(f"   Permission level: {spec.permission_level}")
        
        # Step 3: Simulate permission grant
        print(f"\n4. User grants permission: 'yes'")
        
        # Step 4: Execute tool
        try:
            result = execute_tool(tool_name, params)
            print(f"\n5. Tool execution result:")
            print("   " + result.replace("\n", "\n   "))
        except Exception as e:
            print(f"\n5. Tool execution failed: {e}")
    else:
        print(f"\n3. Tool NOT FOUND: {tool_name}")
else:
    print(f"\n3. ERROR: Expected tool_propose intent, got {intent}")

print("\n" + "=" * 60)
