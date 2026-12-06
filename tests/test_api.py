import asyncio
import unittest
from unittest.mock import patch

from fastapi import BackgroundTasks, HTTPException

from backend import main
from backend.schemas import ResolveTicketRequest, TicketResponse


class ApiTests(unittest.TestCase):
    def test_health_is_public(self) -> None:
        self.assertEqual(main.health(), {"status": "ok"})

    def test_operations_api_requires_configured_bearer_token(self) -> None:
        with patch.object(main, "_API_TOKEN", "test-token"):
            main.require_api_token("Bearer test-token")
            with self.assertRaises(HTTPException) as raised:
                main.require_api_token("Bearer wrong-token")
        self.assertEqual(raised.exception.status_code, 401)

        with patch.object(main, "_API_TOKEN", ""):
            with self.assertRaises(HTTPException) as raised:
                main.require_api_token("Bearer test-token")
        self.assertEqual(raised.exception.status_code, 503)

    def test_resolve_returns_not_found_for_unknown_ticket(self) -> None:
        with patch.object(main.database, "resolve_ticket", return_value=None):
            with self.assertRaises(HTTPException) as raised:
                main.resolve_ticket(-1, None)
        self.assertEqual(raised.exception.status_code, 404)

    def test_resolve_passes_agent_reply_to_database(self) -> None:
        expected = TicketResponse(
            id=5,
            customer_name="Agent Test",
            customer_email="agent@example.com",
            message="Please help with a billing question.",
            category="Billing",
            urgency="Low",
            sentiment="Neutral",
            summary="Customer has a billing question.",
            suggested_reply="Draft reply.",
            needs_human_escalation=False,
            confidence_score=45,
            cited_sources=[],
            cited_snippets=[],
            resolution_mode="Needs Human Review",
            final_reply="Agent-edited response.",
            resolved_at="2026-01-01T00:00:00+00:00",
            status="Resolved",
            created_at="2026-01-01T00:00:00+00:00",
        )
        with patch.object(main.database, "resolve_ticket", return_value=expected) as resolve:
            result = main.resolve_ticket(
                5,
                ResolveTicketRequest(final_reply="Agent-edited response."),
            )

        self.assertEqual(result.final_reply, "Agent-edited response.")
        resolve.assert_called_once_with(5, final_reply="Agent-edited response.")

    def test_high_urgency_schedules_webhook_and_logs_when_unconfigured(self) -> None:
        ticket = TicketResponse(
            id=6,
            customer_name="Alert Test",
            customer_email="alert@example.com",
            message="Production is down and needs investigation.",
            category="Bug",
            urgency="High",
            sentiment="Frustrated",
            summary="Production is down.",
            suggested_reply="A specialist will investigate.",
            needs_human_escalation=True,
            confidence_score=90,
            cited_sources=[],
            cited_snippets=[],
            resolution_mode="Escalated",
            status="Open",
            created_at="2026-01-01T00:00:00+00:00",
        )
        tasks = BackgroundTasks()
        main._schedule_escalation_alerts(tasks, [ticket])
        self.assertEqual(len(tasks.tasks), 1)

        with patch.object(main, "_WEBHOOK_URL", ""), self.assertLogs(
            "backend.main", level="INFO"
        ) as captured:
            asyncio.run(main.send_escalation_alert(ticket))
        self.assertIn("Production is down.", captured.output[0])

    def test_webhook_formats_payload_for_slack_and_discord(self) -> None:
        ticket = TicketResponse(
            id=7,
            customer_name="Alert Test",
            customer_email="alert@example.com",
            message="Production is down.",
            category="Bug",
            urgency="High",
            sentiment="Frustrated",
            summary="Production is down.",
            suggested_reply="A specialist will investigate.",
            needs_human_escalation=True,
            confidence_score=90,
            cited_sources=[],
            cited_snippets=[],
            resolution_mode="Escalated",
            status="Open",
            created_at="2026-01-01T00:00:00+00:00",
        )
        posts = []

        class FakeResponse:
            def raise_for_status(self) -> None:
                return None

        class FakeClient:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                return None

            async def post(self, url, json):
                posts.append((url, json))
                return FakeResponse()

        with patch.object(main.httpx2, "AsyncClient", return_value=FakeClient()):
            with patch.object(main, "_WEBHOOK_URL", "https://hooks.slack.com/services/test"):
                asyncio.run(main.send_escalation_alert(ticket))
            with patch.object(
                main,
                "_WEBHOOK_URL",
                "https://discord.com/api/webhooks/test",
            ):
                asyncio.run(main.send_escalation_alert(ticket))

        self.assertIn("text", posts[0][1])
        self.assertIn("content", posts[1][1])
        self.assertIn("urgency: High", posts[0][1]["text"])


if __name__ == "__main__":
    unittest.main()
