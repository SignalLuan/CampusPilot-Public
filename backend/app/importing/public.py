"""Safe, consistent local API projection; original evidence remains in the journal."""
import re
from urllib.parse import urlsplit,urlunsplit,unquote_plus
from app.sources import _public_url,PublicDataError
from app.importing.activity import uncovered_dated_units

SECRET_KEYS={'token','access_token','api_key','password','secret','signature','sig','authorization','key'}


def public_text(value):
    return re.sub(r'(?:https?://|file://)[^\s<>"\']+',lambda m:public_url(m.group()),value)

def public_url(value):
    try:
        parsed=urlsplit(_public_url(value))
        query='&'.join(part for part in parsed.query.split('&') if unquote_plus(part.split('=',1)[0]).lower() not in SECRET_KEYS)
        return urlunsplit((parsed.scheme,parsed.netloc,parsed.path,query,parsed.fragment))
    except (ValueError,TypeError,PublicDataError):return '资源地址未公开'

def _date_gaps(report,activity):
    """Dated lines the report never cited, so a missing exam date stays visible.

    Read-only: the stored report is not rewritten. The lines come from the same bounded
    units the report was built from and stay verbatim, so no year or timezone is invented.
    """
    if not isinstance(activity,dict) or activity.get('status')!='ready':return activity
    try:gaps=uncovered_dated_units(report)
    except (OSError,ValueError,AttributeError):return activity
    if not gaps:return activity
    activity['uncovered_dates']=gaps
    activity['warnings']=list(activity.get('warnings') or [])+[
        f'原文另有 {len(gaps)} 处日期未归入任何栏目，已逐字列在「时间与地点」末尾，用途请核对原文。']
    return activity

def public_report(report):
    def walk(value,key=None):
        if isinstance(value,dict):return {k:walk(v,k) for k,v in value.items()}
        if isinstance(value,list):return [walk(v,key) for v in value]
        if isinstance(value,str):
            if key in {'url','source_url'}:return public_url(value)
            return public_text(value)
        return value
    payload=report.model_dump(mode='json')
    payload['activity']=_date_gaps(report,payload.get('activity'))
    return walk(payload)
