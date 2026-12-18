"""Identifying the data server, and what the digest is and is not sensitive to.

The digest exists so two runs can be told apart when the thing they faced
changed underneath them. That makes two properties load-bearing in opposite
directions, and both are tested here: it must not move when nothing an agent
sees has moved, and it must move when anything an agent sees has.

The handshake is exercised against a real HTTP server on a loopback port
rather than a mocked urlopen, because the parts that break are the parts a
mock would supply for free - the session header, the SSE framing, the
notification that returns no body.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from tbench.runner import run_trial
from tbench.server import digest, evidence, identify, list_tools, unframe
from tbench.types import Settings, Stop, Task

TOOLS: list[dict[str, Any]] = [
    {"name": "run_sql", "description": "Run bounded SELECT SQL.",
     "inputSchema": {"type": "object", "properties": {"sql": {"type": "string"}},
                     "required": ["sql"]},
     "_meta": {"fastmcp": {"tags": []}}},
    {"name": "search_catalog",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
     "_meta": {"fastmcp": {"tags": []}}},
]


# --- what the digest covers -------------------------------------------------

def test_the_same_server_hashes_the_same_twice() -> None:
    assert digest(TOOLS) == digest(TOOLS)


def test_reordering_the_registry_is_not_a_different_server() -> None:
    # FastMCP does not promise an order, and a server that returns its tools
    # the other way round has not changed for any agent.
    assert digest(TOOLS) == digest(list(reversed(TOOLS)))


def test_fastmcp_internal_metadata_is_not_part_of_the_identity() -> None:
    # `_meta.fastmcp.tags` is bookkeeping no agent ever reads. Hashing it
    # would report a changed server on an upgrade that changed nothing.
    noisy = [{**tool, "_meta": {"fastmcp": {"tags": ["new"], "extra": 1}}}
             for tool in TOOLS]
    assert digest(noisy) == digest(TOOLS)


def test_a_reworded_description_is_a_different_server() -> None:
    # The case the whole mechanism exists for. A tool's description is the
    # only instruction an agent gets; rewriting it changes the conditions as
    # surely as changing the model, and is otherwise invisible in the ledger.
    reworded = [{**TOOLS[0], "description": "Run bounded SELECT SQL. Prefer _rv."},
                TOOLS[1]]
    assert digest(reworded) != digest(TOOLS)


def test_documenting_a_previously_undocumented_tool_is_a_different_server() -> None:
    # search_catalog carries no description today. Giving it one is exactly
    # the intervention this project is preparing to measure.
    documented = [TOOLS[0], {**TOOLS[1], "description": "Find tables."}]
    assert digest(documented) != digest(TOOLS)


def test_a_changed_input_schema_is_a_different_server() -> None:
    narrowed = [{**TOOLS[0], "inputSchema": {"type": "object", "properties": {
        "sql": {"type": "string"}, "limit": {"type": "integer"}}}}, TOOLS[1]]
    assert digest(narrowed) != digest(TOOLS)


def test_removing_a_tool_is_a_different_server() -> None:
    assert digest(TOOLS[:1]) != digest(TOOLS)


def test_an_absent_description_reads_as_empty_not_as_missing() -> None:
    # The wire omits the key entirely; None and "" must not hash apart, or
    # the digest would move on a server that merely serialised differently.
    assert evidence(TOOLS[1])["description"] == ""
    assert evidence({**TOOLS[1], "description": None}) == evidence(TOOLS[1])


# --- the wire ---------------------------------------------------------------

def test_a_message_is_read_whether_or_not_it_is_sse_framed() -> None:
    body = {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}
    framed = f"event: message\ndata: {json.dumps(body)}\n\n"
    assert unframe(framed) == unframe(json.dumps(body)) == body


class _Handler(BaseHTTPRequestHandler):
    """A server that speaks just enough MCP to be identified."""

    tools: list[dict[str, Any]] = TOOLS
    fail_on: str = ""

    def log_message(self, *_args: Any) -> None:  # keep pytest output clean
        return

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler's spelling
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        method = request.get("method", "")
        if method == self.fail_on:
            self.send_response(500)
            self.end_headers()
            return
        if method == "notifications/initialized":
            self.send_response(202)
            self.end_headers()
            return
        result = ({"protocolVersion": "2025-06-18", "capabilities": {}}
                  if method == "initialize" else {"tools": self.tools})
        body = f'data: {json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result})}\n\n'
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Mcp-Session-Id", "session-1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body.encode())


@pytest.fixture
def mcp_server():
    """A live loopback MCP server; `handler.tools`/`fail_on` are the knobs."""
    def serve(tools: list[dict[str, Any]] | None = None, fail_on: str = "") -> str:
        handler = type("H", (_Handler,), {"tools": tools if tools is not None
                                          else TOOLS, "fail_on": fail_on})
        httpd = HTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        started.append(httpd)
        return f"http://127.0.0.1:{httpd.server_address[1]}/mcp"

    started: list[HTTPServer] = []
    yield serve
    for httpd in started:
        httpd.shutdown()


def test_a_live_server_is_identified_through_the_real_handshake(mcp_server) -> None:
    assert identify(mcp_server()) == digest(TOOLS)


def test_two_servers_declaring_the_same_tools_are_the_same_server(mcp_server) -> None:
    # Identity is what the server declares, not where it is. A tunnel moving
    # to a new hostname must not read as a new server.
    assert identify(mcp_server()) == identify(mcp_server())


def test_a_server_that_redeployed_with_new_text_is_told_apart(mcp_server) -> None:
    changed = [TOOLS[0], {**TOOLS[1], "description": "Find tables."}]
    assert identify(mcp_server()) != identify(mcp_server(tools=changed))


def test_nothing_listening_is_unidentifiable_rather_than_an_exception() -> None:
    assert list_tools("http://127.0.0.1:9/mcp", timeout=2.0) is None
    assert identify("http://127.0.0.1:9/mcp", timeout=2.0) is None


def test_a_server_that_fails_the_tool_list_is_unidentifiable(mcp_server) -> None:
    # The failure a HEAD request cannot see: the port answers, the handshake
    # starts, and the tool list never arrives.
    assert identify(mcp_server(fail_on="tools/list"), timeout=2.0) is None


def test_a_server_declaring_no_tools_is_unidentifiable(mcp_server) -> None:
    # An empty registry hashes to a perfectly stable digest, which would make
    # a misconfigured server look like a legitimate and consistent one.
    assert identify(mcp_server(tools=[]), timeout=2.0) is None


# --- what the trial does with it --------------------------------------------

def test_a_trial_against_an_unidentifiable_server_is_never_scored(
    tmp_path: Path,
) -> None:
    # No container is started and the trial carries no reward. Substituting a
    # zero here is how broken conditions become a model that failed.
    task = Task("t", "prompt", "/logs/artifacts/answer.json", tmp_path)
    run = run_trial(task, Settings(model="m", mcp_url="http://127.0.0.1:9/mcp"),
                    tmp_path / "logs", "token")
    assert run.stop is Stop.HARNESS_ERROR
    assert run.stop not in {Stop.ANSWERED, Stop.NO_ANSWER_FILE, Stop.REFUSED}
    assert "identify" in run.note
