"""Exercise the real model code path with a stub OpenAI-compatible server.

No API key and no network: a local HTTP server answers the prompts the agent
sends (router JSON, tool call, final answer), which proves the message shapes,
tool-call parsing and citation handling work against a chat-completions API.
The same code path runs against OpenAI, Groq or Ollama.
"""

import asyncio
import dataclasses
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.agent.graph import HelpdeskAgent
from app.config import Settings


class _StubHandler(BaseHTTPRequestHandler):
    tool_requests = 0

    def do_POST(self):  # noqa: N802 - http.server API
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length) or b"{}")
        messages = payload.get("messages", [])
        system = " ".join(str(message.get("content", "")) for message in messages if message.get("role") == "system")

        if "Reply with JSON only" in system:
            message = {"role": "assistant", "content": json.dumps({"in_scope": True, "route": "both", "reason": "stub"})}
        elif payload.get("tools") and self.tool_requests == 0:
            type(self).tool_requests += 1
            message = {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "get_leave_balance", "arguments": json.dumps({"employee_id": "E102"})},
                    }
                ],
            }
        elif payload.get("tools"):
            message = {"role": "assistant", "content": "Records fetched."}
        else:
            message = {
                "role": "assistant",
                "content": "E102 has 17 annual leave days left. [HR-LEAVE-01 \u00a72. Annual (earned) leave]",
            }

        body = json.dumps(
            {
                "id": "stub",
                "object": "chat.completion",
                "created": 0,
                "model": "stub-1",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence the test output
        return


@pytest.fixture()
def stub_base_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


def test_agent_against_stub_model(db_required, settings, store, audit, stub_base_url):
    stub_settings = dataclasses.replace(
        settings,
        llm_provider="openai",
        llm_api_key="stub",
        llm_base_url=stub_base_url,
        llm_model="stub-1",
    )
    assert isinstance(stub_settings, Settings)
    agent = HelpdeskAgent(settings=stub_settings, store=store, audit=audit)

    result = asyncio.run(agent.ask("How many leave days does E102 have left?", session_id="pytest-stub"))

    assert result.route == "both", "the router JSON from the stub should drive the route"
    assert any(call["name"] == "get_leave_balance" for call in result.tool_calls)
    assert result.citations and result.citations[0]["doc_id"] == "HR-LEAVE-01"
    assert "17" in result.answer
