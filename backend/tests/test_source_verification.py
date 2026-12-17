import threading
import time

from app.accounts.service import AccountService
from app.subscriptions.service import SubscriptionService


def prepared(tmp_path,probe):
    from app.subscriptions.verifier import SourceVerificationService
    accounts=AccountService(tmp_path/'accounts.sqlite3')
    owner=accounts.register('student','TestPassword_12345',accounts.issue_invite())['id']
    sources=SubscriptionService(accounts)
    verifier=SourceVerificationService(sources,probe)
    return sources,verifier,owner


def test_submission_wakes_verifier_without_collection_or_page_get(tmp_path):
    called=threading.Event();release=threading.Event()
    def probe(request):
        called.set();assert release.wait(3)
        return {'state':'needs_link','message':'需要公众号文章链接','evidence':[],'source_id':None}
    sources,verifier,owner=prepared(tmp_path,probe)
    verifier.start()
    try:
        item=sources.submit(owner,'未接入的公众号','','')['requests'][0]
        assert item['verification']['state'] in ('queued','checking')
        assert called.wait(2)  # No collector tick and no browser/API read triggers this.
        assert sources.requests(owner)['requests'][0]['verification']['state']=='checking'
        release.set()
        deadline=time.monotonic()+3
        while time.monotonic()<deadline:
            result=sources.requests(owner)['requests'][0]
            if result['verification']['state']=='needs_link':break
            time.sleep(.01)
        assert result['verification']['state']=='needs_link'
        assert result['verification']['checked_at']
        assert result['collection_state']=='not_started'
        assert sources.follows(owner)['source_ids']==[]
    finally:release.set();verifier.stop()


def test_existing_pending_request_is_verified_after_restart_and_catalog_match_waits_for_user(tmp_path):
    accounts=AccountService(tmp_path/'accounts.sqlite3')
    owner=accounts.register('student','TestPassword_12345',accounts.issue_invite())['id']
    sources=SubscriptionService(accounts)
    item=sources.submit(owner,'中山大学遥感科学与技术学院','','')['requests'][0]
    from app.subscriptions.verifier import SourceVerificationService
    probe=lambda r:{'state':'verified','message':'已找到已接入目录','evidence':[],'source_id':'college-sysu-sges'}
    verifier=SourceVerificationService(sources,probe)
    assert verifier.run_once()
    result=sources.requests(owner)['requests'][0]
    assert result['status']=='awaiting_confirmation'
    assert result['candidate']['id']=='college-sysu-sges'
    assert result['verification']['state']=='verified'
    assert result['collection_state']=='not_started'
    assert sources.follows(owner)['source_ids']==[]
    assert not verifier.run_once()  # No duplicate attempt after completion.


def test_owner_only_recheck_and_manual_decision_not_overwritten(tmp_path):
    sources,verifier,owner=prepared(tmp_path,lambda r:{'state':'needs_link','message':'补充链接','evidence':[],'source_id':None})
    item=sources.submit(owner,'陌生来源','','')['requests'][0]
    assert verifier.run_once()
    from app.accounts.service import AccountError
    import pytest
    with pytest.raises(AccountError):verifier.enqueue('another-owner',item['id'],force=True)
    verifier.enqueue(owner,item['id'],force=True)
    sources.review(item['id'],'unavailable',None,'管理员已核实当前不能接入')
    assert not verifier.run_once()
    result=sources.requests(owner)['requests'][0]
    assert result['status']=='unavailable' and result['message']=='管理员已核实当前不能接入'
    assert result['verification']['state']=='failed'
    assert result['verification']['attempts']==1


def test_untrusted_verification_metadata_cannot_poison_request_list(tmp_path):
    probe=lambda r:{'state':'needs_review','message':'read\x00 page','evidence':[{'url':'https://public.example.org/','title':'evil\x00title'}],'source_id':None}
    sources,verifier,owner=prepared(tmp_path,probe)
    sources.submit(owner,'测试来源','','')
    assert verifier.run_once()
    result=sources.requests(owner)['requests'][0]['verification']
    assert result['message']=='read page'
    assert result['evidence'][0]['title']=='evil title'


