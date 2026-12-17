from types import SimpleNamespace
from urllib.parse import urlsplit,parse_qs,quote
from app.collection.config import Source
from app.subscriptions.discovery import PublicWechatDiscovery
SOURCE=Source('wx-test','合成公众号','https://mp.weixin.qq.com/s/seed000',allow_wechat=True,list_class=None,expected_account='合成公众号',wechat_only=True)
def test_public_discovery_reads_all_results_and_next_pages_without_article_quota():
    class Fetch:
        def fetch(self,url,budget):
            page=int(parse_qs(urlsplit(url).query).get('page',['1'])[0])
            start=(page-1)*120
            body=''.join(f'<a href="https://mp.weixin.qq.com/s/new{i:04}">文章</a>' for i in range(start,start+120))
            if page==1:body+='<a href="https://weixin.sogou.com/weixin?type=2&amp;query='+quote(SOURCE.name)+'&amp;page=2">下一页</a>'
            return SimpleNamespace(url=url,content=body.encode())
    result=PublicWechatDiscovery(fetcher=Fetch())(SOURCE)
    assert result['state']=='checked'
    assert len(result['urls'])==240
