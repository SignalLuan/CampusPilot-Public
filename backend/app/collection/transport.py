import re
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from email.parser import BytesParser
from urllib.error import HTTPError
from urllib.parse import urlsplit, urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.collection.html import canonical_article
from app.collection.browser import fetch_wechat_browser


def validate_url(url, source):
    if url == source.list_url:
        return url
    if urlsplit(url).scheme != 'https' or canonical_article(url, source) != url:
        raise ValueError('url_not_allowed')
    return url


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(redirect_code(newurl))


def redirect_code(url):
    return 'authentication_required' if urlsplit(url).hostname in {'sso.scut.edu.cn','cas.sysu.edu.cn','cas.scut.edu.cn'} else 'redirect_blocked'


def _fetch_curl(url,source):
    """Windows native TLS for two configured hosts; bounded GET, no redirects/cookies."""
    validate_url(url,source)
    from app.collection.university import SCUT_PUBLIC_HOSTS
    if urlsplit(url).hostname not in SCUT_PUBLIC_HOSTS:raise ValueError('url_not_allowed')
    exe=shutil.which('curl.exe')
    if not exe:raise ValueError('tls_unavailable')
    with tempfile.TemporaryDirectory(prefix='campuspilot-https-') as folder:
        body=Path(folder)/'body';headers=Path(folder)/'headers'
        args=[exe,'-q','--silent','--show-error','--proto','=https','--max-redirs','0','--max-time','25',
              '--max-filesize','2000000','--user-agent','CampusPilot/0.1 (public campus notice reader)',
              '--header','Accept: text/html','--output',str(body),'--dump-header',str(headers),'--write-out','%{http_code}',url]
        try:
            result=subprocess.run(args,capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            if result.returncode:raise ValueError('response_too_large' if result.returncode==63 else 'tls_unavailable')
            raw_headers=headers.read_bytes()
            if len(raw_headers)>65536:raise ValueError('html_response_required')
            blocks=[b for b in re.split(br'\r?\n\r?\n',raw_headers) if b.startswith(b'HTTP/')]
            if not blocks:raise ValueError('html_response_required')
            head=BytesParser().parsebytes(blocks[-1].split(b'\n',1)[1])
            status=int(result.stdout.decode('ascii').strip())
            if 300<=status<400:raise ValueError(redirect_code(urljoin(url,head.get('Location',''))))
            if status!=200 or head.get_content_type() not in {'text/html','application/xhtml+xml'}:raise ValueError('html_response_required')
            if body.stat().st_size>2000000:raise ValueError('response_too_large')
            raw=body.read_bytes();charset=head.get_content_charset() or 'utf-8'
            if charset.lower() not in {'utf-8','utf8','gb2312','gbk','gb18030'}:raise ValueError('encoding_unsupported')
            return raw.decode(charset)
        except (OSError,subprocess.SubprocessError,UnicodeError):raise ValueError('tls_unavailable') from None


def _fetch_http(url, source):
    validate_url(url, source)
    request = Request(url, headers={'User-Agent': 'CampusPilot/0.1 (public campus notice reader)', 'Accept': 'text/html'})
    with build_opener(NoRedirect).open(request, timeout=25) as response:
        if response.status != 200 or response.headers.get_content_type() not in {'text/html', 'application/xhtml+xml'}:
            raise ValueError('html_response_required')
        raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('response_too_large')
        charset = response.headers.get_content_charset() or 'utf-8'
        if charset.lower() not in {'utf-8', 'utf8', 'gb2312', 'gbk', 'gb18030'}:
            raise ValueError('encoding_unsupported')
        return raw.decode(charset)


def fetch_html(url, source):
    validate_url(url,source)
    if urlsplit(url).hostname=='mp.weixin.qq.com':return fetch_wechat_browser(url)
    if os.name=='nt' and source.web_profile and urlsplit(url).hostname in {'news.scut.edu.cn','www2.scut.edu.cn'}:return _fetch_curl(url,source)
    return _fetch_http(url,source)
