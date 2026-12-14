from enum import Enum
from pydantic import BaseModel, Field, ConfigDict, field_validator

class Category(str, Enum):
    billing = "billing"
    bug = "bug"
    feature_request = "feature_request"
    account = "account"
    security = "security"
    other = "other"

class Priority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    urgent = "urgent"

class Ticket(BaseModel):
    id: str
    received_at: str | None = None
    channel: str | None = None
    sender: str | None = Field(default=None, alias="from")
    subject: str = ""
    body: str = ""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")

class TriageResult(BaseModel):
    category: Category
    priority: Priority
    summary: str = Field(min_length=1, max_length=300)
    suggested_reply: str = Field(min_length=1, max_length=1500)
    confidence: float = Field(ge=0.0, le=1.0)
    escalate: bool

class TicketTriage(BaseModel):
    id: str
    category: Category
    priority: Priority
    summary: str
    suggested_reply: str
    confidence: float
    escalate: bool

class ReviewDecision(BaseModel):
    status: str
    edited_reply: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value):
        if value not in {"approved", "rejected"}:
            raise ValueError("status must be approved or rejected")
        return value
