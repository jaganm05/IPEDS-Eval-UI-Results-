"""Which data server a trial faced, established by asking the server itself.

Two runs' numbers only mean something side by side if both faced the same
data server. Nothing else here records which one that was: the URL is
configuration, and the same hostname can front a rebuilt server whose tools
have different names, descriptions or schemas. An agent reads those
descriptions and nothing else, so a change to them is a change to the
conditions - invisible in the ledger, and afterwards indistinguishable from
an effect of the arm.

So identity is taken from the server's own answer to `tools/list`, never from
the address used to reach it. It is recorded and never gated: a digest that
differs between two runs makes neither invalid, it makes them incomparable,
and `tbench compare` says so rather than refusing to run.

The digest covers each tool's name, description and schemas, sorted by name
so a server that reorders its registry does not look like a different one. It
excludes `_meta`, which carries FastMCP's internal bookkeeping and would
churn the hash without changing anything an agent sees.

Spoken over stdlib HTTP rather than an MCP client library, because this
package has no dependencies and one preflight is not worth acquiring any.
"""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from typing import Any

PROTOCOL = "2025-06-18"
# Streamable HTTP may answer as JSON or as an SSE frame, so accept both.
HEADERS = {"Content-Type": "application/json", "MCP-Protocol-Version": PROTOCOL,
           "Accept": "application/json, text/event-stream"}

# The handshake, as three named steps rather than three dicts inline.
INIT: dict[str, Any] = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": PROTOCOL, "capabilities": {},
    "clientInfo": {"name": "tbench", "version": "1"}}}
READY: dict[str, Any] = {"jsonrpc": "2.0", "method": "notifications/initialized"}
LIST: dict[str, Any] = {"jsonrpc": "2.0", "id": 2, "method": "tools/list",
                        "params": {}}


def _post(url: str, body: dict[str, Any], session: str | None,
          timeout: float) -> tuple[str | None, str]:
    headers = {**HEADERS, "Mcp-Session-Id": session} if session else HEADERS
    request = urllib.request.Request(  # noqa: S310 - committed URL
        url, data=json.dumps(body).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.headers.get("Mcp-Session-Id"), response.read().decode()


def unframe(payload: str) -> Any:
    """One JSON-RPC message, whether it arrived bare or inside an SSE frame."""
    for line in payload.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:].strip())
    return json.loads(payload)


def evidence(tool: dict[str, Any]) -> dict[str, Any]:
    """The part of a tool declaration an agent is affected by.

    An absent description and an empty one must read alike: the wire omits
    the key entirely, and a server that merely serialised it differently has
    not changed.
    """
    return {"name": str(tool.get("name", "")),
            "description": str(tool.get("description") or ""),
            "input_schema": tool.get("inputSchema"),
            "output_schema": tool.get("outputSchema")}


def digest(tools: list[dict[str, Any]]) -> str:
    """Stable across key order and tool order, sensitive to anything else."""
    declared = sorted((evidence(tool) for tool in tools), key=lambda e: e["name"])
    canonical = json.dumps(declared, ensure_ascii=True, sort_keys=True,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def list_tools(url: str, timeout: float = 10.0) -> list[dict[str, Any]] | None:
    """Every tool the server declares, or None if it could not be asked.

    None covers every way the question can fail - refused connection, HTTP
    error, malformed body, a result carrying no tools. The caller acts the
    same on all of them: a server we cannot identify is one we must not
    attribute a score to, whatever the reason. An empty registry is a failure
    too, since it would otherwise hash to a stable digest and make a
    misconfigured server look like a consistent one.
    """
    try:                        # URLError and HTTPError are both OSError
        session, _ = _post(url, INIT, None, timeout)
        _post(url, READY, session, timeout)
        _, payload = _post(url, LIST, session, timeout)
        tools = unframe(payload)["result"]["tools"]
    except (OSError, TimeoutError, ValueError, KeyError, TypeError):
        return None
    return tools if isinstance(tools, list) and tools else None


def identify(url: str, timeout: float = 10.0) -> str | None:
    """The preflight: is the server answering, and which server is it?

    Replaces a bare HEAD request. A server that answers HEAD but cannot serve
    its tool list is broken in precisely the way this check exists to catch -
    the agent's calls fail, it finishes anyway, and the trial reads as a model
    that could not answer rather than as conditions that could not support one.
    """
    tools = list_tools(url, timeout)
    return None if tools is None else digest(tools)
