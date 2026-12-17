"""Explicit, first-match public university templates; never treat page chrome as body."""
import re
from datetime import date
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlsplit

from app.importing.inventory import inspect

SCUT_PUBLIC_HOSTS = frozenset({'news.scut.edu.cn', 'www2.scut.edu.cn'})
VOID = frozenset({'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'})


class FirstElement(HTMLParser):
    def __init__(self, predicate):
        super().__init__(convert_charrefs=True)
        self.predicate=predicate;self.stack=[];self.active=None;self.found=False;self.parts=[]

    def handle_starttag(self, tag, attrs):
        if not self.found and self.predicate(tag, dict(attrs)):
            self.active=len(self.stack);self.found=True
        if self.active is not None:self.parts.append(self.get_starttag_text())
        if tag not in VOID:self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID:self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in VOID or tag not in self.stack:return
        if self.active is not None:self.parts.append('</'+tag+'>')
        index=len(self.stack)-1-self.stack[::-1].index(tag);self.stack=self.stack[:index]
        if self.active is not None and len(self.stack)<=self.active:self.active=None

    def handle_data(self, text):
        if self.active is not None:self.parts.append(escape(text))


def element(html, *, cls=None, attr=None, tag=None):
    def matches(t,a):
        return (tag is None or t==tag) and (cls is None or cls in a.get('class','').split()) and (attr is None or a.get(attr[0])==attr[1])
    parser=FirstElement(matches);parser.feed(html)
    return ''.join(parser.parts) if parser.found else None


def text(fragment, url='https://www.sysu.edu.cn/'):
    return inspect('<body>'+(fragment or '')+'</body>',url)['text']


def profile_for_url(url):
    parsed=urlsplit(url);host=parsed.hostname
    if host=='www.sysu.edu.cn' and re.fullmatch(r'/(?:news/)?info/\d+/\d+\.htm',parsed.path):return 'sysu-news'
    if host in {'jwb.sysu.edu.cn','xsc.sysu.edu.cn'} and re.fullmatch(r'/(?:article|node)/\d+',parsed.path):return 'sysu-drupal'
    if host=='news.scut.edu.cn' and re.fullmatch(r'/\d{4}/\d{4}/c\d+a\d+/page\.htm',parsed.path):return 'scut-news'
    if host=='www2.scut.edu.cn' and re.fullmatch(r'/student/\d{4}/\d{4}/c\d+a\d+/page\.htm',parsed.path):return 'scut-student'
    if host=='www2.scut.edu.cn' and re.fullmatch(r'/youth/\d{4}/\d{4}/c\d+a\d+/page\.htm',parsed.path):return 'scut-youth'
    return None


def login_page(html):
    title=text(element(html,tag='title'))
    return bool(re.search(r'统一身份认证|统一认证|校园登录|CAS.*[Ll]ogin',title))


def body_inventory(html, url, profile):
    if login_page(html):raise ValueError('authentication_required')
    if profile=='sysu-drupal':
        # The same field-body class is also used by footer blocks.
        fragment=element(html,attr=('data-block-plugin-id','entity_field:node:body'))
        if fragment is None:
            article=element(html,cls='node--type-article')
            fragment=element(article,cls='field-body') if article else None
        selector='[data-block-plugin-id="entity_field:node:body"]'
    else:
        cls='v_news_content' if profile=='sysu-news' else 'wp_articlecontent'
        fragment=element(html,cls=cls);selector='.'+cls
    result=inspect('<body>'+fragment+'</body>',url) if fragment is not None else inspect(html,url,root_id='__missing_university_body__')
    # Attachments may live in a separate field, but page images (logos/QRs) are excluded.
    result['page_links']=inspect(html,url,root_id='__inventory_links_only__')['page_links']
    return result,selector


def header_fields(html, profile):
    if login_page(html):raise ValueError('authentication_required')
    classes={
        'sysu-news':('arc-tit','arc-info'),
        'sysu-drupal':('article-title','article-date'),
        'scut-news':('arti-title','arti-update'),
        'scut-youth':('big-title','metas'),
        'scut-student':('title','data'),
    }
    title_class,date_class=classes[profile]
    title_html=element(html,cls=title_class,attr=('frag','窗口121') if profile=='scut-student' else None)
    date_html=element(html,cls=date_class,attr=('frag','窗口122') if profile=='scut-student' else None)
    title=' '.join(text(title_html).split()) or None
    dates=set()
    for match in re.finditer(r'(?<!\d)(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})(?!\d)',text(date_html)):
        try:dates.add(date(*map(int,match.groups())).isoformat())
        except ValueError:dates.add(None)
    published=next(iter(dates)) if len(dates)==1 and None not in dates else None
    return title,published
