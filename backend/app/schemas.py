from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt


class BusinessCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1)


class BusinessCreated(BaseModel):
    id: UUID


class Business(BaseModel):
    id: UUID
    name: str
    role: Literal["owner", "member"]
    created_at: AwareDatetime


class WorkflowEvent(BaseModel):
    """Queue only the reference to the checked business record."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    business_id: UUID
    event_id: UUID
    kind: Literal["customer", "business", "owner", "schedule", "performance"]
    source: str
    occurred_at: AwareDatetime


class ReviewedAction(BaseModel):
    """Reference an immutable version. The worker must recheck its approval."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    business_id: UUID
    action_id: UUID
    draft_id: UUID
    version: PositiveInt
    approval_id: UUID
    account_id: str
    destination: str
    scheduled_at: AwareDatetime
