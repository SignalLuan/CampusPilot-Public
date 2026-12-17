"""One primary category per notice, for both sources, with the declared examples."""
import hashlib
import pathlib
from datetime import datetime, timezone

import pytest

from app.categories import PrimaryCategory, classify_primary_category
from app.collection.config import SOURCES
from app.collection.html import article_input
from app.collection.store import CollectionStore
from app.collection.worker import Collector
from app.main import create_app
from conftest import ASGIClient, SCHEMA_PATH
from test_wechat_collection import wechat_html

NOW = datetime(2026, 11, 27, 10, tzinfo=timezone.utc)


def category(title: str, text: str = "") -> str:
    return classify_primary_category(title=title, text=text).value


@pytest.mark.parametrize(('title', 'text', 'expected'), [
    ('关于举办“中山大学2026年运动会”的通知', '请各学院组织学生报名参加田径、篮球等项目。', '体育运动'),
    ('校篮球队运动员选拔通知', '面向全校选拔男子篮球队运动员。', '体育运动'),
    ('省大运会｜健美操队赛场展热忱，风伴少年行', '赛后战报，记录本次比赛过程。', '体育运动'),
    ('计算机学院2025年毕业季志愿者招募通知', '因工作需要，拟面向在校生招募一批志愿者。', '志愿服务'),
    ('篮球赛志愿者招募', '现招募赛事志愿者 20 名，负责场务与引导。', '志愿服务'),
    ('学科竞赛志愿者招募', '为建模大赛招募志愿者，负责签到。', '志愿服务'),
    ('“中山大学第二届计算机绘图技能大赛”等你来参加', '赛事通知，请报名参赛。', '学科竞赛'),
    ('“2026年全国优秀大学生夏令营”报名通知', '学院将举办夏令营，欢迎优秀本科生报名。', '科研升学'),
    ('研究生招生宣讲会', '介绍学院研究生招生政策。', '科研升学'),
    ('诺奖得主来了！中大将联合主办2026世界生命科学大会', '会议将围绕生命科学前沿展开。', '学术交流'),
    ('逸仙问教·笃行沙龙（第四期）：AI时代需要什么样的写作课', '本期沙龙邀请教师分享。', '学术交流'),
    ('中山大学“AI赋能教师教学”能力提升计划——智能体应用实战专题培训预告', '培训安排如下。', '学术交流'),
    ('中山大学创业黄埔班2.0第10期招生来啦！', '面向有创业意愿的学生招生，课程与创业实践结合。', '就业创业'),
    ('大学英语四、六级报名快要开始啦！速来了解报名流程', '报名流程与缴费说明。', '校园服务'),
    ('新学年，学生票优惠资质怎么核验？', '学生优惠票如何购买与核验。', '校园服务'),
    ('“逸仙美育讲座”来了！首两期预告抢先看', '讲座以美育为主题。', '文化艺术'),
])
def test_declared_examples_get_exactly_one_category(title, text, expected):
    assert category(title, text) == expected


@pytest.mark.parametrize(('title', 'text', 'expected'), [
    # The host is a volunteer association; the reader is invited to a lecture.
    ('青年志愿者协会举办学术讲座，欢迎报名', '面向师生举办学术讲座，报名听讲；不招募志愿者。', '学术交流'),
    # The title only names the game; the body states the post actually on offer.
    ('篮球赛报名通知', '本次仅招募赛事志愿者，不招募参赛队员。请报名志愿服务岗位。', '志愿服务'),
    # The subject is sport, the purpose is attending a talk.
    ('体育科学学术讲座', '欢迎师生报名听讲，主题为运动损伤研究。', '学术交流'),
    # Two independent signups, neither primary: no order of a word list may pick one.
    ('篮球赛与数学建模竞赛报名通知', '本文包含两个独立报名事项：篮球赛报名与数学建模竞赛报名，两者没有主次。', 'unknown'),
    # A host named after the signup sentence is still not a post.
    ('通知', '欢迎报名参加学术讲座。主办单位为青年志愿者协会。', '学术交流'),
])
def test_the_participation_purpose_decides_the_category(title, text, expected):
    assert category(title, text) == expected


def test_a_role_only_counts_in_the_clause_that_offers_it():
    # The association is the host of the first clause; 报名 belongs to a later clause.
    assert category('青年志愿者协会举办学术讲座，欢迎报名') == '学术交流'
    # A negated post is not a post, so the topic decides.
    assert category('学术讲座报名', '欢迎报名听讲；本次不招募志愿者。') == '学术交流'
    # An explicit post in the body outranks the topic in the title.
    assert category('篮球赛通知', '现招募赛事志愿者 20 名，负责场务与引导。') == '志愿服务'


