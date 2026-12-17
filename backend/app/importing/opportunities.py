"""Owner-only projections. Never supply these documents to the public catalogue."""
import re
from urllib.parse import urlsplit

from app.categories import classify_primary_category
from app.personal.quality import source_complete
from .public import public_text, public_url


def article_identity(url):
    parsed=urlsplit(url)
    return parsed.netloc.lower()+parsed.path.rstrip('/')+('?' + parsed.query if parsed.query else '')


def readable_text(report):
    return '\n'.join([report.body.text]+[r.ocr_text or r.text_excerpt or '' for r in report.resources
                                         if r.read_state in {'text_extracted','reviewed'}])


def imported_documents(service, owner_id=None):
    if owner_id is not None and not re.fullmatch(r'[a-f0-9]{32}',owner_id):
        raise ValueError('invalid_owner')
    with service.lock:
        reports=[report.model_copy(deep=True) for report in service.reports.values()
                 if report.origin=='manual' and report.owner_id==owner_id]
    # A new unread attempt must not hide the previous readable article.
    reports.sort(key=lambda r:(bool(readable_text(r).strip()),r.created_seq or 0,r.created_at,r.id),reverse=True)
    result=[];seen=set()
    for report in reports:
        url=public_url(report.source_url)
        if not url.startswith('https://'):continue
        identity=article_identity(url)
        if identity in seen:continue
        seen.add(identity)
        title=public_text((report.activity.title if report.activity and report.activity.title else report.body.title) or '导入公告 · 标题读取中')[:500]
        text=public_text(readable_text(report))
        result.append(dict(key='imported:'+report.id,id=report.id,title=title,text=text,url=url,
                           href='/import?id='+report.id,primary_category=classify_primary_category(title=title,text=text).value,
                           status=report.status,activity_status=report.activity.status if report.activity else None,
                           content_complete=source_complete({'report':report})))
    return result


def opportunity_cards(documents):
    return [dict(id=d['id'],key=d['key'],title=d['title'],source_url=d['url'],href=d['href'],
                 primary_category=d['primary_category'],status=d['status'],activity_status=d['activity_status']) for d in documents]
