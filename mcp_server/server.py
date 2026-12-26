"""MCP server exposing the HR database as tools.

Run it directly for a manual test:

    python -m mcp_server.server

It speaks MCP over stdio, which is what the agent uses when it launches this
module as a subprocess. The same server can be inspected with the MCP Inspector
(`npx @modelcontextprotocol/inspector python -m mcp_server.server`).

Every tool validates its arguments and returns a plain dictionary; errors are
returned as `{"error": "..."}` rather than raised, so the agent can tell the
employee what went wrong instead of failing the request.
"""

from __future__ import annotations

import logging
import re

from mcp.server.mcpserver import MCPServer

from mcp_server.db import connect

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("mcp_server")

mcp = MCPServer(
    name="hr-helpdesk-db",
    instructions="Employee records, leave balances and IT tickets from the HR Postgres database.",
)

EMPLOYEE_ID_RE = re.compile(r"^E\d{3}$")
TICKET_ID_RE = re.compile(r"^TCK-\d{6}-\d{3}$")

LEAVE_TYPES = ("annual", "sick", "casual")


def _bad_employee_id(employee_id: str) -> dict | None:
    if not EMPLOYEE_ID_RE.match((employee_id or "").strip().upper()):
        return {"error": f"'{employee_id}' is not a valid employee ID. Use the format E102."}
    return None


@mcp.tool()
def get_employee(employee_id: str) -> dict:
    """Look up one employee's record: name, department, designation, manager, location and contact details.

    Use this when the question is about who someone is, which team they are in,
    or who their manager is. Contact details are returned for internal use and
    are redacted before being shown to the employee.
    """
    problem = _bad_employee_id(employee_id)
    if problem:
        return problem
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            select e.employee_id, e.full_name, e.department, e.designation,
                   m.full_name as manager, e.work_email, e.personal_email, e.phone,
                   e.location, e.date_of_joining, e.employment_type
            from employees e
            left join employees m on m.employee_id = e.manager_id
            where e.employee_id = %s
            """,
            (employee_id.strip().upper(),),
        )
        row = cursor.fetchone()
    if not row:
        return {"error": f"No employee found with ID {employee_id}."}
    row["date_of_joining"] = row["date_of_joining"].isoformat() if row.get("date_of_joining") else None
    return row


@mcp.tool()
def get_leave_balance(employee_id: str) -> dict:
    """Return an employee's remaining leave by type (annual, sick, casual).

    This is the tool for questions like "how many leave days does E102 have
    left?". Remaining days are computed as entitled + carried forward - used.
    """
    problem = _bad_employee_id(employee_id)
    if problem:
        return problem
    employee_id = employee_id.strip().upper()
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            select b.leave_type, b.entitled_days, b.used_days, b.carried_forward, b.as_of_date
            from leave_balances b
            where b.employee_id = %s
            order by case b.leave_type when 'annual' then 1 when 'sick' then 2 else 3 end
            """,
            (employee_id,),
        )
        rows = cursor.fetchall()
        if not rows:
            cursor.execute("select 1 from employees where employee_id = %s", (employee_id,))
            if cursor.fetchone():
                return {"error": f"No leave balance is recorded for {employee_id}."}
            return {"error": f"No employee found with ID {employee_id}."}

    balances = [
        {
            "leave_type": row["leave_type"],
            "entitled": float(row["entitled_days"]),
            "used": float(row["used_days"]),
            "carried_forward": float(row["carried_forward"]),
            "remaining": float(row["entitled_days"]) + float(row["carried_forward"]) - float(row["used_days"]),
        }
        for row in rows
    ]
    return {
        "employee_id": employee_id,
        "as_of": rows[0]["as_of_date"].isoformat(),
        "balances": balances,
        "note": "Annual leave carries a maximum of 5 unused days into the next year (HR-LEAVE-01).",
    }


