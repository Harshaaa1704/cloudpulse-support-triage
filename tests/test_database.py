import tempfile
import sqlite3
import unittest
from pathlib import Path

from backend import database
from backend.schemas import TicketCreate, TriageResult


class DatabaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_path = database.DATABASE_PATH
        self._temporary_directory = tempfile.TemporaryDirectory()
        database.DATABASE_PATH = Path(self._temporary_directory.name) / "test.db"

    def tearDown(self) -> None:
        database.DATABASE_PATH = self._original_path
        self._temporary_directory.cleanup()

    def test_seed_is_idempotent_and_filters_work(self) -> None:
        database.initialize_database()
        database.initialize_database()

        self.assertEqual(len(database.list_tickets()), 8)
        self.assertEqual(len(database.list_tickets(status="Open")), 5)
        self.assertEqual(len(database.list_tickets(urgency="High")), 2)
        modes = {ticket.resolution_mode for ticket in database.list_tickets()}
        self.assertEqual(
            modes,
            {"Auto-Resolved", "Needs Human Review", "Escalated"},
        )

    def test_create_and_resolve_ticket(self) -> None:
        database.initialize_database()
        result = TriageResult(
            category="Billing",
            urgency="Low",
            sentiment="Neutral",
            summary="Customer asks about an invoice.",
            suggested_reply="Please contact support.",
            needs_human_escalation=False,
            confidence_score=50,
        )

        ticket = database.create_ticket(
            TicketCreate(
                customer_name="Sam Tester",
                customer_email="sam@example.com",
                message="I have a question about my invoice.",
            ),
            result,
        )
        resolved = database.resolve_ticket(ticket.id)

        self.assertEqual(ticket.status, "Open")
        self.assertEqual(ticket.resolution_mode, "Needs Human Review")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.status, "Resolved")
        self.assertEqual(resolved.final_reply, result.suggested_reply)
        self.assertIsNotNone(resolved.resolved_at)
        self.assertIsNone(database.resolve_ticket(-1))

    def test_high_urgency_is_escalated_and_confident_low_urgency_auto_resolves(self) -> None:
        database.initialize_database()
        customer = database.TicketCreate(
            customer_name="Morgan Lee",
            customer_email="morgan@example.com",
            message="Please help investigate our monitoring issue.",
        )
        high_urgency = TriageResult(
            category="Bug",
            urgency="High",
            sentiment="Neutral",
            summary="High urgency issue.",
            suggested_reply="A specialist will investigate.",
            needs_human_escalation=False,
            confidence_score=99,
        )
        low_urgency = high_urgency.model_copy(
            update={"urgency": "Low", "summary": "Policy question answered."}
        )

        escalated = database.create_ticket(customer, high_urgency)
        auto_resolved = database.create_ticket(customer, low_urgency)

        self.assertEqual(escalated.status, "Open")
        self.assertEqual(escalated.resolution_mode, "Escalated")
        self.assertEqual(auto_resolved.status, "Resolved")
        self.assertEqual(auto_resolved.resolution_mode, "Auto-Resolved")
        self.assertEqual(auto_resolved.final_reply, low_urgency.suggested_reply)

    def test_existing_database_is_migrated_without_losing_tickets(self) -> None:
        connection = sqlite3.connect(database.DATABASE_PATH)
        try:
            connection.execute(
                """
                CREATE TABLE tickets (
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
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO tickets VALUES (
                    1, 'Existing User', 'existing@example.com', 'Legacy ticket message',
                    'Billing', 'Low', 'Neutral', 'Old issue summary',
                    'Existing draft reply', 0, 'Resolved', '2025-01-01T00:00:00+00:00'
                )
                """
            )
            connection.commit()
        finally:
            connection.close()

        database.initialize_database()

        ticket = database.list_tickets()[0]
        self.assertEqual(ticket.id, 1)
        self.assertEqual(ticket.status, "Resolved")
        self.assertEqual(ticket.final_reply, "Existing draft reply")
        self.assertIsNotNone(ticket.resolved_at)


if __name__ == "__main__":
    unittest.main()
