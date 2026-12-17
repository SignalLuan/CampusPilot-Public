"""Bounded public source checks; readable pages never establish official identity."""
from html.parser import HTMLParser
import re
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from app.accounts.service import AccountError
from app.importing.fetch import Budget, FetchError, FetchResult, decode_entity, public_ip, resolve, transport
from app.importing.browser import article_url
from app.importing.shared_browser import SharedPublicBrowser
from app.subscriptions.service import public_url


class PublicSourceProbe:
    """HTTPS without cookies/proxies; every redirect gets fresh checked and pinned DNS."""

    def __init__(self, *, resolver=resolve, transport=transport):
        self.resolver, self.transport = resolver, transport

    def fetch(self, url, budget=None):
        budget = budget if budget is not None else Budget(
            max_bytes=2 * 1024 * 1024, max_file=2 * 1024 * 1024,
            max_requests=6, max_seconds=20)
        deadline = min(time.monotonic() + 20, budget.started + budget.max_seconds)
        initial_bytes = budget.bytes
        for _ in range(6):
            try:
                url = public_url(url)
                if not url:
                    raise AccountError('invalid_source_request')
                limit = min(2 * 1024 * 1024 - (budget.bytes - initial_bytes),
                            budget.max_file, budget.max_bytes - budget.bytes)
                if limit <= 0:
                    raise FetchError('byte_limit', '公开核查已达到累计体积限制。')
                budget.request()
                if time.monotonic() >= deadline:
                    raise FetchError('time_limit', '公开核查已达到读取时限。')
                addresses = self.resolver(urlsplit(url).hostname)
                budget.check()
                if not addresses or any(not public_ip(ip) for ip in addresses):
                    raise FetchError('private_address', '网址未解析为全部公开地址，已停止核查。')
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise FetchError('time_limit', '公开核查已达到读取时限。')
                # Leave room for the existing transport's connect, TLS and response stages.
                status, headers, content = self.transport(url, addresses[0], limit, min(5, remaining / 3))
                budget.consume(len(content))
                if time.monotonic() >= deadline:
                    raise FetchError('time_limit', '公开核查已达到读取时限。')
                if len(content) > limit:
                    raise FetchError('file_limit', '公开页面超过读取体积限制。')
                if status in (301, 302, 303, 307, 308):
                    location = headers.get('location', '')
                    if not location:
                        raise FetchError('redirect_invalid', '公开页面重定向缺少有效地址。')
                    url = urljoin(url, location)
                    continue
                if status != 200:
                    raise FetchError('http_failed', '公开页面暂时不可读取。')
                content_type = headers.get('content-type', '').split(';', 1)[0].strip().lower()
                if content_type not in ('text/html', 'text/plain', 'application/xhtml+xml'):
                    raise FetchError('content_type', '该链接没有返回可核查的公开文本页面。')
                encoding = headers.get('content-encoding', 'identity').strip().lower() or 'identity'
                if encoding != 'identity':
                    content = decode_entity(content, encoding, min(
                        limit, budget.max_bytes - budget.bytes,
                        2 * 1024 * 1024 - (budget.bytes - initial_bytes)))
                    budget.consume(len(content))
                return FetchResult(url, content, headers.get('content-type', 'text/html'))
            except AccountError:
                raise FetchError('url_blocked', '仅可核查无凭据的公开 HTTPS 域名链接。') from None
            except FetchError:
                raise
            except Exception:
                raise FetchError('fetch_failed', '公开页面读取失败或超时。') from None
        raise FetchError('redirect_limit', '公开页面重定向次数超过核查限制。')


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.publisher, self.text = [], [], []
        self._title = 0
        self._publisher_tag = None
        self._publisher_depth = 0
        self._hidden = 0
        self.article = False
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'a' and attrs.get('href') and len(self.links)<100:self.links.append(attrs['href'])
        if tag in ('script', 'style'):
            self._hidden += 1
        if tag == 'title':
            self._title += 1
        if self._publisher_tag is not None and tag == self._publisher_tag:
            self._publisher_depth += 1
        if attrs.get('id') == 'js_name':
            self._publisher_tag, self._publisher_depth = tag, 1
            self.publisher = []
        if attrs.get('id') == 'js_content':
            self.article = True
        if tag == 'meta' and not self.publisher:
            key = (attrs.get('name') or attrs.get('property') or '').lower()
            if key in ('author', 'og:site_name') and attrs.get('content'):
                self.publisher = [attrs['content']]

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self._hidden = max(0, self._hidden - 1)
        if tag == 'title':
            self._title = max(0, self._title - 1)
        if tag == self._publisher_tag:
            self._publisher_depth -= 1
            if not self._publisher_depth:
                self._publisher_tag = None

    def handle_data(self, data):
        if self._hidden:
            return
        self.text.append(data)
        if self._title:
            self.title.append(data)
        if self._publisher_tag is not None:
            self.publisher.append(data)


def _text(parts):
    return ' '.join(' '.join(parts).split())


def _canonical(url):
    parsed = urlsplit(public_url(url))
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip('/') or '/', parsed.query, ''))


def _outcome(state, message, evidence=None, source_id=None):
    return {'state': state, 'message': message, 'evidence': evidence or [], 'source_id': source_id}


