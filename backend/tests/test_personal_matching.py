import json
import time
from concurrent.futures import ThreadPoolExecutor

from app.personal.matching import match_article
from app.personal.service import PersonalService


def profile(**fields):
    return dict(goals='', ideas='', strengths='', focus='', interests='', needs='', avoid='', **{}) | fields


def article(key='collected:one', title='无人机影像处理工作坊', text='欢迎使用Python处理无人机影像。'):
    return dict(key=key, title=title, text=text, url='https://example.edu.cn/a', href='/updates/one')


def test_matches_goal_skill_and_interest_with_exact_evidence():
    p = profile(goals='希望做无人机项目', strengths='我擅长Python', interests='摄影')
    result = match_article(p, '无人机摄影工作坊', '使用Python处理航拍影像。')
    assert result['status'] == 'related'
    assert {r['field'] for r in result['reasons']} == {'goals', 'strengths', 'interests'}
    for reason in result['reasons']:
        assert reason['profile_excerpt'] in p[reason['field']]
        assert reason['excerpt'] in ('无人机摄影工作坊', '使用Python处理航拍影像。')


def test_synonym_need_matches_without_ai():
    result = match_article(profile(needs='想找实习'), '企业实习生招募', '暑期实习岗位开放申请。')
    assert result['status'] == 'related'
    assert result['reasons'][0]['field'] == 'needs'


def test_explicit_and_inline_negation_do_not_recommend_excluded_topics():
    for p in [profile(interests='篮球、摄影', avoid='篮球'), profile(interests='不喜欢篮球，喜欢摄影')]:
        result = match_article(p, '篮球摄影比赛', '校园活动')
        assert result['status'] == 'excluded'
        assert result['excluded'][0]['excerpt'] in '篮球摄影比赛'


def test_unknown_descriptions_do_not_fabricate_relevance():
    result = match_article(profile(ideas='我想找到属于自己的可能性'), '足球比赛', '欢迎报名')
    assert result['status'] == 'undetermined'
    assert result['reasons'] == []
    assert result['unrecognized'] == ['ideas']


def test_custom_phrase_can_match_but_absent_terms_are_not_a_rejection():
    p = profile(focus='古籍修复')
    assert match_article(p, '古籍修复实践', '学习修复技艺')['status'] == 'related'
    assert match_article(p, '数学建模', '参赛报名')['status'] == 'undetermined'


def test_generic_desires_and_negated_article_mentions_are_not_evidence():
    assert match_article(profile(goals='学习成长、提升自己'), '学习通知', '欢迎学习')['status'] == 'undetermined'
    assert match_article(profile(interests='篮球'), '活动通知', '本次不安排篮球活动。')['status'] == 'undetermined'


def test_negation_preserves_lists_suffixes_and_contrasts():
    assert match_article(profile(interests='不喜欢篮球和足球'), '足球比赛', '欢迎报名')['status'] == 'excluded'
    assert match_article(profile(interests='篮球不感兴趣'), '篮球比赛', '欢迎报名')['status'] == 'excluded'
    assert match_article(profile(interests='不喜欢篮球但喜欢摄影'), '摄影比赛', '欢迎报名')['status'] == 'related'


def test_case_insensitive_matching_preserves_actual_profile_text():
    result=match_article(profile(strengths='python'), 'Python工作坊', '欢迎参加')
    assert result['reasons'][0]['profile_excerpt']=='python'


def wait_for(predicate):
    end = time.monotonic() + 3
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(.02)
    assert predicate(), 'background matcher did not finish'


def test_background_processes_new_articles_without_a_request_and_survives_restart(tmp_path):
    documents = []
    service = PersonalService(tmp_path/'private.sqlite3', lambda: list(documents), interval=.03)
    assert service.get()['profile'] is None
    assert not service.path.exists()
    service.save(profile(interests='无人机'))
    service.start()
    try:
        documents.append(article())
        # Read the actual persisted result, without calling service.scan/get or HTTP.
        def stored():
            with service.connect(readonly=True) as db:
                return db.execute('SELECT count(*) FROM matches').fetchone()[0] == 1
        wait_for(stored)
    finally:
        service.stop()
    restarted = PersonalService(service.path, lambda: documents)
    assert restarted.get()['matches'][0]['status'] == 'related'
    assert restarted.get()['profile']['interests'] == '无人机'


def test_profile_revision_article_revision_and_delete_invalidate_results(tmp_path):
    documents = [article()]
    service = PersonalService(tmp_path/'p.sqlite3', lambda: documents)
    old = service.save(profile(interests='无人机'))
    assert old['matches'][0]['status'] == 'related'
    new = service.save(profile(interests='篮球'))
    assert new['version'] != old['version']
    assert new['matches'][0]['status'] == 'undetermined'
    documents[0] = article(title='篮球比赛', text='篮球报名')
    service.scan()
    assert service.get()['matches'][0]['status'] == 'related'
    assert service.get()['matches'][0]['fingerprint'] != new['matches'][0]['fingerprint']
    service.delete()
    service.scan()
    assert service.get()['profile'] is None
    with service.connect(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM matches').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM profile').fetchone()[0] == 0


def test_stale_scan_cannot_restore_deleted_profile(tmp_path):
    from threading import Event
    entered, resume = Event(), Event()
    def documents():
        entered.set()
        assert resume.wait(2)
        return [article()]
    service = PersonalService(tmp_path/'p.sqlite3', lambda: [])
    service.save(profile(interests='无人机'))
    service.documents = documents
    with ThreadPoolExecutor() as pool:
        scan = pool.submit(service.scan)
        assert entered.wait(2)
        service.delete()
        resume.set()
        scan.result()
    assert service.get()['profile'] is None
    assert service.get()['matches'] == []


def test_failed_source_keeps_previous_results_but_reports_scan_error(tmp_path):
    service = PersonalService(tmp_path/'p.sqlite3', lambda: [article()])
    service.save(profile(interests='无人机'))
    def failure():
        raise ValueError('secret personal content must never be exposed')
    service.documents = failure
    service.scan()
    snapshot = service.get()
    assert len(snapshot['matches']) == 1
    assert snapshot['error'] == 'scan_unavailable'
    assert 'secret' not in json.dumps(snapshot)
