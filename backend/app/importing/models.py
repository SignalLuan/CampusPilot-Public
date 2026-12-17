from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DateClaim(Model):
    kind: str
    label: str
    raw_text: str
    date: str | None
    source_url: str
    resource_id: str | None
    source_location: str


class ImportResource(Model):
    id: str
    url: str
    kind: str
    scope: Literal["body", "attachment", "page"]
    parent_id: str | None = None
    archive_member: str | None = None
    read_state: Literal["discovered", "fetched", "text_extracted", "reviewed", "decorative", "not_relevant", "failed", "blocked", "unsupported"] = "discovered"
    sha256: str | None = None
    text_excerpt: str | None = None
    read_scope: str = "unread"
    gap: str | None = None
    review_method: str | None = None
    pages_total: int | None = None
    pages_read: int | None = None
    ocr_text: str | None = None
    content_role: Literal["text", "decoration", "unknown"] = "unknown"


class ActivityEvidence(Model):
    source_id: str
    excerpt: str


class ActivityItem(Model):
    text: str
    evidence: list[ActivityEvidence]


class ActivitySection(Model):
    id: Literal["overview", "schedule", "eligibility", "materials", "application", "costs", "contact", "rules"]
    title: str
    availability: Literal["provided", "not_stated", "needs_review"]
    items: list[ActivityItem] = Field(default_factory=list)
    key_points: list[ActivityItem] | None = None


class ActivityReport(Model):
    status: Literal["ready", "failed", "unavailable", "pending"]
    title: str | None = None
    summary: str | None = None
    sections: list[ActivitySection] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    method: Literal["deepseek"] | None = None


class Body(Model):
    status: Literal["unread", "read", "failed", "blocked"] = "unread"
    text: str = ""
    sha256: str | None = None
    selector: str | None = None
    reason: str | None = None
    acquisition_method: Literal["bounded_http", "automated_public_browser"] | None = None
    title: str | None = None
    author: str | None = None
    published_at: str | None = None


class Gap(Model):
    resource_id: str | None
    code: str
    description: str


class DateConflict(Model):
    kind: str
    label: str
    claims: list[DateClaim]
    explanation: str


class ImportReport(Model):
    # Persisted privately by ImportService; never serialized into API responses.
    owner_id: str | None = Field(default=None, exclude=True, repr=False, pattern=r'^[a-f0-9]{32}$')
    schema_version: Literal[1] = 1
    id: str
    status: Literal["queued", "running", "finished", "failed", "interrupted"]
    source_url: str
    created_at: str
    # Monotonic creation order for queue recovery; absent in journals saved before it existed.
    created_seq: int | None = None
    # Version recorded at creation, so recovery cannot bind the task to a different revision of the same URL.
    version_fingerprint: str | None = None
    updated_at: str
    classification: Literal["opportunity_notice", "historical_report", "opening_information", "information_notice", "unknown"] = "unknown"
    origin: Literal['manual','automatic'] = 'manual'
    body: Body = Field(default_factory=Body)
    resources: list[ImportResource] = Field(default_factory=list)
    gaps: list[Gap] = Field(default_factory=list)
    date_claims: list[DateClaim] = Field(default_factory=list)
    date_conflicts: list[DateConflict] = Field(default_factory=list)
    coverage_status: Literal["body_unavailable", "needs_review", "reviewed_scope"] = "body_unavailable"
    full_read_verified: Literal[False] = False
    notes: list[str] = Field(default_factory=list)
    activity: ActivityReport | None = None