def test_manual_verified_candidate_replaces_old_automatic_need_link_result(tmp_path):
    sources,verifier,owner=prepared(tmp_path,lambda r:{'state':'needs_link','message':'请补充链接','evidence':[],'source_id':None})
    item=sources.submit(owner,'学院别名','','')['requests'][0]
    assert verifier.run_once()
    sources.review(item['id'],'awaiting_confirmation','college-sysu-sges','管理员已核对官方目录')
    result=sources.requests(owner)['requests'][0]
    assert result['verification']['state']=='verified'
    assert result['verification']['evidence'][0]['url']=='https://sges.sysu.edu.cn/'
    assert result['collection_state']=='not_started'


def test_worker_failure_and_expired_lease_do_not_leave_requests_checking_forever(tmp_path):
    def failed(request):raise OSError('must not expose arbitrary exception text')
    sources,verifier,owner=prepared(tmp_path,failed)
    item=sources.submit(owner,'测试来源','','')['requests'][0]
    with sources.accounts.connect() as db:
        db.execute("UPDATE source_verifications SET state='checking',lease_until=0,run_token='old'")
    assert verifier.run_once()
    result=sources.requests(owner)['requests'][0]
    assert result['verification']['state']=='failed'
    assert 'must not expose' not in result['verification']['message']
    assert result['collection_state']=='not_started'


def test_slow_public_browser_does_not_get_claimed_by_another_verifier(tmp_path):
    from app.subscriptions.verifier import SourceVerificationService

    def probe(request):
        assert not other.run_once()
        return {'state':'needs_review','message':'已读取公众号正文','evidence':[],'source_id':None}

    sources,verifier,owner=prepared(tmp_path,probe)
    verifier.clock=lambda:1000
    sources.submit(owner,'测试来源','','')
    other=SourceVerificationService(sources,lambda request:{'state':'failed','message':'重复读取','evidence':[],'source_id':None},clock=lambda:1090)
    assert verifier.run_once()
    result=sources.requests(owner)['requests'][0]['verification']
    assert result['state']=='needs_review' and result['attempts']==1


def test_real_application_starts_verifier_and_recheck_is_owner_only(public_data,tmp_path):
    import asyncio
    import httpx
    from test_accounts import setup,register,headers
    app,api=setup(public_data,tmp_path)
    a,ca=register(app,api,'student-a');b,cb=register(app,api,'student-b')
    called=threading.Event()
    def probe(request):
        called.set()
        return {'state':'needs_link','message':'需要文章链接','evidence':[],'source_id':None}
    app.state.source_verifier.probe=probe
    app.state.report_coordinator.start=lambda:None
    app.state.report_coordinator.stop=lambda:None
    async def exercise():
        async with app.router.lifespan_context(app):
            assert app.state.source_verifier.thread.is_alive()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://testserver') as client:
                response=await client.post('/api/v1/me/source-requests',json={'name':'新公众号','url':'','note':''},headers=headers(ca))
                assert response.status_code==201
                item=response.json()['requests'][0]
                assert await asyncio.to_thread(called.wait,2)
                denied=await client.post('/api/v1/me/source-requests/recheck',json={'request_id':item['id']},headers=headers(cb))
                assert denied.status_code==404
                deadline=time.monotonic()+3
                while time.monotonic()<deadline:
                    state=app.state.subscription_service.requests(a.json()['user']['id'])['requests'][0]['verification']['state']
                    if state=='needs_link':break
                    await asyncio.sleep(.01)
                response=await client.post('/api/v1/me/source-requests/recheck',json={'request_id':item['id']},headers=headers(ca))
                assert response.status_code==200
                assert response.headers['cache-control']=='no-store'
        assert not app.state.source_verifier.thread.is_alive()
    asyncio.run(exercise())