class SourceProbe:
    def __init__(self, catalog, *, fetcher=None, browser_reader=None):
        self.catalog = catalog
        self.fetcher = fetcher if fetcher is not None else PublicSourceProbe()
        self.browser_reader = browser_reader if browser_reader is not None else SharedPublicBrowser()

    def __call__(self, request):
        try:
            name = request.get('name', '').strip()
            url = public_url(request.get('url', ''))
            if (not name and not url) or len(name) > 120:
                return _outcome('failed', '来源名称无效，请补充名称和公开链接。')
            catalog=self.catalog() if callable(self.catalog) else self.catalog
            for source in (list(catalog.values()) if isinstance(catalog,dict) else list(catalog)):
                exact_url = bool(url and _canonical(url) == _canonical(source['url']))
                exact_name = not url and name == source['name']
                if exact_url or exact_name:
                    result=_outcome('verified', '已匹配现有来源目录，请确认后加入关注。',
                                    [{'url': source['url'], 'title': source['name']}], source['id'])
                    if not name:result['identified_name']=source['name']
                    return result
            searching = not url
            target = url or 'https://weixin.sogou.com/weixin?type=2&query=' + quote(name, safe='')
            use_browser = bool(url and urlsplit(url).hostname == 'mp.weixin.qq.com' and article_url(url))
            budget = Budget(max_bytes=2 * 1024 * 1024, max_file=2 * 1024 * 1024,
                            max_requests=6, max_seconds=75 if use_browser else 20)
            response = self.browser_reader.read(url, budget) if use_browser else self.fetcher.fetch(target, budget)
            # Validate even injected adapters' output before exposing evidence links.
            final_url = public_url(response.url)
            try:
                html = response.content.decode('utf-8-sig')
            except UnicodeDecodeError:
                html = response.content.decode('gb18030', errors='replace')
            page = _Page()
            page.feed(html)
            title = (_text(page.title) or getattr(response, 'title', '').strip())[:160] or ('公开搜索页面' if searching else '公开来源页面')
            evidence = [{'url': final_url, 'title': title}]
            text = _text(page.text)
            challenge = any(term in text.lower() for term in
                            ('captcha', '验证码', '安全验证', '访问验证', '环境异常', '访问过于频繁'))
            if challenge and (searching or not page.article):
                if searching:
                    message = '公开名称搜索要求验证或限制访问；请补充官网或公众号文章链接。'
                elif urlsplit(url).hostname == 'mp.weixin.qq.com':
                    message = '已收到公众号文章链接，但微信要求环境验证，暂时无法读取正文和公众号名称。请保留该链接，可稍后重新核验。'
                else:
                    message = '已收到公开链接，但页面要求验证或限制访问，暂时无法读取来源信息。请保留该链接，可稍后重新核验。'
                return _outcome('limited', message, evidence)
            if searching:
                for link in page.links:
                    try:
                        candidate=public_url(urljoin(final_url,link))
                        if urlsplit(candidate).hostname!='mp.weixin.qq.com' or not article_url(candidate):continue
                    except (AccountError,FetchError):continue
                    found=self({'name':name,'url':candidate})
                    hint=found.get('source_hint')
                    known=next((s for s in (list(catalog.values()) if isinstance(catalog,dict) else catalog) if s['id']==found.get('source_id')),None)
                    if (hint and hint.get('name')==name) or (found['state']=='verified' and known and known['name']==name):
                        found['identified_url']=candidate
                        return found
                    break  # At most one browser read per name search.
                return _outcome('needs_link', '本次名称搜索未找到可核验的对应文章。可以直接提供一篇公开文章链接，由系统识别公众号名称。', evidence)
            publisher = _text(page.publisher)
            valid_publisher=bool(publisher and len(publisher)<=120 and not re.search(r'[\x00-\x1f\x7f]',publisher))
            if urlsplit(final_url).hostname == 'mp.weixin.qq.com':
                if not name:
                    message = '已从文章识别公众号名称；公开正文已读取，请核对来源后接入并关注。' if valid_publisher else '已读取公开页面，但暂未识别到有效的公众号名称。可换一篇该公众号的文章链接重试。'
                elif publisher == name:
                    message = '页面公众号名称与申请名称一致；官方身份和持续读取能力仍需核实。'
                elif publisher:
                    message = '页面公众号名称与申请名称不一致，请核对链接和名称；尚未确认官方身份。'
                else:
                    message = '已读取公开页面，但未识别到公众号名称；请补充可核实身份的链接。'
            else:
                message = '已读取提供的公开网页；网页标题不能证明官方身份，仍需核实来源和持续读取能力。'
            result = _outcome('needs_review', message, evidence)
            if use_browser and page.article and valid_publisher and (not name or publisher == name) and final_url == url:
                result['source_hint']={'name':publisher,'url':final_url}
                if not name:result['identified_name']=publisher
            return result
        except AccountError:
            return _outcome('failed', '链接格式无效，请提供公开 HTTPS 官网或公众号文章链接。')
        except FetchError as error:
            if error.code == 'access_challenge':
                message = '微信独立浏览器读取仍要求访问验证，暂未取得正文和公众号名称。请保留已提交链接，可稍后重新核验。'
            else:
                message = '本次公开来源读取未完成，可稍后重新核验；已提交的链接会保留。'
            return _outcome('limited', message)
        except Exception:
            # Do not expose transport errors, local paths, credentials or arbitrary page content.
            return _outcome('limited', '公开核查暂时无法完成；请补充或核对官网、公众号文章链接后重试。')
