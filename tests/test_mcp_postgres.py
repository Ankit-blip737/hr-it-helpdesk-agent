"""MCP server tests against a real Postgres database.

These skip when no database is reachable, so `pytest` still passes on a laptop
that only wants to check the retrieval and guardrail layers.
"""

import asyncio

from app.agent.graph import HelpdeskAgent
from app.mcp_client.client import MCPToolbox


def call_tools(settings, calls):
    async def runner():
        async with MCPToolbox(settings).session() as session:
            names = [tool.name for tool in session.tools]
            results = [await session.call(name, arguments) for name, arguments in calls]
            return names, results

    return asyncio.run(runner())


def test_server_advertises_the_expected_tools(db_required, settings):
    names, _ = call_tools(settings, [])
    for expected in ("get_employee", "get_leave_balance", "create_ticket", "get_ticket_status"):
        assert expected in names


def test_leave_balance_for_e102(db_required, settings):
    _, (result,) = call_tools(settings, [("get_leave_balance", {"employee_id": "E102"})])
    annual = next(balance for balance in result["balances"] if balance["leave_type"] == "annual")
    assert annual["remaining"] == 17
    assert result["employee_id"] == "E102"


def test_invalid_employee_id_is_rejected(db_required, settings):
    _, (result,) = call_tools(settings, [("get_leave_balance", {"employee_id": "102"})])
    assert "error" in result


def test_create_ticket(db_required, settings):
    _, (result,) = call_tools(
        settings,
        [("create_ticket", {"employee_id": "E103", "subject": "Pytest ticket", "description": "created by tests"})],
    )
    assert result["ticket_id"].startswith("TCK-")
    assert result["status"] == "open"


def test_agent_answers_with_records(db_required, settings, store, audit):
    agent = HelpdeskAgent(settings=settings, store=store, audit=audit)
    result = asyncio.run(agent.ask("How many leave days does E102 have left?", session_id="pytest"))
    assert not result.blocked
    assert "17" in result.answer
    assert any(call["name"] == "get_leave_balance" for call in result.tool_calls)
