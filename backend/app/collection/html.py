import hashlib
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from datetime import date
from urllib.parse import urljoin, urlsplit, urlunsplit, parse_qsl, urlencode
from app.sources import _public_url, PublicDataError
from app.importing.public import public_url as public_evidence_url

# Reuse existing offline readers; neither imports credentials nor performs HTTP.
SCRIPTS = Path(__file__).resolve().parents[3] / 'scripts'
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from inspect_public_notice import inspect
from prepare_public_input import prepare


def canonical_article(value, source):
    if not isinstance(value, str) or '\\' in value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError('url_not_allowed')
    parsed = urlsplit(urljoin(source.list_url, value))
    if parsed.scheme not in {'http', 'https'} or parsed.username or parsed.password or parsed.port not in {None, 443}:
        raise ValueError('url_not_allowed')
    internal = not source.wechat_only and parsed.hostname == source.host and re.fullmatch(source.article_pattern, parsed.path)
    wechat = source.allow_wechat and parsed.hostname == 'mp.weixin.qq.com' and re.fullmatch(r'/s/[A-Za-z0-9_-]{5,100}', parsed.path)
    if source.allow_wechat and parsed.hostname=='mp.weixin.qq.com' and parsed.path=='/s':
        pairs=parse_qsl(parsed.query,keep_blank_values=True,max_num_fields=50)
        required=('__biz','mid','idx','sn')
        fields={key:value for key,value in pairs if key in required}
        if (all(sum(key==wanted for key,_ in pairs)==1 for wanted in required)
                and re.fullmatch(r'[A-Za-z0-9+/=]{1,200}',fields['__biz'])
                and re.fullmatch(r'[0-9]{1,20}',fields['mid']) and re.fullmatch(r'[0-9]{1,3}',fields['idx'])
                and re.fullmatch(r'[a-fA-F0-9]{32}',fields['sn'])):
            return urlunsplit(('https','mp.weixin.qq.com','/s',urlencode([(key,fields[key]) for key in required]),''))
    if not (internal or wechat):
        raise ValueError('url_not_allowed')
    return urlunsplit(('https', parsed.hostname, parsed.path, '', ''))


