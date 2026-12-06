from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class TicketCreate(BaseModel):
    customer_name: str = Field(min_length=2)
    customer_email: str
    message: str = Field(min_length=10)


class TriageDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    category: Literal["Bug", "Billing", "Feature Request", "How-To", "Account Access"]
    urgency: Literal["High", "Medium", "Low"]
    sentiment: Literal["Angry", "Frustrated", "Neutral", "Positive"]
    summary: str = Field(max_length=120, description="A one-sentence issue summary.")
    suggested_reply: str = Field(
        description="A professional response grounded only in retrieved policy excerpts."
    )
    needs_human_escalation: bool
    confidence_score: int = Field(ge=0, le=100)


class TriageResult(TriageDecision):
    cited_sources: list[str] = Field(default_factory=list)
    cited_snippets: list[str] = Field(default_factory=list)
    resolution_mode: Literal[
        "Auto-Resolved", "Needs Human Review", "Escalated"
    ] = "Needs Human Review"
    final_reply: Optional[str] = None
    resolved_at: Optional[str] = None


class TicketResponse(TriageResult):
    id: int
    customer_name: str
    customer_email: str
    message: str
    status: Literal["Open", "Resolved"]
    created_at: str


class ResolveTicketRequest(BaseModel):
    final_reply: Optional[str] = Field(default=None, min_length=1)
