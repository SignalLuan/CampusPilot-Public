"""Read-only operator-reviewed rules, never model/user supplied policy authority."""
from datetime import datetime,timezone
import json
import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit


class PolicyRegistry:
    def __init__(self,path):self.path=Path(path)

    def revision(self):
        try:
            for path in (self.path,*self.path.parents):
                if path.is_symlink() or path.is_junction():return 'unavailable'
            if not self.path.is_file():return 'none'
            if self.path.stat().st_size>256*1024:return 'unavailable'
            return hashlib.sha256(self.path.read_bytes()).hexdigest()
        except OSError:return 'unavailable'

    def __call__(self,profile,document):
        try:
            for path in (self.path,*self.path.parents):
                if path.is_symlink() or path.is_junction():return None
            if not self.path.is_file() or self.path.stat().st_size>256*1024:return None
            data=json.loads(self.path.read_text(encoding='utf-8'))
            if set(data)!={'version','policies'} or data['version']!=1 or not isinstance(data['policies'],list) or len(data['policies'])>500:return None
            evaluation=profile.get('evaluation',{})
            if any(not isinstance(evaluation.get(k),str) or not evaluation[k].strip() for k in ('school','college','graduation_year')):return None
            title=document.get('title','')
            matches=[];seen=set()
            for rule in data['policies']:
                if not self.valid(rule) or rule['id'] in seen:return None
                seen.add(rule['id'])
                if any(evaluation[k].strip()!=rule[k] for k in ('school','college','graduation_year')):continue
                # A body may mention other competitions or deny applicability.
                # Only an unambiguous event title grants reviewed-rule context.
                if not any(name in title for name in rule['competition_names']):continue
                if re.search(r'无关|不适用|不在.{0,8}范围|非本|取消|撤销|终止',title):continue
                matches.append(rule)
            if len(matches)!=1:return None
            rule=matches[0]
            lead={'conditional':'赛事属于适用认定范围；满足以下条件后可申请，仍须获奖后的实际审核：',
                  'not_counted':'适用规则明确不计入推免加分：',
                  'experience':'适用规则仅支持作为申请经历：'}[rule['effect']]
            return {'status':rule['effect'],'reason':lead+'；'.join(rule['conditions']),
                    'source_url':rule['source_url'],'policy_id':rule['id']}
        except (OSError,ValueError,TypeError,KeyError,AttributeError):return None

    @staticmethod
    def valid(rule):
        if not isinstance(rule,dict) or set(rule)!={'id','school','college','graduation_year','competition_names','effect','conditions','source_url','source_title','verified_at'}:return False
        if any(not isinstance(rule[k],str) or not rule[k].strip() or len(rule[k])>300 for k in ('id','school','college','graduation_year','effect','source_title','verified_at')):return False
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',rule['id']) or rule['effect'] not in {'conditional','not_counted','experience'}:return False
        if not re.fullmatch(r'20\d{2}',rule['graduation_year']):return False
        for key,maximum in (('competition_names',20),('conditions',8)):
            if not isinstance(rule[key],list) or not 1<=len(rule[key])<=maximum or any(not isinstance(v,str) or not v.strip() or len(v)>120 for v in rule[key]):return False
        # No request is made to this URL. Restrict authority to public Chinese
        # university/government/education-service sources reviewed by operator.
        if not isinstance(rule['source_url'],str) or len(rule['source_url'])>2048:return False
        url=urlsplit(rule['source_url']);host=(url.hostname or '').lower()
        if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not (host.endswith(('.edu.cn','.gov.cn')) or host=='yz.chsi.com.cn'):return False
        verified=datetime.fromisoformat(rule['verified_at'])
        return verified.tzinfo is not None and verified<=datetime.now(timezone.utc)
