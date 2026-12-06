import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Optional

from backend.schemas import TicketResponse, TriageResult

DATABASE_PATH = Path(__file__).resolve().parent.parent / "cloudpulse.db"

_SAMPLE_TICKETS = [
    {
        "customer_name": "Maya Chen",
        "customer_email": "maya@example.com",
        "message": "We have had no metrics from our production cluster for 20 minutes. This is causing a serious incident.",
        "category": "Bug",
        "urgency": "High",
        "sentiment": "Angry",
        "summary": "Production cluster metrics have stopped arriving.",
        "suggested_reply": "I'm sorry you're dealing with a production monitoring issue. Please contact Support with the affected monitor and approximate time so the team can investigate.",
        "needs_human_escalation": True,
        "status": "Open",
    },
    {
        "customer_name": "Omar Patel",
        "customer_email": "omar@example.com",
        "message": "I see two identical charges on my latest invoice. Could you confirm what happens next?",
        "category": "Billing",
        "urgency": "Medium",
        "sentiment": "Frustrated",
        "summary": "Customer reports a duplicate subscription charge.",
        "suggested_reply": "Duplicate charges are refunded automatically within 3–5 business days.",
        "needs_human_escalation": False,
        "status": "Open",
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
        "status": "Resolved",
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
        "status": "Resolved",
    },
    {
        "customer_name": "Aisha Johnson",
        "customer_email": "aisha@example.com",
        "message": "Our CPU alert is not arriving. The monitor is enabled, but nothing has appeared in our notification channel.",
        "category": "Bug",
        "urgency": "Medium",
        "sentiment": "Frustrated",
        "summary": "A configured CPU alert is not reaching its notification channel.",
        "suggested_reply": "Please confirm the monitor threshold and evaluation window, then check that the notification destination is configured and reachable. The alert history may show delivery errors. If it continues, contact Support with the monitor name and approximate time.",
        "needs_human_escalation": False,
        "status": "Open",
    },
    {
        "customer_name": "Noah Kim",
        "customer_email": "noah@example.com",
        "message": "Could you add an option to export dashboard reports as scheduled PDFs?",
        "category": "Feature Request",
        "urgency": "Low",
        "sentiment": "Positive",
        "summary": "Customer requests scheduled PDF dashboard exports.",
        "suggested_reply": "Thanks for sharing this request. I've recorded the feedback for the team; we can't confirm availability or a delivery date from the current support information.",
        "needs_human_escalation": False,
        "status": "Open",
    },
    {
        "customer_name": "Sofia Garcia",
        "customer_email": "sofia@example.com",
        "message": "We purchased an annual plan 10 days ago and would like a refund. Is that possible?",
        "category": "Billing",
        "urgency": "Medium",
        "sentiment": "Neutral",
        "summary": "Customer asks about refund eligibility for an annual plan.",
        "suggested_reply": "Annual plans are eligible for a full refund within 14 days of purchase. Your purchase was 10 days ago; contact Support to review the request.",
        "needs_human_escalation": False,
        "status": "Resolved",
    },
    {
        "customer_name": "Daniel Wright",
        "customer_email": "daniel@example.com",
        "message": "I lost access to my account after changing phones and can't complete sign-in.",
        "category": "Account Access",
        "urgency": "High",
        "sentiment": "Frustrated",
        "summary": "Customer cannot sign in after changing phones.",
        "suggested_reply": "I'm sorry you're having trouble accessing your account. The available support information does not cover account recovery; I've flagged this for a support specialist.",
        "needs_human_escalation": True,
        "status": "Open",
    },
]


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
                created_at TEXT NOT NULL
            )
            """
        )
        count = connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        if count == 0:
            now = datetime.now(timezone.utc)
            for index, sample in enumerate(_SAMPLE_TICKETS):
                values = dict(sample)
                values["created_at"] = (now - timedelta(hours=index * 3)).isoformat()
                _insert_ticket(connection, values)


def _insert_ticket(connection: sqlite3.Connection, values: dict) -> int:
    cursor = connection.execute(
        """
        INSERT INTO tickets (
            customer_name, customer_email, message, category, urgency, sentiment,
            summary, suggested_reply, needs_human_escalation, status, created_at
        ) VALUES (
            :customer_name, :customer_email, :message, :category, :urgency, :sentiment,
            :summary, :suggested_reply, :needs_human_escalation, :status, :created_at
        )
        """,
        values,
    )
    return int(cursor.lastrowid)


def create_ticket(
    customer_name: str,
    customer_email: str,
    message: str,
    result: TriageResult,
) -> TicketResponse:
    values = result.model_dump()
    values.update(
        customer_name=customer_name,
        customer_email=customer_email,
        message=message,
        status="Open",
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    with _connection() as connection:
        ticket_id = _insert_ticket(connection, values)
        row = connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return _ticket_from_row(row)


def list_tickets(
    status: Optional[str] = None,
    urgency: Optional[str] = None,
) -> list[TicketResponse]:
    clauses = []
    parameters = []
    if status is not None:
        clauses.append("status = ?")
        parameters.append(status)
    if urgency is not None:
        clauses.append("urgency = ?")
        parameters.append(urgency)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with _connection() as connection:
        rows = connection.execute(
            f"SELECT * FROM tickets {where} ORDER BY created_at DESC, id DESC",
            parameters,
        ).fetchall()
    return [_ticket_from_row(row) for row in rows]


def resolve_ticket(ticket_id: int) -> Optional[TicketResponse]:
    with _connection() as connection:
        cursor = connection.execute(
            "UPDATE tickets SET status = 'Resolved' WHERE id = ?",
            (ticket_id,),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return _ticket_from_row(row)


def _ticket_from_row(row: sqlite3.Row) -> TicketResponse:
    values = dict(row)
    values["needs_human_escalation"] = bool(values["needs_human_escalation"])
    return TicketResponse(**values)
