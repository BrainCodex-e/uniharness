"""A tiny 'custom agent' used by the tests: speaks MCP to UniHarness, prints its answer.

usage: python fake_agent.py <mcp_url> <prompt_file>
"""
import json
import sys
import urllib.request

url, prompt_file = sys.argv[1], sys.argv[2]
prompt = open(prompt_file, encoding="utf-8").read()


def rpc(method, params=None, mid=1):
    body = json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}}).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    return json.loads(urllib.request.urlopen(req).read())


rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})
names = [t["name"] for t in rpc("tools/list", mid=2)["result"]["tools"]]
r = rpc("tools/call", {"name": "run_python", "arguments": {"code": "print(6*7)"}}, mid=3)
got = r["result"]["content"][0]["text"].strip()
print(f"I can see {len(names)} tools and the instructions mention UniHarness: {'UniHarness' in prompt}.")
print(f"Python says 6*7 = {got}.")
