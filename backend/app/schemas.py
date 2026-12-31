from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, PositiveInt, StringConstraints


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


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Brand(Input):
    description: Text
    audience: Text
    voice: Text
    goals: str = ""
    facts: dict[str, Text] = Field(default_factory=dict, max_length=100)
    banned_phrases: list[Text] = Field(default_factory=list, max_length=100)
    rules: list[Text] = Field(default_factory=list, max_length=50)
    logo_id: UUID | None = None
    valid_until: AwareDatetime | None = None
    paused: bool = False
    private_message_days: int | None = Field(default=None, ge=1)


class Slot(Input):
    at: AwareDatetime
    score: int = Field(default=1, ge=0, le=100)


class Task(Input):
    kind: Literal["brand", "campaign", "post", "insights", "image", "video"]
    brief: Text
    style: str = Field(default="", max_length=100)
    asset_id: UUID | None = None
    count: int = Field(default=3, ge=1, le=14)
    slots: list[Slot] = Field(default_factory=list, max_length=365)
    auto_generate: bool = False
    lead_hours: int = Field(default=24, ge=1, le=720)
    image_mode: Literal["fast", "quality", "local", "poster"] = "fast"
    narration: str = Field(default="", max_length=1000)


class Revision(Input):
    feedback: Text
    manual_text: Text | None = Field(default=None, max_length=2200)
    asset_id: UUID | None = None


class Approval(Input):
    scheduled_at: AwareDatetime | None = None
    delivery: Literal["manual", "instagram"] = "manual"


class Memory(Input):
    content: Text
    category: Literal["brand", "audience", "community", "performance", "decision"]
    expires_at: AwareDatetime | None = None


class Outcome(Input):
    source_id: UUID
    job_id: UUID | None = None
    metric: Literal["likes", "reach", "shares", "saves", "leads", "orders", "revenue",
                    "resolved", "complaints"]
    value: float = Field(ge=0, allow_inf_nan=False)
    observed_at: AwareDatetime


class Copy(BaseModel):
    text: str = Field(min_length=1, max_length=2200)
    visual_brief: str = ""


class Plan(BaseModel):
    strategy: str
    posts: list[Copy] = Field(min_length=1, max_length=14)


class Check(BaseModel):
    accurate: bool
    follows_policy: bool
    private_or_sensitive: bool
    reason: str


class Analysis(BaseModel):
    summary: str
    actions: list[str]


class BrandSuggestion(BaseModel):
    description: str
    audience: str
    voice: str
    rules: list[str]
