import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from backend.schemas import TicketCreate, TicketResponse, TriageResult

DATABASE_PATH = Path(__file__).resolve().parent.parent / "cloudpulse.db"

_SAMPLE_TICKETS = [
    {
        "customer_name": "Maya Chen",
        "customer_email": "maya@example.com",
        "message": "Production metrics stopped during an active incident.",
        "category": "Bug",
        "urgency": "High",
        "sentiment": "Angry",
        "summary": "Production metrics stopped during an active incident.",
        "suggested_reply": "Please contact Support with the affected monitor and time so an engineer can investigate.",
        "needs_human_escalation": True,
        "confidence_score": 98,
        "cited_sources": ["incident_troubleshooting.md — Data gaps and service downtime"],
        "cited_snippets": ["Escalate missing production telemetry, active incidents, or suspected data loss to a human support specialist."],
    },
    {
        "customer_name": "Omar Patel",
        "customer_email": "omar@example.com",
        "message": "I see two identical charges on my latest invoice. Could you confirm what happens next?",
        "category": "Billing",
        "urgency": "Medium",
        "sentiment": "Frustrated",
        "summary": "Customer reports a duplicate subscription charge.",
        "suggested_reply": "Duplicate subscription charges are refunded automatically within 3–5 business days.",
        "needs_human_escalation": False,
        "confidence_score": 96,
        "cited_sources": ["billing_and_refunds.md — Duplicate charge refunds"],
        "cited_snippets": ["Duplicate subscription charges are refunded automatically within 3–5 business days."],
    },
    {
        "customer_name": "Lena Fischer",
        "customer_email": "lena@example.com",
        "message": "Where can I configure SAML for our organization? We are on the Pro plan.",
        "category": "Account Access",
        "urgency": "Low",
        "sentiment": "Neutral",
        "summary": "Customer needs directions to configure SAML.",
        "suggested_reply": "SSO/SAML is available on Pro. An organization admin can configure it in Settings → Security → Single sign-on.",
        "needs_human_escalation": False,
        "confidence_score": 95,
        "cited_sources": ["security_and_sso.md — SAML 2.0 availability and setup"],
        "cited_snippets": ["SAML 2.0 single sign-on is available on Pro and Enterprise. An organization admin can configure it in Settings → Security → Single sign-on."],
    },
    {
        "customer_name": "Ethan Brooks",
        "customer_email": "ethan@example.com",
        "message": "What is the API request limit for the Starter plan?",
        "category": "How-To",
        "urgency": "Low",
        "sentiment": "Positive",
        "summary": "Customer asks about the Starter API rate limit.",
        "suggested_reply": "The Starter plan allows 60 API requests per minute.",
        "needs_human_escalation": False,
        "confidence_score": 98,
        "cited_sources": ["api_and_rate_limits.md — Request limits by plan"],
        "cited_snippets": ["Starter allows 60 API requests per minute. Pro allows 600 API requests per minute."],
    },
    {
        "customer_name": "Aisha Johnson",
        "customer_email": "aisha@example.com",
        "message": "Our CPU alert is not arriving. The monitor is enabled, but nothing has appeared in our notification channel.",
        "category": "Bug",
        "urgency": "Medium",
        "sentiment": "Frustrated",
        "summary": "A configured CPU alert is not reaching its notification channel.",
        "suggested_reply": "Confirm the monitor threshold, evaluation window, and notification destination, then check alert history for delivery errors.",
        "needs_human_escalation": False,
        "confidence_score": 86,
        "cited_sources": ["incident_troubleshooting.md — High CPU alerts"],
        "cited_snippets": ["Confirm the monitor is enabled and its evaluation window and notification destination are correct."],
    },
    {
        "customer_name": "Noah Kim",
        "customer_email": "noah@example.com",
        "message": "Could you add an option to export dashboard reports as scheduled PDFs?",
        "category": "Feature Request",
        "urgency": "Low",
        "sentiment": "Positive",
        "summary": "Customer requests scheduled PDF dashboard exports.",
        "suggested_reply": "Thanks for sharing this request. We can't confirm availability or a delivery date from the current support information.",
        "needs_human_escalation": False,
        "confidence_score": 28,
        "cited_sources": ["incident_troubleshooting.md — Dashboard latency"],
        "cited_snippets": ["If dashboard latency persists, report the dashboard name, time range, and approximate occurrence to Support."],
    },
    {
        "customer_name": "Sofia Garcia",
        "customer_email": "sofia@example.com",
        "message": "We purchased an annual plan 10 days ago and would like a refund. Is that possible?",
        "category": "Billing",
        "urgency": "Low",
        "sentiment": "Neutral",
        "summary": "Customer asks about refund eligibility for an annual plan.",
        "suggested_reply": "Annual plans are eligible for a full refund within 14 days of purchase.",
        "needs_human_escalation": False,
        "confidence_score": 97,
        "cited_sources": ["billing_and_refunds.md — Annual plan refund window"],
        "cited_snippets": ["Annual plans are eligible for a full refund within 14 days of purchase."],
    },
    {
        "customer_name": "Daniel Wright",
        "customer_email": "daniel@example.com",
        "message": "We lost access to our production monitoring during an outage and may have missing data.",
        "category": "Bug",
        "urgency": "High",
        "sentiment": "Frustrated",
        "summary": "Customer reports an outage and possible production data loss.",
        "suggested_reply": "I'm sorry this is affecting your production monitoring. A support engineer will investigate; please share the affected project and time range.",
        "needs_human_escalation": True,
        "confidence_score": 94,
        "cited_sources": ["incident_troubleshooting.md — Data gaps and service downtime"],
        "cited_snippets": ["Escalate missing production telemetry, active incidents, or suspected data loss to a human support specialist."],
    },
]