@pytest.mark.parametrize(('title', 'text', 'expected'), [
    # A named sport decides on its own; 比赛 is not a separate contest.
    ('篮球比赛报名通知', '请各学院组织学生报名，招募参赛队员。', '体育运动'),
    ('足球比赛参赛通知', '面向全体运动员报名参赛，按学院组队。', '体育运动'),
    # 培训 is how it is delivered; 创业 is what the reader signs up for.
    ('创业培训报名通知', '本期为学生创业项目训练，含商业计划书辅导。', '就业创业'),
])
def test_a_concrete_purpose_outranks_a_generic_form_word(title, text, expected):
    assert category(title, text) == expected


@pytest.mark.parametrize(('title', 'text'), [
    # The volunteer is staff on duty, so nothing is offered to the reader.
    ('篮球赛参赛报名', '志愿者负责现场报名登记与引导，参赛队员请按时到场。'),
    # A staff duty must not outrank a lecture the reader is invited to.
    ('关于举办学术讲座的通知', '志愿者负责报名审核，欢迎师生报名听讲。'),
])
def test_a_duty_done_by_staff_is_not_a_post_on_offer(title, text):
    expected = '体育运动' if '篮球' in title else '学术交流'
    assert category(title, text) == expected


def test_a_volunteer_post_for_a_game_never_counts_as_sport():
    assert category('篮球赛志愿者招募', '招募赛事志愿者，服务岗位包括场务、检录。') == '志愿服务'
    assert category('篮球赛参赛报名', '各学院可报名参加篮球比赛。') == '体育运动'


def test_a_background_mention_does_not_override_the_purpose():
    # The host is a volunteer association, but the reader is invited to a lecture.
    assert category('青年志愿者协会举办学术讲座', '讲座介绍志愿服务研究方法。') == '学术交流'
    # Filling in a preference form is not volunteering.
    assert category('志愿填报说明', '请考生在规定时间内完成志愿填报。') != '志愿服务'


def test_insufficient_information_stays_unknown():
    assert category('通知', '详情见附件。') == 'unknown'
    assert category('', '') == 'unknown'


def test_the_result_is_always_one_of_the_declared_values():
    for title in ('随便一条公告', '会议通知', '篮球赛志愿者招募'):
        assert PrimaryCategory(category(title, '正文内容。')) in set(PrimaryCategory)


def collected_app(public_data, database):
    app = create_app(catalog_path=public_data.catalog_path, data_root=public_data.data_root,
                     schema_path=SCHEMA_PATH, collection_db_path=database)
    return app, ASGIClient(app)


def saved_notice(tmp_path, database, *, title, url):
    store = CollectionStore(database)
    source = SOURCES[0]
    prepared = article_input(wechat_html().replace('活动报名通知', title), url, source)
    row = {'id': hashlib.sha256(url.encode()).hexdigest()[:32],
           'fingerprint': hashlib.sha256(prepared['text'].encode()).hexdigest()}
    Collector(store, tmp_path).snapshot(row, prepared)
    store.save_document(source, url, prepared, NOW)
    return store, row


def real_sample_client():
    # The three reviewed samples live in the repository data directory; this only reads them.
    root = pathlib.Path(__file__).resolve().parents[2] / 'data'
    return ASGIClient(create_app(catalog_path=root / 'public_catalog.json', data_root=root, schema_path=SCHEMA_PATH))


def test_sample_listing_and_detail_share_the_primary_category():
    api = real_sample_client()
    listing = api.get('/api/v1/opportunities').json()
    by_id = {item['id']: item for item in listing['items']}
    assert by_id['001_SYSU_1697']['primary_category'] == '科研升学'
    assert by_id['002_SYSU_DRAWING_136']['primary_category'] == '学科竞赛'
    assert by_id['003_SYSU_VOLUNTEER_3217']['primary_category'] == '志愿服务'
    for sample_id, expected in (('001_SYSU_1697', '科研升学'), ('002_SYSU_DRAWING_136', '学科竞赛'), ('003_SYSU_VOLUNTEER_3217', '志愿服务')):
        detail = api.get(f'/api/v1/opportunities/{sample_id}').json()
        assert detail['item']['primary_category'] == expected
    # The original extraction category is still what it was; the new field is additive.
    assert by_id['003_SYSU_VOLUNTEER_3217']['category'] == '校园活动'


def test_collected_listing_and_detail_share_the_primary_category(public_data, tmp_path):
    database = tmp_path / 'collector.sqlite3'
    store, row = saved_notice(tmp_path, database, title='计算机学院2025年毕业季志愿者招募通知',
                              url='https://mp.weixin.qq.com/s/PrimaryCategory1')
    app, api = collected_app(public_data, database)
    listing = api.get('/api/v1/updates').json()
    item = next(entry for entry in listing['items'] if entry['id'] == row['id'])
    assert item['primary_category'] == '志愿服务'
    detail = api.get(f"/api/v1/updates/{row['id']}").json()
    assert detail['primary_category'] == '志愿服务'
    # Classification is read-only: the notice and its report link are unchanged.
    after = store.get(row['id'])
    assert after['status'] == 'queued' and after['report_id'] is None
