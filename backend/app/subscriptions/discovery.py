"""Best-effort paginated public search, with per-request transport bounds."""
import hashlib
from html.parser import HTMLParser
from urllib.parse import quote,urljoin,urlsplit,parse_qs
from app.collection.html import canonical_article
from app.importing.fetch import Budget
from .probe import PublicSourceProbe

class Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.links=[];self.text=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            href=dict(attrs).get('href')
            if href:self.links.append(href)
    def handle_data(self,text):self.text.append(text)

class PublicWechatDiscovery:
    def __init__(self,*,fetcher=None):self.fetcher=fetcher if fetcher is not None else PublicSourceProbe()
    def __call__(self,source):
        urls=[];limited=False;pages=set();visited=set()
        query=source.expected_account or source.name
        target='https://weixin.sogou.com/weixin?type=2&query='+quote(query,safe='')
        def fetch(url):
            # Retain request/redirect/byte/time safety bounds without a quota on articles.
            return self.fetcher.fetch(url,Budget(max_bytes=2*1024*1024,max_file=2*1024*1024,max_requests=6,max_seconds=20))
        def blocked(parser):return any(term in ' '.join(parser.text).lower() for term in ('验证码','安全验证','captcha','访问过于频繁','访问验证'))
        try:
            while target:
                if target in visited:limited=True;break
                visited.add(target);page=fetch(target)
                digest=hashlib.sha256(page.content).digest()
                if digest in pages:limited=True;break
                pages.add(digest)
                parser=Links();parser.feed(page.content.decode('utf-8-sig',errors='replace'))
                if blocked(parser):limited=True;break
                current=int(parse_qs(urlsplit(target).query).get('page',['1'])[0]);next_page=None
                for href in parser.links:
                    value=urljoin(page.url,href)
                    try:
                        parsed=urlsplit(value)
                        if parsed.scheme not in {'http','https'} or parsed.username or parsed.password or parsed.port not in (None,443):continue
                        if parsed.hostname=='weixin.sogou.com' and parsed.path=='/weixin' and parsed.scheme=='https':
                            params=parse_qs(parsed.query)
                            if params.get('query')==[query] and params.get('type')==['2'] and params.get('page')==[str(current+1)]:next_page=value
                            continue
                        if parsed.hostname=='weixin.sogou.com' and parsed.path=='/link' and parsed.scheme=='https':
                            try:redirected=fetch(value)
                            except Exception:limited=True;continue
                            check=Links();check.feed(redirected.content.decode('utf-8-sig',errors='replace'))
                            if blocked(check):limited=True;continue
                            value=redirected.url
                            if urlsplit(value).hostname!='mp.weixin.qq.com':limited=True;continue
                        url=canonical_article(value,source)
                        if urlsplit(url).hostname=='mp.weixin.qq.com' and url not in urls:urls.append(url)
                    except (TypeError,ValueError):continue
                    except Exception:limited=True
                target=next_page
        except Exception:limited=True
        return {'urls':urls,'state':'limited' if limited else 'checked',
                'message':'公开检索受限，保留补查位置并按时重试。' if limited else '已检查可发现的公开文章；公开渠道可能漏推。'}
