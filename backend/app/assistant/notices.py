"""Resolve fixed site IDs, never a URL or filesystem path supplied by a chat."""
import re

from app.collection.store import CollectionStore
from app.importing.public import public_report,public_text,public_url


class NoticeResolver:
    def __init__(self, repository, coordinator, public_feed=None):
        self.repository,self.coordinator,self.feed=repository,coordinator,public_feed

    @staticmethod
    def metadata(document):
        return {k:document[k] for k in ('key','title','href','url')}

    @staticmethod
    def material(key,title,text,href,url,report=None,published_date=None):
        parts=[{'source_id':'body','kind':'body','text':public_text(text)}];gaps=[]
        if report is not None and getattr(report, 'owner_id', None) is not None:
            report = None
        if report is not None:
            report=public_report(report) if hasattr(report,'model_dump') else report
            for resource in report.get('resources',[]):
                if resource.get('kind')=='video' or resource.get('scope')=='page' and resource.get('kind')=='link':continue
                content=resource.get('ocr_text') or resource.get('text_excerpt')
                if isinstance(content,str) and content.strip():
                    parts.append({'source_id':str(resource.get('id','resource'))[:100],'kind':resource.get('kind','resource'),'text':public_text(content)})
                gaps.append({k:resource.get(k) for k in ('id','kind','read_state','read_scope','gap','pages_total','pages_read')})
        return dict(key=key,title=public_text(title)[:300],text='\n'.join(p['text'] for p in parts),parts=parts,href=href,url=public_url(url),complete=False,
            published_date=str(published_date) if published_date is not None else None,
            gaps=['仅使用已保存正文与可用资源文字；OCR可能有错，未读附件、图示和参与资格仍需核对。',*gaps[:30]])

    def __call__(self,key):
        if not isinstance(key,str) or not re.fullmatch(r'(reference:[A-Za-z0-9_-]{1,80}|collected:[a-f0-9]{32})',key):
            raise ValueError('invalid_notice')
        kind,item_id=key.split(':',1)
        if kind=='reference':
            record=self.repository().get(item_id)
            if not record:raise ValueError('notice_unavailable')
            return self.material(key,record.extraction.title or '标题待核实',record.source.text,
                '/opportunities/'+item_id,record.source.url,published_date=record.extraction.published_date)
        coordinator=self.coordinator
        if coordinator.database.exists():
            row=CollectionStore(coordinator.database,readonly=True).get(item_id)
            if row and row['source_id'] in coordinator.source_ids():
                report=coordinator.imports.get(row.get('report_id')) if row.get('report_id') else None
                return self.material(key,row['title'] or '标题待核实',row['source_text'] or '',
                    '/updates/'+item_id,row['url'],report,row.get('published_date'))
        if self.feed:
            detail=self.feed.detail(item_id)
            provenance=self.feed._provenance().get(item_id)
            if (detail.get('id')==item_id and provenance and provenance[0]==detail.get('url')
                and isinstance(detail.get('source_text'),str)):
                return self.material(key,detail.get('title') or '标题待核实',detail['source_text'],
                    '/updates/'+item_id,detail['url'],detail.get('report'),detail.get('published_date'))
        raise ValueError('notice_unavailable')

    def for_owner(self,key,owner):
        if not isinstance(key,str) or not re.fullmatch(r'imported:[a-f0-9]{32}',key):
            return self(key)
        if not isinstance(owner,str) or not re.fullmatch(r'[a-f0-9]{32}',owner):
            raise ValueError('notice_unavailable')
        report=self.coordinator.imports.get(key.split(':',1)[1])
        if report is None or report.origin!='manual' or report.owner_id!=owner:
            raise ValueError('notice_unavailable')
        # Ownership is checked before projecting resources; public resolver still excludes them.
        return self.material(key,(report.activity.title if report.activity and report.activity.title else report.body.title) or '标题待核实',
            report.body.text,'/import?id='+report.id,report.source_url,public_report(report),report.body.published_at)

    def listing(self,query='',owner=None):
        if not isinstance(query,str) or len(query)>100:raise ValueError('invalid_query')
        result=[]
        for record in self.repository().all():
            result.append(dict(key='reference:'+record.id,title=record.extraction.title or '标题待核实',
                href='/opportunities/'+record.id,url=record.source.url))
        if self.coordinator.database.exists():
            store=CollectionStore(self.coordinator.database,readonly=True)
            for row in store.list_items(source_ids=self.coordinator.source_ids(),limit=10000):
                result.append(dict(key='collected:'+row['id'],title=row['title'] or '标题待核实',href='/updates/'+row['id'],url=row['url']))
        if self.feed:
            provenance=self.feed._provenance()
            for row in self.feed.listing()['items']:
                if row['id'] in provenance and provenance[row['id']][0]==row.get('url'):
                    result.append(dict(key='collected:'+row['id'],title=row.get('title') or '标题待核实',href='/updates/'+row['id'],url=row['url']))
        if owner is not None:
            from app.importing.opportunities import imported_documents
            result=[dict(key=d['key'],title=d['title'],href=d['href'],url=d['url'])
                    for d in imported_documents(self.coordinator.imports,owner)]+result
        unique={}
        for item in result:unique.setdefault(item['url'],item)
        matching=[d for d in unique.values() if not query or query.casefold() in d['title'].casefold()]
        return {'items':matching[:100],'total':len(matching)}
