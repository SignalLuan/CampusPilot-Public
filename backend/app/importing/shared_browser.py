"""The same public-article reader is used by manual imports and discovery."""
from app.collection.browser import fetch_wechat_browser
from app.collection.html import WechatFields
from prepare_public_input import HeadingParser
from .browser import BrowserCapture,article_url
from .fetch import FetchError,safe_url

class SharedPublicBrowser:
    prefer_direct=True
    def read(self,url,budget):
        url=safe_url(url)
        if not article_url(url):raise FetchError('url_blocked','仅支持公开微信文章')
        budget.check()
        try:html=fetch_wechat_browser(url)
        except ValueError as error:
            code=str(error)
            message={'wechat_verification_required':'来源要求人工访问验证，未取得正文','wechat_client_required':'该入口要求微信客户端，未取得正文'}.get(code,'公开文章浏览器读取未完成')
            raise FetchError('access_challenge' if code.startswith('wechat_') else 'browser_unavailable',message) from None
        raw=html.encode('utf-8');budget.consume(len(raw))
        headings=HeadingParser();headings.feed(html)
        fields=WechatFields();fields.feed(html)
        title=headings.headings[0] if len(headings.headings)==1 else ''
        return BrowserCapture(url,raw,'text/html; charset=utf-8',title=title,author=''.join(fields.fields['js_name']).strip(),published_at=''.join(fields.fields['publish_time']).strip())