_NEW_COLUMNS = {
    "confidence_score": "INTEGER NOT NULL DEFAULT 0",
    "cited_sources": "TEXT NOT NULL DEFAULT '[]'",
    "cited_snippets": "TEXT NOT NULL DEFAULT '[]'",
    "resolution_mode": "TEXT NOT NULL DEFAULT 'Needs Human Review'",
    "final_reply": "TEXT",
    "resolved_at": "TEXT",
}


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database() -> None:
    with _connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT NOT NULL,
                customer_email TEXT NOT NULL,
                message TEXT NOT NULL,
                category TEXT NOT NULL,
                urgency TEXT NOT NULL,
                sentiment TEXT NOT NULL,
                summary TEXT NOT NULL,
                suggested_reply TEXT NOT NULL,
                needs_human_escalation INTEGER NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Open', 'Resolved')),
                created_at TEXT NOT NULL,
                confidence_score INTEGER NOT NULL DEFAULT 0,
                cited_sources TEXT NOT NULL DEFAULT '[]',
                cited_snippets TEXT NOT NULL DEFAULT '[]',
                resolution_mode TEXT NOT NULL DEFAULT 'Needs Human Review',
                final_reply TEXT,
                resolved_at TEXT
            )
            """
        )
        existing = {
            row["name"] for row in connection.execute("PRAGMA table_info(tickets)")
        }
        added = set()
        for column, definition in _NEW_COLUMNS.items():
            if column not in existing:
                connection.execute(f"ALTER TABLE tickets ADD COLUMN {column} {definition}")
                added.add(column)
        if added:
            connection.execute(
                """
                UPDATE tickets SET resolution_mode = CASE
                    WHEN needs_human_escalation = 1 OR urgency = 'High' THEN 'Escalated'
                    ELSE 'Needs Human Review'
                END
                """
            )
            connection.execute(
                """
                UPDATE tickets
                SET final_reply = suggested_reply
                WHERE status = 'Resolved' AND final_reply IS NULL
                """
            )
            connection.execute(
                """
                UPDATE tickets
                SET resolved_at = created_at
                WHERE status = 'Resolved' AND resolved_at IS NULL
                """
            )
        count = connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        if count == 0:
            now = datetime.now(timezone.utc)
            for index, sample in enumerate(_SAMPLE_TICKETS):
                values = dict(sample)
                values["created_at"] = (now - timedelta(hours=index * 3)).isoformat()
                _apply_routing(values)
                _insert_ticket(connection, values)


def _apply_routing(values: dict[str, Any]) -> None:
    if (
        values["confidence_score"] >= 90
        and values["urgency"] == "Low"
        and not values["needs_human_escalation"]
    ):
        values.update(
            status="Resolved",
            resolution_mode="Auto-Resolved",
            final_reply=values["suggested_reply"],
            resolved_at=datetime.now(timezone.utc).isoformat(),
    )
    elif values["needs_human_escalation"] or values["urgency"] == "High":
        values.update(
            status="Open",
            resolution_mode="Escalated",
            final_reply=None,
            resolved_at=None,
        )
    else:
        values.update(
            status="Open",
            resolution_mode="Needs Human Review",
            final_reply=None,
            resolved_at=None,
        )


def _insert_ticket(connection: sqlite3.Connection, values: dict[str, Any]) -> int:
    stored = dict(values)
    stored["needs_human_escalation"] = int(stored["needs_human_escalation"])
    stored["cited_sources"] = json.dumps(stored.get("cited_sources", []))
    stored["cited_snippets"] = json.dumps(stored.get("cited_snippets", []))
    cursor = connection.execute(
        """
        INSERT INTO tickets (
            customer_name, customer_email, message, category, urgency, sentiment,
            summary, suggested_reply, needs_human_escalation, status, created_at,
            confidence_score, cited_sources, cited_snippets, resolution_mode,
            final_reply, resolved_at
        ) VALUES (
            :customer_name, :customer_email, :message, :category, :urgency, :sentiment,
            :summary, :suggested_reply, :needs_human_escalation, :status, :created_at,
            :confidence_score, :cited_sources, :cited_snippets, :resolution_mode,
            :final_reply, :resolved_at
        )
        """,
        stored,
    )
    return int(cursor.lastrowid)


def _ticket_values(ticket: TicketCreate, result: TriageResult) -> dict[str, Any]:
    values = result.model_dump()
    values.update(
        customer_name=ticket.customer_name,
        customer_email=ticket.customer_email,
        message=ticket.message,
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    _apply_routing(values)
    return values


def create_ticket(ticket: TicketCreate, result: TriageResult) -> TicketResponse:
    return create_tickets([(ticket, result)])[0]


def create_tickets(
    tickets: list[tuple[TicketCreate, TriageResult]],
) -> list[TicketResponse]:
    values_to_insert = [_ticket_values(ticket, result) for ticket, result in tickets]
    with _connection() as connection:
        ticket_ids = [_insert_ticket(connection, values) for values in values_to_insert]
        rows = [
            connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
            for ticket_id in ticket_ids
        ]
    return [_ticket_from_row(row) for row in rows]


def list_tickets(
    status: Optional[str] = None,
    urgency: Optional[str] = None,
    resolution_mode: Optional[str] = None,
) -> list[TicketResponse]:
    clauses = []
    parameters = []
    if status is not None:
        clauses.append("status = ?")
        parameters.append(status)
    if urgency is not None:
        clauses.append("urgency = ?")
        parameters.append(urgency)
    if resolution_mode is not None:
        clauses.append("resolution_mode = ?")
        parameters.append(resolution_mode)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connection() as connection:
        rows = connection.execute(
            f"SELECT * FROM tickets {where} ORDER BY created_at DESC, id DESC",
            parameters,
        ).fetchall()
    return [_ticket_from_row(row) for row in rows]


def resolve_ticket(
    ticket_id: int,
    final_reply: Optional[str] = None,
) -> Optional[TicketResponse]:
    resolved_at = datetime.now(timezone.utc).isoformat()
    with _connection() as connection:
        cursor = connection.execute(
            """
            UPDATE tickets
            SET status = 'Resolved',
                final_reply = COALESCE(?, final_reply, suggested_reply),
                resolved_at = ?
            WHERE id = ?
            """,
            (final_reply, resolved_at, ticket_id),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return _ticket_from_row(row)


def _ticket_from_row(row: sqlite3.Row) -> TicketResponse:
    values = dict(row)
    values["needs_human_escalation"] = bool(values["needs_human_escalation"])
    values["cited_sources"] = json.loads(values["cited_sources"])
    values["cited_snippets"] = json.loads(values["cited_snippets"])
    return TicketResponse(**values)
