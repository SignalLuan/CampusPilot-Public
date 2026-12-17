"""Fixed loopback GET-only public feed; accounts and paid work stay separate."""
import copy
import json
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

from .config import SOURCES
from app.personal.quality import source_complete


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


class SharedPublicFeed:
    def __init__(self,base_url,provenance_path,*,fetch_json=None,clock=time.monotonic):
        parsed=urlsplit(base_url)
        if parsed.scheme!='http' or parsed.hostname not in ('127.0.0.1','localhost','::1') or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment or parsed.port==0:
            raise ValueError('invalid_shared_feed')
        self.base_url=base_url;self.path=Path(provenance_path)
        self.fetch=fetch_json or self._fetch;self.clock=clock
        self.lock=threading.Lock();self.cached=None;self.checked=None;self.details={}

    def _fetch(self,path):
        # Bypass user proxy environment and refuse all redirects. Never forward cookies.
        opener=build_opener(ProxyHandler({}),NoRedirect())
        with opener.open(Request(self.base_url+path,headers={'Accept':'application/json'}),timeout=5) as response:
            data=response.read(8*1024*1024+1)
            if len(data)>8*1024*1024:raise OSError('public_feed_too_large')
            try:result=json.loads(data)
            except (ValueError,UnicodeError):raise OSError('invalid_public_feed') from None
            if not isinstance(result,dict):raise OSError('invalid_public_feed')
            return result

    def listing(self):
        started=self.clock()
        value=self.fetch('/api/v1/updates')
        first=value;items=[];seen=set();expected_total=None;offset=0;size=0
        for _ in range(50):
            batch=value.get('items')
            if not isinstance(batch,list) or len(batch)>200:raise OSError('invalid_public_feed')
            size+=len(json.dumps(value,ensure_ascii=False).encode('utf-8'))
            if size>32*1024*1024 or self.clock()-started>30:raise OSError('public_feed_too_large')
            for item in batch:
                if not isinstance(item,dict) or not re.fullmatch(r'[a-f0-9]{32}',str(item.get('id',''))) or item['id'] in seen:raise OSError('invalid_public_feed')
                seen.add(item['id'])
            items.extend(batch)
            page=value.get('pagination')
            if page is None:
                if offset:raise OSError('invalid_public_feed')
                return value
            if not isinstance(page,dict):raise OSError('invalid_public_feed')
            total=page.get('total');limit=page.get('limit');page_offset=page.get('offset');more=page.get('has_more')
            if (type(total) is not int or total<0 or total>10000 or type(limit) is not int or not 1<=limit<=200
                or type(page_offset) is not int or page_offset!=offset or len(batch)>limit or type(more) is not bool
                or offset+len(batch)>total or more!=(offset+len(batch)<total)
                or (expected_total is not None and expected_total!=total) or (more and not batch)):
                raise OSError('invalid_public_feed')
            expected_total=total
            if not more:return {**first,'items':items,'total':total,'pagination':{'offset':0,'limit':total,'total':total,'has_more':False}}
            offset+=len(batch)
            if self.clock()-started>30:raise OSError('public_feed_too_large')
            value=self.fetch(f'/api/v1/updates?offset={offset}&limit=200')
        raise OSError('public_feed_too_large')

    def detail(self,item_id):
        if not isinstance(item_id,str) or not re.fullmatch(r'[a-f0-9]{32}',item_id):raise ValueError('invalid_notice')
        return self.fetch('/api/v1/updates/'+item_id)

    def _provenance(self):
        for p in (self.path,*self.path.parents):
            if p.is_symlink() or p.is_junction():raise ValueError('path_not_allowed')
        # This URI cannot create a missing database or change live queue metadata.
        with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
            rows=db.execute('SELECT id,url,source_id FROM notices').fetchall()
        allowed={s.id for s in SOURCES}
        return {r[0]:(r[1],r[2]) for r in rows if r[2] in allowed}

    def documents(self):
        with self.lock:
            if self.checked is not None and self.clock()-self.checked<60:
                return copy.deepcopy(self.cached)
            items=self.listing()['items'];provenance=self._provenance()
            if any(not isinstance(i,dict) or not re.fullmatch(r'[a-f0-9]{32}',str(i.get('id',''))) for i in items):raise OSError('invalid_public_feed')
            def load(item):
                tag=(item['id'],item.get('revision'),item.get('report_id'),item.get('updated_at'))
                previous=self.details.get(item['id'])
                detail=previous[1] if previous and previous[0]==tag else self.detail(item['id'])
                if detail.get('id')!=item['id'] or detail.get('url')!=item.get('url') or not isinstance(detail.get('source_text'),str):raise OSError('invalid_public_detail')
                recorded=provenance.get(item['id'])
                sources=[recorded[1]] if recorded and recorded[0]==detail['url'] else []
                document={'key':'collected:'+item['id'],'title':detail.get('title') or '标题待核实','text':detail['source_text'],
                          'url':detail['url'],'href':'/updates/'+item['id'],'source_ids':sources,
                          'content_complete':source_complete(detail)}
                return item['id'],tag,detail,document
            with ThreadPoolExecutor(max_workers=4) as pool:loaded=list(pool.map(load,items))
            self.details={i:(tag,detail) for i,tag,detail,doc in loaded}
            self.cached=[doc for i,tag,detail,doc in loaded];self.checked=self.clock()
            return copy.deepcopy(self.cached)
