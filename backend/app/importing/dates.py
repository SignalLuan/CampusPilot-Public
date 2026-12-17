import re
from datetime import date

from .models import DateClaim, DateConflict

PATTERN = re.compile(r"(?:(?P<year>20\d{2})[年/-])?(?P<month>\d{1,2})[月/-](?P<day>\d{1,2})日?")


def purpose(context):
    if any(word in context for word in ("校内", "学院提交", "学校提交")):
        return "campus_submission", "校内提交"
    if any(word in context for word in ("主办方", "赛事报名", "官网报名")):
        return "organizer_registration", "赛事主办方报名"
    if any(word in context for word in ("录取后", "确认参加", "录取确认")):
        return "admission_confirmation", "录取后确认"
    if any(word in context for word in ("活动时间", "比赛时间", "举办时间", "开营")):
        return "event", "活动时间"
    if any(word in context for word in ("截止", "报名")):
        return "application_registration", "报名或提交截止（用途待核验）"
    return "unspecified", "日期用途待核验"


def extract_dates(text, url, resource_id, location):
    claims = []
    for line in text.splitlines():
        for match in PATTERN.finditer(line):
            normalized = None
            try:
                # A leap reference year validates yearless calendar bounds only;
                # it never becomes an inferred source year or normalized date.
                checked = date(int(match['year']) if match['year'] else 2000, int(match['month']), int(match['day']))
            except ValueError:
                continue
            if match['year']:
                normalized = checked.isoformat()
            context = line[max(0, match.start()-36):min(len(line), match.end()+24)]
            kind, label = purpose(context)
            claims.append(DateClaim(kind=kind, label=label, raw_text=context, date=normalized, source_url=url, resource_id=resource_id, source_location=location))
    return claims


def timezone_marker(text):
    if re.search(r"北京时间|中国标准时间|\bCST\b|Asia/Shanghai|UTC\s*\+\s*0?8", text, re.I):
        return "Asia/Shanghai"
    match = re.search(r"\b(EST|EDT|PST|PDT|GMT|UTC(?:\s*[+-]\s*\d{1,2}(?::\d{2})?)?)\b", text, re.I)
    if match:
        return re.sub(r"\s+", "", match.group().upper())
    if "美国东部" in text:
        return "US/Eastern-unspecified"
    return "unspecified"


def conflicts(claims):
    groups = {}
    for claim in claims:
        if claim.date is not None and claim.kind not in ("unspecified", "application_registration", "event"):
            groups.setdefault((claim.kind, timezone_marker(claim.raw_text)), []).append(claim)
    result = []
    for (kind, zone), group in groups.items():
        values = {claim.date for claim in group}
        if len(values) > 1:
            result.append(DateConflict(kind=kind, label=group[0].label, claims=group, explanation="相同用途出现不同日期；保留双方来源，尚未判定正确值。缺年份不补年份。"))
    return result
