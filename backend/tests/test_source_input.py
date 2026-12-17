import pytest

from app.accounts.service import AccountError
from app.subscriptions.probe import SourceProbe
from app.importing.browser import BrowserCapture
from app.importing.fetch import FetchResult
from test_source_verification import prepared


URL='https://mp.weixin.qq.com/s/synthetic-input'
NAME='合成教育公众号'


class Reader:
    def read(self,url,budget):
        html=f'<h1>活动通知</h1><a id="js_name">{NAME}</a><div id="js_content">学生报名活动</div>'
        return BrowserCapture(url,html.encode(),'text/html',title='活动通知')


def test_link_only_identifies_name_persists_candidate_and_is_idempotent(tmp_path):
    service,verifier,owner=prepared(tmp_path,None)
    verifier.probe=SourceProbe(lambda:service.catalog,browser_reader=Reader())
    item=service.submit(owner,'',URL,'只给文章链接')['requests'][0]
    assert item['name'] and '合成' not in item['name']
    assert verifier.run_once()
    item=service.requests(owner)['requests'][0]
    assert item['name']==NAME and item['url']==URL and item['registration_ready']
    repeated=service.submit(owner,'',URL,'')['requests']
    assert len(repeated)==1 and repeated[0]['id']==item['id']
    with service.accounts.connect() as db:db.execute("UPDATE users SET role='admin' WHERE id=?",(owner,))
    assert service.approve(item['id'],owner)['requests'][0]['candidate']['name']==NAME


def test_empty_input_is_rejected_and_known_link_can_identify_existing_source(tmp_path):
    service,verifier,owner=prepared(tmp_path,None)
    with pytest.raises(AccountError):service.submit(owner,'','','')
    verifier.probe=SourceProbe(lambda:service.catalog,browser_reader=object())
    service.submit(owner,'','https://sges.sysu.edu.cn/','')
    verifier.run_once();item=service.requests(owner)['requests'][0]
    assert item['name']=='中山大学遥感科学与技术学院'
    assert item['status']=='awaiting_confirmation'


def test_name_search_can_use_a_public_article_and_persist_its_verified_link(tmp_path):
    class Search:
        def fetch(self,url,budget):
            return FetchResult(url,f'<title>搜索</title><a href="{URL}">活动通知</a>'.encode(),'text/html')
    service,verifier,owner=prepared(tmp_path,None)
    verifier.probe=SourceProbe(lambda:service.catalog,fetcher=Search(),browser_reader=Reader())
    service.submit(owner,NAME,'','')
    assert verifier.run_once()
    item=service.requests(owner)['requests'][0]
    assert item['name']==NAME and item['url']==URL
    assert item['registration_ready'] and item['verification']['state']=='needs_review'


def test_unresolved_link_remains_a_link_request_without_inventing_a_name(tmp_path):
    from app.importing.fetch import FetchError
    class Blocked:
        def read(self,*args):raise FetchError('access_challenge','challenge')
    service,verifier,owner=prepared(tmp_path,None)
    verifier.probe=SourceProbe(lambda:service.catalog,browser_reader=Blocked())
    item=service.submit(owner,'',URL,'')['requests'][0]
    verifier.run_once();result=service.requests(owner)['requests'][0]
    assert result['verification']['state']=='limited' and not result['registration_ready']
    with service.accounts.connect() as db:
        assert db.execute('SELECT name FROM source_requests WHERE id=?',(item['id'],)).fetchone()[0]==''


def test_link_without_publisher_does_not_claim_matching_names(tmp_path):
    class NoPublisher:
        def read(self,url,budget):return BrowserCapture(url,b'<div id="js_content">article</div>','text/html')
    service,verifier,owner=prepared(tmp_path,None)
    verifier.probe=SourceProbe(lambda:service.catalog,browser_reader=NoPublisher())
    service.submit(owner,'',URL,'');verifier.run_once()
    item=service.requests(owner)['requests'][0]
    assert not item['registration_ready']
    assert '一致' not in item['verification']['message']


def test_link_only_is_not_forced_to_reuse_an_old_incorrect_name(tmp_path):
    service,verifier,owner=prepared(tmp_path,None)
    verifier.probe=SourceProbe(lambda:service.catalog,browser_reader=Reader())
    old=service.submit(owner,'填错的名称',URL,'')['requests'][0]
    verifier.run_once()
    service.submit(owner,'',URL,'');verifier.run_once()
    items=service.requests(owner)['requests']
    assert any(r['name']==NAME and r['registration_ready'] for r in items)
    assert any(r['id']==old['id'] and r['name']=='填错的名称' for r in items)
