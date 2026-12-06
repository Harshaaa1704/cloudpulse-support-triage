import asyncio
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import BackgroundTasks, HTTPException
from starlette.datastructures import UploadFile

from backend import database, main
from backend.schemas import TriageResult


class BulkApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_path = database.DATABASE_PATH
        self._temporary_directory = tempfile.TemporaryDirectory()
        database.DATABASE_PATH = Path(self._temporary_directory.name) / "bulk.db"
        database.initialize_database()
        self.result = TriageResult(
            category="How-To",
            urgency="Low",
            sentiment="Neutral",
            summary="The customer asks for plan limits.",
            suggested_reply="Starter allows 60 requests per minute.",
            needs_human_escalation=False,
            confidence_score=50,
        )

    def tearDown(self) -> None:
        database.DATABASE_PATH = self._original_path
        self._temporary_directory.cleanup()

    def test_bulk_csv_triages_and_persists_each_row(self) -> None:
        csv_content = (
            "customer_name,customer_email,message\n"
            "Alex One,one@example.com,Question about API rate limits\n"
            "Alex Two,two@example.com,Question about support policy\n"
        )
        upload = UploadFile(
            filename="tickets.csv",
            file=io.BytesIO(csv_content.encode("utf-8")),
        )
        with patch.object(main.triage_engine, "analyze_ticket", return_value=self.result) as analyze:
            created = asyncio.run(
                main.bulk_tickets(BackgroundTasks(), upload)
            )

        self.assertEqual(len(created), 2)
        self.assertEqual(analyze.call_count, 2)
        self.assertEqual(len(database.list_tickets()), 10)

    def test_bulk_csv_rejects_missing_required_columns_before_triage(self) -> None:
        upload = UploadFile(
            filename="invalid.csv",
            file=io.BytesIO(b"name,email\nAlex,alex@example.com\n"),
        )
        with patch.object(main.triage_engine, "analyze_ticket") as analyze:
            with self.assertRaises(HTTPException) as raised:
                asyncio.run(main.bulk_tickets(BackgroundTasks(), upload))

        self.assertEqual(raised.exception.status_code, 422)
        analyze.assert_not_called()
        self.assertEqual(len(database.list_tickets()), 8)


if __name__ == "__main__":
    unittest.main()
