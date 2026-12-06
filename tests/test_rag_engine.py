import unittest

from backend.rag_engine import retrieve_policy


class RagEngineTests(unittest.TestCase):
    def test_retrieval_returns_relevant_source_and_section_headers(self) -> None:
        chunks = retrieve_policy("Starter API requests per minute", top_k=3)

        self.assertEqual(len(chunks), 3)
        self.assertEqual(chunks[0].source, "api_and_rate_limits.md")
        self.assertEqual(chunks[0].header, "Request limits by plan")

    def test_top_k_must_be_positive(self) -> None:
        with self.assertRaises(ValueError):
            retrieve_policy("billing refund", top_k=0)


if __name__ == "__main__":
    unittest.main()
