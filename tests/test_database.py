import tempfile
import unittest
from pathlib import Path

from backend import database
from backend.schemas import TriageResult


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

    def test_create_and_resolve_ticket(self) -> None:
        database.initialize_database()
        result = TriageResult(
            category="Billing",
            urgency="Low",
            sentiment="Neutral",
            summary="Customer asks about an invoice.",
            suggested_reply="Please contact support.",
            needs_human_escalation=False,
        )

        ticket = database.create_ticket(
            "Sam Tester",
            "sam@example.com",
            "I have a question about my invoice.",
            result,
        )
        resolved = database.resolve_ticket(ticket.id)

        self.assertEqual(ticket.status, "Open")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.status, "Resolved")
        self.assertIsNone(database.resolve_ticket(-1))


if __name__ == "__main__":
    unittest.main()
