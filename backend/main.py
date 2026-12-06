from contextlib import asynccontextmanager
import sqlite3
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from google.genai.errors import APIError
import httpx

from backend import database, triage_engine
from backend.schemas import TicketCreate, TicketResponse


@asynccontextmanager
async def lifespan(_: FastAPI):
    database.initialize_database()
    yield


app = FastAPI(title="CloudPulse Support Triage API", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/triage", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
def triage(ticket: TicketCreate) -> TicketResponse:
    try:
        result = triage_engine.analyze_ticket(ticket)
        return database.create_ticket(
            ticket.customer_name,
            ticket.customer_email,
            ticket.message,
            result,
        )
    except (APIError, httpx.RequestError, sqlite3.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to triage or save the ticket. Please try again.",
        ) from exc


@app.get("/tickets", response_model=list[TicketResponse])
def tickets(
    status_filter: Optional[Literal["Open", "Resolved"]] = Query(default=None, alias="status"),
    urgency: Optional[Literal["High", "Medium", "Low"]] = None,
) -> list[TicketResponse]:
    return database.list_tickets(status=status_filter, urgency=urgency)


@app.patch("/tickets/{ticket_id}/resolve", response_model=TicketResponse)
def resolve_ticket(ticket_id: int) -> TicketResponse:
    ticket = database.resolve_ticket(ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="Ticket not found.")
    return ticket
