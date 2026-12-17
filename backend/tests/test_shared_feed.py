import sqlite3
import pytest


def test_shared_feed_is_readonly_cached_and_uses_recorded_provenance(tmp_path):
    from app.collection.shared_feed import SharedPublicFeed
    item_id='a'*32;url='https://mp.weixin.qq.com/s/shared'
    database=tmp_path/'collector.sqlite3'
    with sqlite3.connect(database) as db:
        db.execute('CREATE TABLE notices(id TEXT,url TEXT,source_id TEXT)')
        db.execute('INSERT INTO notices VALUES(?,?,?)',(item_id,url,'college-sysu-sges'))
    before=database.read_bytes();calls=[];now=[0.0]
    def fetch(path):
        calls.append(path)
        if path=='/api/v1/updates':return {'items':[{'id':item_id,'url':url,'title':'机器人科研','revision':1,'report_id':'b'*32,'updated_at':'today'}],'state':{'heartbeat':'observed-upstream'}}
        return {'id':item_id,'url':url,'title':'机器人科研','source_text':'机器人研究','report':None}
    feed=SharedPublicFeed('http://127.0.0.1:8000',database,fetch_json=fetch,clock=lambda:now[0])
    docs=feed.documents()
    assert docs[0]['source_ids']==['college-sysu-sges']
    assert docs[0]['text']=='机器人研究'
    assert feed.documents()==docs and len(calls)==2
    assert database.read_bytes()==before
    # A matching id is insufficient if this is an unrelated database's URL.
    with sqlite3.connect(database) as db:db.execute('UPDATE notices SET url=?',('https://different.example/a',))
    now[0]=61
    assert feed.documents()[0]['source_ids']==[]


def test_shared_feed_refuses_unsafe_bases_and_unavailable_data(tmp_path):
    from app.collection.shared_feed import SharedPublicFeed
    for base in ['https://evil.example','http://127.0.0.1@evil.example','http://127.0.0.1:8000/path','file:///private']:
        with pytest.raises(ValueError):SharedPublicFeed(base,tmp_path/'db')
    def fail(path):raise OSError('offline')
    feed=SharedPublicFeed('http://127.0.0.1:8000',tmp_path/'db',fetch_json=fail)
    with pytest.raises(OSError):feed.listing()
    with pytest.raises(ValueError):feed.detail('../private')


def test_bridge_public_routes_never_submit_paid_work(public_data,tmp_path):
    from app.main import create_app
    from conftest import ASGIClient,SCHEMA_PATH
    from test_accounts import headers,register
    class Feed:
        def listing(self):return {'items':[],'total':0,'state':{'heartbeat':'upstream-real'}}
        def detail(self,item_id):return {'id':item_id,'source_text':'public','report':None}
        def documents(self):return []
    public_data.add()
    app=create_app(catalog_path=public_data.catalog_path,data_root=public_data.data_root,schema_path=SCHEMA_PATH,accounts_db_path=tmp_path/'accounts.sqlite3',auth_origin='http://127.0.0.1:3104',public_feed=Feed())
    api=ASGIClient(app);r,cookie=register(app,api,'reviewer')
    with app.state.account_service.connect() as db:db.execute("UPDATE users SET role='admin'")
    assert api.get('/api/v1/updates').json()['state']['heartbeat']=='upstream-real'
    assert api.get('/api/v1/updates/'+'a'*32).json()['source_text']=='public'
    assert api.post('/api/v1/updates/'+'a'*32+'/retry',json={},headers=headers(cookie)).status_code==403
    assert app.state.report_coordinator.pending==set()
