from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Intent = Literal[
    "policy_question", "employee_lookup", "onboarding_status", "equipment_request",
    "subscription_review", "access_request", "ticket_status", "other",
]

# who is asking; never chosen by the model
class CallerContext(BaseModel):
    model_config = ConfigDict(frozen=True)
    employee_id: str
    user_group: Literal["UG_REGULAR", "UG_HR", "UG_IT"]

# what this turn needs
class ContextPlan(BaseModel):
    current_intent: Intent
    subject_employee_id: str | None = None
    relevant_facts: list[str] = Field(default_factory=list)
    active_constraints: list[str] = Field(default_factory=list)
    required_evidence: list[str] = Field(default_factory=list)
    needs_operational_reads: bool

# where a claim comes from
class EvidenceCitation(BaseModel):
    source_path: str
    chunk_id: str
    section: str | None = None

# one retrieved chunk
class Evidence(BaseModel):
    text: str
    citation: EvidenceCitation
    updated_on: date | None = None

class ChecklistItem(BaseModel):
    description: str
    status: Literal["proposed", "pending", "done", "blocked", "unresolved"]
    reason: str | None = None
    evidence: list[EvidenceCitation] = Field(default_factory=list)

# the structured answer
class OnboardingChecklist(BaseModel):
    employee_id: str
    full_name: str
    role: str
    start_date: date
    items: list[ChecklistItem] = Field(default_factory=list)

# the request sent to the webex workflow
class WebexHandoff(BaseModel):
    model_config = ConfigDict(frozen=True)
    caller: CallerContext
    employee_id: str
    system: Literal["Webex"] = "Webex"
    business_reason: str
    idempotency_key: str # same request = same key

# can only be pending, never granted
class PendingAccessResult(BaseModel):
    request_id: str
    status: Literal["pending"] = "pending"
