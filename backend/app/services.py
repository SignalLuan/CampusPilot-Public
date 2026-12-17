"""Public preview decisions, independent of HTTP and file access."""

from collections.abc import Callable
from datetime import date, datetime, time
from zoneinfo import ZoneInfo
import re

from app.repositories import PublicOpportunityRepository
from app.schemas import Category, Opportunity, OpportunityDetail, OpportunityList, TemporalStatus
from app.categories import classify_primary_category
from app.sources import PublicRecord
from app.search import search_match


SHANGHAI = ZoneInfo("Asia/Shanghai")
Clock = Callable[[], datetime]
APPLICATION_KINDS = frozenset({"application_materials_submission", "application_registration"})


def current_time() -> datetime:
    return datetime.now(SHANGHAI)


def _application_cutoff(deadlines: list[dict]) -> str | None:
    candidates = []
    for deadline in deadlines:
        if deadline["kind"] not in APPLICATION_KINDS:
            continue
        if deadline["normalized_at"] is not None:
            value = deadline["normalized_at"]
            ordering = datetime.fromisoformat(value).astimezone(SHANGHAI)
        elif deadline["date"] is not None:
            value = deadline["date"]
            # Used only for ordering mixed-precision cutoffs, never returned as an
            # invented time. On a tied date, the unknown time stays conservative.
            ordering = datetime.combine(date.fromisoformat(value), time.min, SHANGHAI)
        else:
            continue  # Never infer a missing year from raw text or event dates.
        candidates.append((ordering, value))
    return min(candidates, key=lambda candidate: candidate[0])[1] if candidates else None


def _temporal_status(cutoff: str | None, now: datetime) -> TemporalStatus:
    if cutoff is None:
        return "unknown"
    if "T" in cutoff:
        return "expired" if datetime.fromisoformat(cutoff) <= now else "open"
    cutoff_date = date.fromisoformat(cutoff)
    if cutoff_date == now.date():
        return "unknown"
    return "expired" if cutoff_date < now.date() else "open"


def _deadline_conflict(deadlines: list[dict], review_notes: list[str]) -> bool:
    """Flag explicitly noted reference conflicts, not all multi-stage deadlines."""
    values = {d.get('normalized_at') or d.get('date') for d in deadlines if d['kind'] in APPLICATION_KINDS}
    values.discard(None)
    if len(values) < 2:
        return False
    for note in review_notes:
        for clause in re.split(r'[；;。！？\r\n]',note):
            if re.search(r'(?:未发现|未见|不存在|没有发现|没有出现|无).{0,8}(?:冲突|不一致|矛盾)', clause):
                continue
            if re.search(r'(?:截止|报名期限|申请期限|提交期限).{0,80}(?:不一致|冲突|矛盾)|(?:冲突|不一致|矛盾).{0,80}(?:截止|报名期限|申请期限|提交期限)', clause):
                return True
    return False


class OpportunityService:
    def __init__(self, repository: PublicOpportunityRepository, clock: Clock = current_time):
        self.repository = repository
        self.clock = clock

    def _now(self) -> datetime:
        now = self.clock()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Preview clock must be timezone-aware")
        return now.astimezone(SHANGHAI)

    @staticmethod
    def _summary(record: PublicRecord, now: datetime) -> Opportunity:
        extraction = record.extraction
        conflict = _deadline_conflict(extraction.deadlines,extraction.review_notes)
        cutoff = None if conflict else _application_cutoff(extraction.deadlines)
        title = extraction.title or "标题待核实"
        return Opportunity(
            id=record.id, title=title,
            category=extraction.category_label,
            primary_category=classify_primary_category(title=title, text=record.source.text),
            publisher=extraction.publisher,
            location=extraction.location, published_date=extraction.published_date,
            application_deadline=cutoff,
            deadline_conflict=conflict,
            event_start_date=extraction.event_period["start_date"],
            event_end_date=extraction.event_period["end_date"],
            temporal_status=_temporal_status(cutoff, now), source_url=record.source.url,
            annotation_status="reference_reviewed", model_tested=record.model_tested,
            manual_review_required=True,
            content_summary=record.notice_details.summary if record.notice_details is not None else None,
        )

    def list(self, *, q: str | None = None, category: Category | None = None) -> OpportunityList:
        now = self._now()
        items = []
        query = q or ""
        for record in self.repository.all():
            item = self._summary(record, now)
            searchable = " ".join((item.title, item.publisher or "", item.location or ""))
            match = search_match(query, searchable)
            if not match:
                continue
            if category is not None and item.category != category:
                continue
            items.append((match, item))
        # Stable sort preserves the public snapshot order within each match tier.
        items.sort(key=lambda entry: entry[0], reverse=True)
        items = [item for _, item in items]
        return OpportunityList(items=items, total=len(items), as_of=now.date().isoformat())

    def detail(self, sample_id: str) -> OpportunityDetail | None:
        record = self.repository.get(sample_id)
        if record is None:
            return None
        now = self._now()
        return OpportunityDetail(item=self._summary(record, now), extraction=record.extraction,
                                 source=record.source, notice_details=record.notice_details,
                                 as_of=now.date().isoformat())
