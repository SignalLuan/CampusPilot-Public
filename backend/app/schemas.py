"""Response types. The existing JSON Schema remains the extraction authority."""

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator
from app.categories import PrimaryCategory
from app.importing.models import ImportReport


Category = Literal["竞赛", "科研招募", "校园活动", "学术夏令营", "学术营", "unknown"]
TemporalStatus = Literal["expired", "open", "unknown"]
DataMode = Literal["reviewed_public_samples"]


class ResponseModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Extraction(ResponseModel):
    """All 18 fields, with nested structures checked by the shared JSON Schema."""

    title: str | None
    publisher: str | None
    category_label: Category
    published_date: str | None
    published_at: str | None
    location: str | None
    capacity: dict[str, Any]
    deadlines: list[dict[str, Any]]
    event_period: dict[str, Any]
    admission_announcement: dict[str, Any]
    eligibility: list[dict[str, Any]]
    required_materials: list[dict[str, Any]]
    other_listed_materials: list[dict[str, Any]]
    application: dict[str, Any]
    costs: dict[str, Any]
    contact: dict[str, Any]
    workload_estimate_hours: float | None
    review_notes: list[str]


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Public notice text must not be blank")
    # Preserve source wording, punctuation and whitespace rather than normalizing.
    return value


ShortNoticeText = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_nonblank)]
SummaryNoticeText = Annotated[str, Field(min_length=1, max_length=1000), AfterValidator(_nonblank)]
LongNoticeText = Annotated[str, Field(min_length=1, max_length=12000), AfterValidator(_nonblank)]
CoverageNoticeText = Annotated[str, Field(min_length=1, max_length=2000), AfterValidator(_nonblank)]
NotStatedField = Literal["application_deadline", "location", "capacity", "costs", "materials", "workload"]


class NoticeModel(ResponseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ContentSummary(NoticeModel):
    location: SummaryNoticeText | None
    schedule: SummaryNoticeText | None
    capacity: SummaryNoticeText | None


class NoticeFact(NoticeModel):
    label: ShortNoticeText
    value: LongNoticeText


class NoticeLink(NoticeModel):
    label: ShortNoticeText
    url: Annotated[str, Field(min_length=1, max_length=4096)]


class NoticeEvidence(NoticeModel):
    excerpt: LongNoticeText


class NoticeItem(NoticeModel):
    title: ShortNoticeText
    facts: list[NoticeFact] = Field(max_length=100)
    links: list[NoticeLink] = Field(max_length=20)
    evidence: list[NoticeEvidence] = Field(min_length=1, max_length=40)


class NoticeSection(NoticeModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9-]{0,99}$")
    title: ShortNoticeText
    items: list[NoticeItem] = Field(min_length=1, max_length=100)


class NoticeCoverage(NoticeModel):
    body_scope: CoverageNoticeText
    unread: list[CoverageNoticeText] = Field(max_length=100)
    omitted: list[CoverageNoticeText] = Field(max_length=100)
    not_stated: list[NotStatedField] = Field(max_length=6)
    contact_status: Literal["published", "not_provided", "redacted", "unknown"]


class NoticeDetails(NoticeModel):
    schema_version: Literal[1]
    summary: ContentSummary
    sections: list[NoticeSection] = Field(min_length=1, max_length=40)
    coverage: NoticeCoverage

    @field_validator("schema_version", mode="before")
    @classmethod
    def require_integer_version(cls, value):
        # bool equals 1 in Python but is not the version integer in this contract.
        if type(value) is not int:
            raise ValueError("Public notice version must be an integer")
        return value

    @model_validator(mode="after")
    def unique_section_ids(self):
        if len({section.id for section in self.sections}) != len(self.sections):
            raise ValueError("Public notice section IDs must be unique")
        return self


class Opportunity(ResponseModel):
    id: str
    title: str
    # The original reviewed extraction value stays as it was; the primary category is an
    # additive, read-only projection shared with the collected notices.
    category: Category
    primary_category: PrimaryCategory
    publisher: str | None
    location: str | None
    published_date: str | None
    application_deadline: str | None
    deadline_conflict: bool = False
    event_start_date: str | None
    event_end_date: str | None
    temporal_status: TemporalStatus
    source_url: str
    annotation_status: Literal["reference_reviewed"]
    model_tested: bool
    manual_review_required: Literal[True]
    content_summary: ContentSummary | None = None


class PublicSource(ResponseModel):
    url: str
    published_date: str | None
    text: str
    inspection: ImportReport | None = None


class Health(ResponseModel):
    status: Literal["ok"] = "ok"
    service: Literal["CampusPilot"] = "CampusPilot"
    mode: Literal["public_sample_preview"] = "public_sample_preview"


class OpportunityList(ResponseModel):
    items: list[Opportunity]
    total: int
    as_of: str
    data_mode: DataMode = "reviewed_public_samples"


class OpportunityDetail(ResponseModel):
    item: Opportunity
    extraction: Extraction
    source: PublicSource
    notice_details: NoticeDetails | None = None
    as_of: str
    data_mode: DataMode = "reviewed_public_samples"