@mcp.tool()
def get_leave_requests(employee_id: str, limit: int = 5) -> dict:
    """List an employee's recent leave requests with their status.

    Use this for questions about pending or approved leave, or about when a
    specific absence was filed.
    """
    problem = _bad_employee_id(employee_id)
    if problem:
        return problem
    limit = max(1, min(int(limit or 5), 20))
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            select request_id, leave_type, start_date, end_date, days, status, submitted_at
            from leave_requests
            where employee_id = %s
            order by start_date desc
            limit %s
            """,
            (employee_id.strip().upper(), limit),
        )
        rows = cursor.fetchall()
    return {
        "employee_id": employee_id.strip().upper(),
        "requests": [
            {
                **row,
                "start_date": row["start_date"].isoformat(),
                "end_date": row["end_date"].isoformat(),
                "submitted_at": row["submitted_at"].isoformat(),
                "days": float(row["days"]),
            }
            for row in rows
        ],
    }


@mcp.tool()
def get_tickets(employee_id: str) -> dict:
    """List the IT tickets raised by an employee, newest first."""
    problem = _bad_employee_id(employee_id)
    if problem:
        return problem
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            select ticket_id, subject, category, priority, status, created_at
            from tickets
            where employee_id = %s
            order by created_at desc
            limit 10
            """,
            (employee_id.strip().upper(),),
        )
        rows = cursor.fetchall()
    return {
        "employee_id": employee_id.strip().upper(),
        "tickets": [{**row, "created_at": row["created_at"].isoformat()} for row in rows],
    }


@mcp.tool()
def get_ticket_status(ticket_id: str) -> dict:
    """Look up one IT ticket by its ticket ID, for example TCK-261226-001."""
    ticket_id = (ticket_id or "").strip().upper()
    if not TICKET_ID_RE.match(ticket_id):
        return {"error": f"'{ticket_id}' is not a valid ticket ID. Use the format TCK-261226-001."}
    with connect() as connection, connection.cursor() as cursor:
        cursor.execute(
            """
            select t.ticket_id, t.employee_id, t.subject, t.category, t.priority, t.status,
                   t.created_at, t.updated_at
            from tickets t
            where t.ticket_id = %s
            """,
            (ticket_id,),
        )
        row = cursor.fetchone()
    if not row:
        return {"error": f"No ticket found with ID {ticket_id}."}
    return {**row, "created_at": row["created_at"].isoformat(), "updated_at": row["updated_at"].isoformat()}


@mcp.tool()
def create_ticket(
    employee_id: str,
    subject: str,
    description: str,
    category: str = "general",
    priority: str = "P3",
) -> dict:
    """Raise an IT helpdesk ticket for an employee.

    Use this when the employee asks for something the policy documents cannot
    answer, needs an access or hardware request, or asks you to log an issue.
    Categories: access, hardware, software, network, email, security, general.
    Priorities: P1 (outage), P2 (blocked), P3 (degraded), P4 (request).
    """
    problem = _bad_employee_id(employee_id)
    if problem:
        return problem
    if not subject or not subject.strip():
        return {"error": "A ticket subject is required."}
    allowed_categories = {"access", "hardware", "software", "network", "email", "security", "general"}
    category = (category or "general").strip().lower()
    if category not in allowed_categories:
        category = "general"
    priority = (priority or "P3").strip().upper()
    if priority not in {"P1", "P2", "P3", "P4"}:
        priority = "P3"

    with connect() as connection, connection.cursor() as cursor:
        cursor.execute("select 1 from employees where employee_id = %s", (employee_id.strip().upper(),))
        if not cursor.fetchone():
            return {"error": f"No employee found with ID {employee_id}."}
        cursor.execute(
            """
            insert into tickets (employee_id, subject, description, category, priority, status)
            values (%s, %s, %s, %s, %s, 'open')
            returning ticket_id, employee_id, subject, category, priority, status, created_at
            """,
            (employee_id.strip().upper(), subject.strip()[:200], (description or "")[:2000], category, priority),
        )
        row = cursor.fetchone()
        connection.commit()
    return {**row, "created_at": row["created_at"].isoformat()}


if __name__ == "__main__":
    mcp.run(transport="stdio")
