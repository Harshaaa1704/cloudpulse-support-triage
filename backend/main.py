import csv
import io
import logging
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from typing import Literal, Optional
from urllib.parse import urlparse

import httpx2
from dotenv import load_dotenv
from fastapi import (
    BackgroundTasks,
    Body,
    Depends,
    FastAPI,
    File,
    Header,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from google.genai.errors import APIError
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from backend import database, triage_engine
from backend.schemas import ResolveTicketRequest, TicketCreate, TicketResponse

load_dotenv()
_API_TOKEN = os.getenv("CLOUDPULSE_API_TOKEN", "").strip()
_WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip()
_LOGGER = logging.getLogger(__name__)
_MAX_CSV_BYTES = 2 * 1024 * 1024
_MAX_BULK_TICKETS = 100
_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:8501,http://127.0.0.1:8501",
    ).split(",")
    if origin.strip()
]


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.initialize_database()
    yield


app = FastAPI(title="CloudPulse Support Triage API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def require_api_token(authorization: Optional[str] = Header(default=None)) -> None:
    if not _API_TOKEN:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="API access token is not configured.",
        )

    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token, _API_TOKEN):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def _schedule_escalation_alerts(
    background_tasks: BackgroundTasks,
    tickets: list[TicketResponse],
) -> None:
    for ticket in tickets:
        if ticket.resolution_mode == "Escalated" or ticket.urgency == "High":
            background_tasks.add_task(send_escalation_alert, ticket)


async def send_escalation_alert(ticket: TicketResponse) -> None:
    message = (
        f"CloudPulse ticket #{ticket.id}: {ticket.summary} "
        f"(urgency: {ticket.urgency})"
    )
    if not _WEBHOOK_URL:
        _LOGGER.info("Escalation alert for ticket %s: %s", ticket.id, message)
        return

    try:
        hostname = (urlparse(_WEBHOOK_URL).hostname or "").lower()
        payload_key = (
            "content"
            if hostname.endswith(("discord.com", "discordapp.com"))
            else "text"
        )
        async with httpx2.AsyncClient(timeout=8) as client:
            response = await client.post(
                _WEBHOOK_URL,
                json={payload_key: message},
            )
            response.raise_for_status()
    except httpx2.HTTPError:
        _LOGGER.exception("Failed to deliver escalation webhook for ticket %s.", ticket.id)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


def _triage_and_store(ticket: TicketCreate) -> TicketResponse:
    result = triage_engine.analyze_ticket(ticket)
    return database.create_ticket(ticket, result)


def _triage_and_store_batch(
    tickets: list[TicketCreate],
) -> list[TicketResponse]:
    triaged = [(ticket, triage_engine.analyze_ticket(ticket)) for ticket in tickets]
    return database.create_tickets(triaged)


@app.post(
    "/triage",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_token)],
)
def triage(
    ticket: TicketCreate,
    background_tasks: BackgroundTasks,
) -> TicketResponse:
    try:
        created = _triage_and_store(ticket)
    except (APIError, sqlite3.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to triage or save the ticket. Please try again.",
        ) from exc
    _schedule_escalation_alerts(background_tasks, [created])
    return created


@app.post(
    "/tickets/bulk",
    response_model=list[TicketResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_token)],
)
async def bulk_tickets(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
) -> list[TicketResponse]:
    content = await file.read(_MAX_CSV_BYTES + 1)
    if len(content) > _MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="CSV upload exceeds the 2 MB limit.")
    try:
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        required = {"customer_name", "customer_email", "message"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise HTTPException(
                status_code=422,
                detail="CSV must include customer_name, customer_email, and message columns.",
            )
        rows = list(reader)
        if not rows:
            raise HTTPException(status_code=422, detail="CSV contains no ticket rows.")
        if len(rows) > _MAX_BULK_TICKETS:
            raise HTTPException(
                status_code=413,
                detail=f"CSV cannot contain more than {_MAX_BULK_TICKETS} tickets.",
            )
        tickets = []
        for line_number, row in enumerate(rows, start=2):
            try:
                tickets.append(TicketCreate(**row))
            except ValidationError as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid ticket data on CSV line {line_number}.",
                ) from exc
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded.") from exc

    try:
        created = await run_in_threadpool(_triage_and_store_batch, tickets)
    except (APIError, sqlite3.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to triage or save the uploaded tickets.",
        ) from exc
    _schedule_escalation_alerts(background_tasks, created)
    return created


@app.get(
    "/tickets",
    response_model=list[TicketResponse],
    dependencies=[Depends(require_api_token)],
)
def tickets(
    status_filter: Optional[Literal["Open", "Resolved"]] = Query(default=None, alias="status"),
    urgency: Optional[Literal["High", "Medium", "Low"]] = None,
    resolution_mode: Optional[
        Literal["Auto-Resolved", "Needs Human Review", "Escalated"]
    ] = None,
) -> list[TicketResponse]:
    return database.list_tickets(
        status=status_filter,
        urgency=urgency,
        resolution_mode=resolution_mode,
    )


@app.patch(
    "/tickets/{ticket_id}/resolve",
    response_model=TicketResponse,
    dependencies=[Depends(require_api_token)],
)
def resolve_ticket(
    ticket_id: int,
    payload: Optional[ResolveTicketRequest] = Body(default=None),
) -> TicketResponse:
    ticket = database.resolve_ticket(
        ticket_id,
        final_reply=payload.final_reply if payload else None,
    )
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket
