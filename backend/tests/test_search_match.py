"""Synthetic public search; no models, accounts or live source reads."""

from conftest import annotation
import pytest



@pytest.mark.parametrize("query,text,expected", [
    ("比赛", "全国大学生比赛通知", 2),
    (" 比赛 ", "摄影竞赛报名", 1),
    ("比赛", "创新创业大赛", 1),
    ("大赛", "摄影比赛", 1),
    ("竞赛", "摄影比赛", 1),
    ("摄影比赛", "摄影大赛报名", 1),
    ("摄影比赛", "摄影讲座与英语大赛", 0),
    ("篮球比赛", "摄影竞赛报名", 0),
    ("比赛 报名", "报名参加摄影大赛", 1),
    ("比赛 报名", "摄影竞赛获奖名单", 0),
    ("比赛 报名", "报名参加摄影比赛", 2),
    ("比赛", "竞赛与比赛通知", 2),
    ("讲座", "学院学术报告预告", 1),
    ("学术报告", "学院讲座预告", 1),
    ("招聘会", "毕业生双选会", 1),
    ("志愿服务", "周末志愿活动报名", 1),
    ("志愿者", "校园义工招募", 1),
    ("交换生", "交流生项目申请", 1),
    ("比赛", "竞赛报名及摄影大赛", 1),
    ("比赛", "赛场维修公告", 0),
    ("奖学金", "助学金申请通知", 0),
    ("报名", "申请材料说明", 0),
    ("ＡＩ比赛", "ai竞赛报名", 1),
    ("ＲＯＢＯＴ", "Robot 比赛", 2),
    ("C++比赛", "C++竞赛报名", 1),
    ("C++比赛", "CCCC竞赛报名", 0),
    ("摄影(比赛)", "摄影(大赛)", 1),
    ("摄影(比赛)", "摄影大赛", 0),
    ("竞.*", "竞赛报名", 0),
    ("不存在", "摄影竞赛", 0),
    ("", "任何公告", 2),
    ("比赛", "", 0),
])
def test_search_match(query, text, expected):
    from app.search import search_match
    assert search_match(query, text) == expected


def test_public_search_orders_direct_before_expanded_with_stable_ties(public_data):
    for sample_id, title in [("expanded_a", "摄影大赛"), ("direct_a", "摄影比赛"), ("expanded_b", "英语竞赛"), ("direct_b", "英语比赛")]:
        extraction = annotation()
        extraction.update(title=title, category_label="竞赛")
        public_data.add(sample_id, extraction)
    items = public_data.client().get("/api/v1/opportunities", params={"q": "比赛"}).json()["items"]
    assert [item["id"] for item in items] == ["direct_a", "direct_b", "expanded_a", "expanded_b"]


def test_public_search_expands_competitions_and_preserves_category(public_data):
    expanded = annotation()
    expanded.update(title="大学生摄影大赛报名", category_label="竞赛")
    public_data.add("expanded", expanded)
    client = public_data.client()
    assert [item["id"] for item in client.get("/api/v1/opportunities", params={"q": "摄影比赛"}).json()["items"]] == ["expanded"]
    assert client.get("/api/v1/opportunities", params={"q": "篮球比赛"}).json()["total"] == 0
    assert client.get("/api/v1/opportunities", params={"q": "摄影比赛", "category": "学术营"}).json()["total"] == 0
