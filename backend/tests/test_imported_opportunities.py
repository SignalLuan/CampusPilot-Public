from app.importing.models import ActivityReport
from test_accounts import setup, register, headers
from test_personal_matching import profile
from test_direction_service import FakeScorer

URL='https://www.sysu.edu.cn/news/owned.htm'

def saved(app,owner,url=URL,title='Python科研招募',status='finished',text='Python科研项目，欢迎学生报名。'):
    service=app.state.import_service
    report=service.create(url,queued=True,owner_id=owner)
    report.status=status;report.body.status='read';report.body.title=title;report.body.text=text
    report.activity=ActivityReport(status='ready',title=title)
    service._save(report)
    return report

def test_private_import_is_available_without_profile_or_follows_and_not_public(public_data,tmp_path):
    app,api=setup(public_data,tmp_path)
    a,ca=register(app,api,'owned-a');b,cb=register(app,api,'owned-b')
    aid=a.json()['user']['id'];bid=b.json()['user']['id']
    report=saved(app,aid);other=saved(app,bid,title='Other owner secret');legacy=saved(app,None,title='Legacy secret')
    result=api.get('/api/v1/personal',headers=headers(ca))
    assert result.status_code==200
    data=result.json();assert data['profile'] is None and data['followed_sources_count']==0
    cards=data['imported_opportunities'];assert len(cards)==1
    assert cards[0]['id']==report.id and cards[0]['href']=='/import?id='+report.id
    for secret in (other.id,legacy.id,bid,'Legacy secret','Other owner secret','Python科研项目'):
        assert secret not in result.text
    assert not api.get('/api/v1/personal',headers=headers(cb)).json()['imported_opportunities'][0]['id']==report.id
    assert api.get('/api/v1/personal',headers=headers()).status_code==401
    assert api.get('/api/v1/personal',headers=headers(ca,'https://evil.invalid')).status_code==403
    assert report.id not in api.get('/api/v1/opportunities').text
    assert report.id not in api.get('/api/v1/updates').text

def test_imported_documents_receive_six_scores_without_following_and_rescore(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'owned-score');owner=a.json()['user']['id']
    report=saved(app,owner);scorer=FakeScorer();app.state.account_personal_service.scorer=scorer
    first=api.request('PUT','/api/v1/personal',json=profile(goals='Python',interests='科研'),headers={**headers(ca),'content-type':'application/json'}).json()
    imported=[m for m in first['matches'] if m['key'].startswith('imported:')]
    assert len(imported)==1
    match=imported[0];assert match['key']=='imported:'+report.id and match['status']=='related'
    assert all(d['score'] is not None for d in match['rating']['dimensions'])
    service=app.state.account_personal_service.for_user(owner)
    assert service.evaluate_pending()==0 and not scorer.calls
    updated=service.save(profile(avoid='Python'))
    assert updated['matches'][0]['status']=='excluded'
    assert updated['matches'][0]['fingerprint']==match['fingerprint']
    service.delete()
    assert len(api.get('/api/v1/personal',headers=headers(ca)).json()['imported_opportunities'])==1

def test_same_link_deduplicates_and_reimport_keeps_usable_body_until_replacement(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'owned-dedup');owner=a.json()['user']['id']
    first=saved(app,owner)
    pending=saved(app,owner,url=URL+'#fragment',status='running',text='')
    pending.body.status='unread';pending.activity=None;app.state.import_service._save(pending)
    cards=lambda:api.get('/api/v1/personal',headers=headers(ca)).json()['imported_opportunities']
    assert [c['id'] for c in cards()]==[first.id]
    pending.status='finished';pending.body.status='read';pending.body.text='新的Python科研正文';pending.body.title='更新科研公告'
    app.state.import_service._save(pending)
    assert [c['id'] for c in cards()]==[pending.id]
    assert app.state.import_service.history(owner_id=owner)['total']==2

def test_pending_unrelated_import_is_still_a_saved_opportunity(public_data,tmp_path):
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'owned-pending');owner=a.json()['user']['id']
    report=saved(app,owner,status='queued',text='');report.body.status='unread';report.activity=None
    app.state.import_service._save(report)
    cards=api.get('/api/v1/personal',headers=headers(ca)).json()['imported_opportunities']
    assert len(cards)==1 and cards[0]['status']=='queued'

def test_consent_uses_existing_background_scoring_cache_for_owned_imports(public_data,tmp_path):
    from test_direction_service import profile as consenting_profile
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'owned-ai');owner=a.json()['user']['id']
    saved(app,owner);scorer=FakeScorer();app.state.account_personal_service.scorer=scorer
    service=app.state.account_personal_service.for_user(owner)
    service.save(consenting_profile(goals='Python'))
    assert not scorer.calls
    assert service.evaluate_pending()==1
    assert service.get()['matches'][0]['rating']['method']=='hybrid'
    service.scan();assert service.evaluate_pending()==0 and len(scorer.calls)==1

def test_local_mode_includes_only_unowned_manual_reports(public_data,tmp_path):
    from test_personal_api import setup as local_setup,headers as local_headers
    app,api,_=local_setup(public_data,tmp_path)
    local=saved(app,None);saved(app,'b'*32,title='Owned must not leak')
    cards=api.get('/api/v1/personal',headers=local_headers()).json()['imported_opportunities']
    assert [c['id'] for c in cards]==[local.id]

def test_image_article_keeps_saved_ocr_while_new_attempt_is_unread(public_data,tmp_path):
    from app.importing.models import ImportResource
    from app.importing.opportunities import imported_documents
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'owned-ocr');owner=a.json()['user']['id']
    first=saved(app,owner,text='')
    first.resources=[ImportResource(id='poster',url=URL,kind='image',scope='body',read_state='text_extracted',ocr_text='Python科研海报内容')]
    app.state.import_service._save(first)
    pending=saved(app,owner,status='queued',text='');pending.body.status='unread';pending.activity=None
    app.state.import_service._save(pending)
    docs=imported_documents(app.state.import_service,owner)
    assert len(docs)==1 and docs[0]['id']==first.id and '海报内容' in docs[0]['text']

def test_consented_manual_import_scores_even_when_local_words_have_no_match(public_data,tmp_path):
    from test_direction_service import profile as consenting_profile
    app,api=setup(public_data,tmp_path);a,ca=register(app,api,'owned-unrelated');owner=a.json()['user']['id']
    saved(app,owner,title='校园开放日',text='欢迎同学参加校园开放日。')
    scorer=FakeScorer();app.state.account_personal_service.scorer=scorer
    service=app.state.account_personal_service.for_user(owner)
    service.save(consenting_profile(goals='Python'))
    assert service.get()['matches'][0]['status']=='undetermined'
    assert service.evaluate_pending()==1
