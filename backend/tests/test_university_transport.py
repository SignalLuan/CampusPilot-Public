from types import SimpleNamespace
from pathlib import Path

import pytest

from app.collection import transport
from app.collection.config import SOURCES


SOURCE=next(s for s in SOURCES if s.id=='public-scut-student')
URL='https://www2.scut.edu.cn/student/2026/1202/c9326a641874/page.htm'


@pytest.mark.parametrize('target,code',[
    ('https://sso.scut.edu.cn/cas/login?service=x','authentication_required'),
    ('https://evil.test/x','redirect_blocked'),
    ('https://sso.scut.edu.cn.evil.test/login','redirect_blocked'),
])
def test_redirects_are_classified_without_following(target,code):
    with pytest.raises(ValueError,match=code):
        transport.NoRedirect().redirect_request(None,None,302,'',{},target)


def fake_curl(monkeypatch, *, status=200, content_type='text/html; charset=utf-8', body=b'<h1>public</h1>', location=None, returncode=0):
    def run(args,**kwargs):
        assert '--location' not in args and '-L' not in args and '-k' not in args and '--insecure' not in args
        assert args[args.index('--max-redirs')+1]=='0'
        assert args[args.index('--max-filesize')+1]=='2000000'
        Path(args[args.index('--output')+1]).write_bytes(body)
        headers=f'HTTP/1.1 {status} status\r\nContent-Type: {content_type}\r\n'
        if location:headers+='Location: '+location+'\r\n'
        Path(args[args.index('--dump-header')+1]).write_bytes((headers+'\r\n').encode())
        return SimpleNamespace(returncode=returncode,stdout=str(status).encode(),stderr=b'not logged')
    monkeypatch.setattr(transport.subprocess,'run',run)
    monkeypatch.setattr(transport.shutil,'which',lambda _: 'curl.exe')


def test_native_https_preserves_unicode_and_bounds(monkeypatch):
    fake_curl(monkeypatch,body='公开通知'.encode())
    assert transport._fetch_curl(URL,SOURCE)=='公开通知'


@pytest.mark.parametrize('kwargs,code',[
    ({'status':302,'location':'https://sso.scut.edu.cn/cas/login'},'authentication_required'),
    ({'status':302,'location':'https://evil.test/'},'redirect_blocked'),
    ({'content_type':'application/pdf'},'html_response_required'),
    ({'body':b'x'*2000001},'response_too_large'),
    ({'content_type':'text/html; charset=utf-16'},'encoding_unsupported'),
    ({'returncode':35},'tls_unavailable'),
])
def test_native_https_rejects_login_redirects_type_size_encoding_and_tls(monkeypatch,kwargs,code):
    fake_curl(monkeypatch,**kwargs)
    with pytest.raises(ValueError,match=code):transport._fetch_curl(URL,SOURCE)


def test_native_transport_never_fetches_cross_source_urls():
    with pytest.raises(ValueError,match='url_not_allowed'):
        transport._fetch_curl('https://evil.test/student/2026/1202/c9326a641874/page.htm',SOURCE)
