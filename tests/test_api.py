import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend import main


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
                main.resolve_ticket(-1)
        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
