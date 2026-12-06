import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend import triage_engine
from backend.schemas import TicketCreate, TriageResult


class TriageEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self._original_api_key = triage_engine._API_KEY
        self.ticket = TicketCreate(
            customer_name="Alex Morgan",
            customer_email="alex@example.com",
            message="Our production monitor stopped reporting data.",
        )

    def tearDown(self) -> None:
        triage_engine._API_KEY = self._original_api_key

    def test_missing_key_returns_escalated_fallback(self) -> None:
        triage_engine._API_KEY = None

        result = triage_engine.analyze_ticket(self.ticket)

        self.assertEqual(result.urgency, "High")
        self.assertTrue(result.needs_human_escalation)
        self.assertIn("fallback", result.summary.lower())

    def test_structured_model_result_is_validated(self) -> None:
        expected = TriageResult(
            category="Bug",
            urgency="High",
            sentiment="Frustrated",
            summary="Production monitor stopped reporting.",
            suggested_reply="Please contact Support with the affected monitor and time.",
            needs_human_escalation=True,
        )
        triage_engine._API_KEY = "test-key"

        with patch.object(triage_engine.genai, "Client") as client_class:
            client = client_class.return_value
            client.models.generate_content.return_value = SimpleNamespace(
                parsed=expected,
                text=None,
            )
            result = triage_engine.analyze_ticket(self.ticket)

        self.assertEqual(result, expected)
        client.models.generate_content.assert_called_once()


if __name__ == "__main__":
    unittest.main()
