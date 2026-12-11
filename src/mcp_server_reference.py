"""Minimal MCP-style tool server skeleton (sanitized reference example).

This is a dependency-free illustration of the Model Context Protocol request
shape (JSON-RPC 2.0 over stdio with ``initialize``, ``tools/list`` and
``tools/call``). Production servers should use an official MCP SDK; this file
exists to show the structure: typed tool registry, input validation, policy
gate before side effects, and structured errors.

Run:  python -m src.mcp_server_reference   (reads JSON-RPC lines on stdin)
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from src.approval_gate import ApprovalGate

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "reference-orchestrator", "version": "0.1.0"}


@dataclass
class Tool:
    name: str
    description: str
    input_schema: Dict[str, Any]
    handler: Callable[[Dict[str, Any]], Any]
    gated_action: Optional[str] = None  # policy action checked before running

    def describe(self) -> Dict[str, Any]:
        return {"name": self.name, "description": self.description, "inputSchema": self.input_schema}


class ToolServer:
    def __init__(self, gate: ApprovalGate, agent_name: str = "reference-agent") -> None:
        self.gate = gate
        self.agent_name = agent_name
        self.tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    @staticmethod
    def _validate(schema: Dict[str, Any], args: Dict[str, Any]) -> Optional[str]:
        for key in schema.get("required", []):
            if key not in args:
                return f"missing required argument: {key}"
        props = schema.get("properties", {})
        types = {"string": str, "integer": int, "boolean": bool, "object": dict, "array": list}
        for key, value in args.items():
            if key not in props:
                return f"unknown argument: {key}"
            expected = types.get(props[key].get("type", ""))
            if expected and not isinstance(value, expected):
                return f"argument {key} must be {props[key]['type']}"
        return None

    def handle(self, request: Dict[str, Any]) -> Dict[str, Any]:
        rid = request.get("id")
        method = request.get("method")
        params = request.get("params") or {}
        try:
            if method == "initialize":
                result: Any = {"protocolVersion": PROTOCOL_VERSION, "serverInfo": SERVER_INFO,
                               "capabilities": {"tools": {}}}
            elif method == "tools/list":
                result = {"tools": [t.describe() for t in self.tools.values()]}
            elif method == "tools/call":
                result = self._call(params.get("name", ""), params.get("arguments") or {})
            else:
                return _error(rid, -32601, f"method not found: {method}")
        except Exception as exc:  # noqa: BLE001 - surface as structured error
            return _error(rid, -32603, f"internal error: {type(exc).__name__}")
        return {"jsonrpc": "2.0", "id": rid, "result": result}

    def _call(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        tool = self.tools.get(name)
        if tool is None:
            return _tool_error(f"unknown tool: {name}")
        problem = self._validate(tool.input_schema, args)
        if problem:
            return _tool_error(problem)
        if tool.gated_action:
            decision = self.gate.check(self.agent_name, tool.gated_action, str(args.get("target", "")))
            if not decision.allowed:
                return _tool_error(f"blocked by approval gate: {decision.reason}")
        output = tool.handler(args)
        return {"content": [{"type": "text", "text": json.dumps(output, sort_keys=True)}], "isError": False}


def _tool_error(message: str) -> Dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _error(rid: Any, code: int, message: str) -> Dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


def build_reference_server() -> ToolServer:
    server = ToolServer(ApprovalGate(owners=frozenset({"owner"})))
    server.register(Tool(
        name="repo_status",
        description="Return a (stubbed) status summary for a repository.",
        input_schema={"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]},
        handler=lambda a: {"target": a["target"], "clean": True, "ahead": 0, "behind": 0},
    ))
    server.register(Tool(
        name="merge_pull_request",
        description="Merge a pull request. Requires direct owner approval.",
        input_schema={"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]},
        handler=lambda a: {"merged": a["target"]},
        gated_action="pr.merge",
    ))
    return server


def main(stream_in=sys.stdin, stream_out=sys.stdout) -> None:
    server = build_reference_server()
    for line in stream_in:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            response = _error(None, -32700, "parse error")
        else:
            response = server.handle(request)
        stream_out.write(json.dumps(response) + "\n")
        stream_out.flush()


if __name__ == "__main__":
    main()
