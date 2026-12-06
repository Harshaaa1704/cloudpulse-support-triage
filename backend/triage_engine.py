import os
import logging
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
import httpx2
from pydantic import ValidationError

from backend.schemas import TicketCreate, TriageResult

load_dotenv()
_API_KEY = os.getenv("GEMINI_API_KEY")
_FAQ_PATH = Path(__file__).resolve().parent.parent / "company_faq.md"
_FAQ = _FAQ_PATH.read_text(encoding="utf-8")
_MODEL = "gemini-2.5-flash"
_LOGGER = logging.getLogger(__name__)

_FALLBACK = {
    "category": "Bug",
    "urgency": "High",
    "sentiment": "Neutral",
    "summary": "Automated fallback triage due to AI service unavailability",
    "suggested_reply": (
        "Thank you for contacting CloudPulse Support. A support specialist will review "
        "your message and follow up as soon as possible."
    ),
    "needs_human_escalation": True,
}


def analyze_ticket(ticket: TicketCreate) -> TriageResult:
    if not _API_KEY:
        _LOGGER.warning("GEMINI_API_KEY is not configured; using fallback triage.")
        return TriageResult(**_FALLBACK)

    prompt = f"""
Act as CloudPulse's Senior Support Triage Lead. Classify the customer ticket and
write a professional suggested reply using only the facts and policies in the FAQ
below. Never invent policies, product capabilities, or commitments. Escalate
(needs_human_escalation=true) whenever the customer is angry, reports service
downtime or data loss, or asks for an exception outside the FAQ. Keep the summary
to one sentence and no more than 120 characters.

FAQ:
{_FAQ}

Customer name: {ticket.customer_name}
Customer email: {ticket.customer_email}
Message:
{ticket.message}
""".strip()

    try:
        client = genai.Client(api_key=_API_KEY)
        response = client.models.generate_content(
            model=_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=TriageResult,
            ),
        )
        if response.parsed is not None:
            return TriageResult.model_validate(response.parsed)
        if response.text:
            return TriageResult.model_validate_json(response.text)
        raise ValueError("Gemini returned no structured triage result.")
    except (
        errors.APIError,
        httpx2.RequestError,
        TimeoutError,
        ConnectionError,
        ValidationError,
        ValueError,
    ) as exc:
        if isinstance(exc, errors.APIError):
            code = getattr(exc, "code", None)
            if code != 429 and not (isinstance(code, int) and 500 <= code < 600):
                raise
        _LOGGER.warning("Gemini triage unavailable; using fallback: %s", exc)
        return TriageResult(**_FALLBACK)