class Links(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.source, self.urls = source, []
        self.stack = []
        self.active = 0 if source.list_class is None else None

    def handle_starttag(self, tag, attrs):
        if tag not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:
            self.stack.append(tag)
        if self.source.list_class and self.source.list_class in dict(attrs).get('class','').split() and self.active is None:
            self.active = len(self.stack)
        if tag != 'a' or self.active is None:
            return
        try:
            url = canonical_article(dict(attrs).get('href'), self.source)
        except (ValueError, TypeError):
            return
        if url not in self.urls:
            self.urls.append(url)

    def handle_endtag(self,tag):
        if tag not in self.stack:return
        index=len(self.stack)-1-self.stack[::-1].index(tag)
        self.stack=self.stack[:index]
        if self.active is not None and len(self.stack)<self.active:self.active=None


def public_resource(url):
    try:
        parsed=urlsplit(_public_url(url))
        return urlunsplit((parsed.scheme,parsed.netloc,parsed.path,'',''))
    except (ValueError,TypeError,PublicDataError):
        return None


def discover(html, source):
    parser = Links(source)
    parser.feed(html)
    return parser.urls


class WechatFields(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.active=None
        self.fields={'js_name':[],'publish_time':[]}
        self.stack=[]
    def handle_starttag(self,tag,attrs):
        if tag not in {'br','img','input','meta','link','hr','wbr','source'}:self.stack.append(tag)
        key=dict(attrs).get('id')
        if key in self.fields:self.active=(key,len(self.stack))
    def handle_endtag(self,tag):
        if tag not in self.stack:return
        index=len(self.stack)-1-self.stack[::-1].index(tag);self.stack=self.stack[:index]
        if self.active and len(self.stack)<self.active[1]:self.active=None
    def handle_data(self,text):
        if self.active:self.fields[self.active[0]].append(text)


def website_input(html, body, url, source, publication=None):
    if source.web_profile:
        from html import escape
        from app.collection.university import header_fields
        title,published=header_fields(html,source.web_profile)
        header=('<h1>'+escape(title)+'</h1>' if title else '')+('<span>发布日期：'+published+'</span>' if published else '')
        result=prepare(header,body,url)
        result['metadata']['normalized_html_sha256']=hashlib.sha256(html.encode('utf-8')).hexdigest()
        return result
    scoped = source.host in {'sges.sysu.edu.cn', 'ise.sysu.edu.cn'} and urlsplit(url).hostname == source.host
    electronics = source.host == 'sece.sysu.edu.cn' and urlsplit(url).hostname == source.host
    result = prepare(html, body, url, heading_class='article-title' if scoped else None,
                     publication_class='article-date' if scoped else None,
                     publication_exclude_class='cont' if electronics else None)
    if (electronics and publication
            and publication.get('source_url') == source.list_url and publication.get('article_url') == url):
        published = publication.get('published_date')
        try:
            if date.fromisoformat(published).isoformat() != published:
                raise ValueError('invalid_publication_date')
        except (ValueError, TypeError):
            return result
        result['metadata']['published_date'] = published
        result['metadata']['publication_evidence'] = publication
        header, body = result['text'].split('\n\n', 1)
        header = '\n'.join(line for line in header.splitlines() if not line.startswith('发布日期：'))
        result['text'] = header + '\n发布日期：' + published + '\n发布日期来源：' + source.list_url + '\n\n' + body
    return result


def article_input(html, url, source, *, publication=None):
    wechat = urlsplit(url).hostname == 'mp.weixin.qq.com'
    account=None
    published=None
    if source.wechat_only and not wechat:raise ValueError('wechat_only')
    if wechat:
        parser=WechatFields();parser.feed(html)
        account=''.join(parser.fields['js_name']).strip() or None
        if source.expected_account:
            if not account:raise ValueError('account_unverified')
            if account!=source.expected_account:raise ValueError('account_mismatch')
        raw_date=''.join(parser.fields['publish_time']).strip()
        match=re.match(r'^(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})(?:日|\s|$)',raw_date)
        if match:
            try:published=date(*map(int,match.groups())).isoformat()
            except ValueError:pass
    if source.web_profile and not wechat:
        from app.collection.university import body_inventory
        report,_=body_inventory(html,url,source.web_profile)
    else:
        report = inspect(html, url, root_id='js_content' if wechat else None,
                         body_class=source.body_class if not wechat else None,
                         block_plugin=None if wechat or source.body_class else 'entity_field:node:body')
    if not report['body_found'] or (not report['text'].strip() and not report['media']):
        raise ValueError('body_unavailable')
    unread = list(report['media'])
    # Files may be outside the body container (Drupal separate attachment field).
    unread += [entry for entry in report['page_links'] if re.search(r'\.(?:pdf|docx?|xlsx?|zip|rar|pptx?)(?:[?#]|$)', entry['url'], re.I)]
    sanitized=[{**r,'url':public_resource(r['url'])} for r in unread]
    unique = {(r['url'], r.get('kind', 'attachment')): r for r in sanitized}
    result = prepare(html, report['text'], url) if wechat else website_input(html, report['text'], url, source, publication)
    if wechat:
        result['metadata']['published_date']=published
        header,body=result['text'].split('\n\n',1)
        header='\n'.join(line for line in header.splitlines() if not line.startswith('发布日期：'))
        result['text']=header+('\n发布日期：'+published if published else '')+'\n\n'+body
    if not result['metadata']['original_title']:
        raise ValueError('title_unavailable')
    scope = '\n\n读取范围：仅网页正文；链接、附件、图片和视频未自动核读。'
    if source.web_profile and not report['text'].strip():scope+='\n正文仅含图片或媒体，尚未核读，未取得可直接阅读的正文文字。'
    if unique:
        scope += '\n尚未读取的资源：\n' + '\n'.join(r['url'] or '资源地址未公开' for r in unique.values())
    body_links=sorted(set(public_evidence_url(r['url']) for r in report['links']))
    if body_links:scope+='\n正文链接清单（尚未核读）：\n'+'\n'.join(body_links)
    result['text'] += scope
    result['metadata'].update({
        'publisher': account or source.name, 'http_status': 200, 'full_read_verified': False,
        'channel':'wechat' if wechat else 'official_website',
        'body_text_available':bool(report['text'].strip()),
        'content_state':'text_with_gaps' if report['text'].strip() and unique else 'text_only' if report['text'].strip() else 'media_only',
        'body_link_identities':body_links,
        'unread_resources': list(unique.values()), 'coverage': 'web_body_only',
        'raw_sha256': hashlib.sha256(html.encode('utf-8')).hexdigest(),
        'input_text_sha256': hashlib.sha256(result['text'].encode('utf-8')).hexdigest(),
        'html_snapshot_encoding':'utf-8','html_snapshot_is_reencoded':True,
        'html_snapshot_kind':'rendered_article_fragment' if wechat else 'decoded_web_page',
    })
    result['html'] = html
    return result
