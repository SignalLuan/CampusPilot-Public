"""Bounded operator-reviewed award facts, independent of school advancement rules.

No model or request can write this registry. Its initial contents are empty.
"""
import hashlib,json,re
from pathlib import Path
from datetime import datetime,timezone
from urllib.parse import urlsplit

class AwardRegistry:
    def __init__(self,path):self.path=Path(path)

    def _bytes(self):
        if any(p.is_symlink() or p.is_junction() for p in (self.path,*self.path.parents)):return None
        return self.path.read_bytes() if self.path.is_file() and self.path.stat().st_size<=256*1024 else None

    def revision(self):
        try:
            data=self._bytes();return hashlib.sha256(data).hexdigest() if data is not None else 'none'
        except OSError:return 'unavailable'

    @staticmethod
    def valid(row):
        fields={'id','names','issuer','level','grade','stage','scope','status','source_url','source_title','verified_at'}
        if not isinstance(row,dict) or set(row)!=fields:return False
        if any(not isinstance(row[k],str) or not row[k].strip() or len(row[k])>300 for k in fields-{'names','scope'}):return False
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',row['id']):return False
        if row['level'] not in {'college','university','provincial','national','international'} or row['status'] not in {'verified','pending'}:return False
        if re.search(r'校内选拔|院内选拔|校赛|院赛',row['stage']) and row['level'] in {'provincial','national','international'}:return False
        if not isinstance(row['names'],list) or not 1<=len(row['names'])<=20 or any(not isinstance(n,str) or not 2<=len(n)<=120 for n in row['names']):return False
        if not isinstance(row['scope'],dict) or set(row['scope'])-{'school','college','graduation_year','education'}:return False
        if any(not isinstance(v,str) or not v.strip() or len(v)>120 for v in row['scope'].values()):return False
        url=urlsplit(row['source_url']);host=(url.hostname or '').lower()
        if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not host.endswith(('.edu.cn','.gov.cn')):return False
        date=datetime.fromisoformat(row['verified_at'])
        return date.tzinfo is not None and date<=datetime.now(timezone.utc)

    def __call__(self,profile,document):
        try:
            content=self._bytes()
            if content is None:return None
            data=json.loads(content)
            if set(data)!={'version','awards'} or data['version']!=1 or not isinstance(data['awards'],list) or len(data['awards'])>500:return None
            title=document.get('title','');body=document.get('text','');matches=[];seen=set()
            for row in data['awards']:
                if not self.valid(row) or row['id'] in seen:return None
                seen.add(row['id'])
                if row['status']!='verified' or row['level']=='international':continue
                if not any(name in title for name in row['names']) or row['stage'] not in title:continue
                if row['grade'] not in title:continue
                if re.search(r'不适用|取消|撤销|非本|不颁发|无关',title):continue
                if re.search(r'校内选拔|院内选拔|校赛|院赛',title) and not re.search(r'校内选拔|院内选拔|校赛|院赛',row['stage']):continue
                if row['level'] in {'provincial','national','international'} and re.search(r'(?:本次|本轮|当前|本活动).{0,20}(?:校内选拔|院内选拔|校赛|院赛)|不颁发.{0,8}(?:省级|国家级)奖',body):continue
                evaluation=profile.get('evaluation',{})
                if any(evaluation.get(k,'').strip()!=v for k,v in row['scope'].items()):continue
                matches.append(row)
            if len(matches)!=1:return None
            row=matches[0]
            score={'college':2,'university':3,'provincial':4,'national':5}[row['level']]
            return {**row,'score':score,'reason':'已核实资料对应当前奖项层级；参与不等于获奖，升学认定另查学校政策。'}
        except (OSError,ValueError,TypeError,KeyError,AttributeError):return None
