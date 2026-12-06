from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TicketCreate(BaseModel):
    customer_name: str = Field(min_length=2)
    customer_email: str
    message: str = Field(min_length=10)


class TriageResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    category: Literal["Bug", "Billing", "Feature Request", "How-To", "Account Access"]
    urgency: Literal["High", "Medium", "Low"]
    sentiment: Literal["Angry", "Frustrated", "Neutral", "Positive"]
    summary: str = Field(max_length=120, description="A one-sentence issue summary.")
    suggested_reply: str = Field(
        description="A professional response grounded strictly in the CloudPulse FAQ."
    )
    needs_human_escalation: bool


class TicketResponse(TriageResult):
    id: int
    customer_name: str
    customer_email: str
    message: str
    status: Literal["Open", "Resolved"]
    created_at: str
