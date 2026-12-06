from contextlib import asynccontextmanager
import os
import secrets
import sqlite3
from typing import Literal, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from google.genai.errors import APIError

from backend import database, triage_engine
from backend.schemas import TicketCreate, TicketResponse

load_dotenv()
_API_TOKEN = os.getenv("CLOUDPULSE_API_TOKEN", "").strip()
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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/triage",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_token)],
)
def triage(ticket: TicketCreate) -> TicketResponse:
    try:
        result = triage_engine.analyze_ticket(ticket)
        return database.create_ticket(
            ticket.customer_name,
            ticket.customer_email,
            ticket.message,
            result,
        )
    except (APIError, sqlite3.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to triage or save the ticket. Please try again.",
        ) from exc


@app.get(
    "/tickets",
    response_model=list[TicketResponse],
    dependencies=[Depends(require_api_token)],
)
def tickets(
    status_filter: Optional[Literal["Open", "Resolved"]] = Query(default=None, alias="status"),
    urgency: Optional[Literal["High", "Medium", "Low"]] = None,
) -> list[TicketResponse]:
    return database.list_tickets(status=status_filter, urgency=urgency)


@app.patch(
    "/tickets/{ticket_id}/resolve",
    response_model=TicketResponse,
    dependencies=[Depends(require_api_token)],
)
def resolve_ticket(ticket_id: int) -> TicketResponse:
    ticket = database.resolve_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket
