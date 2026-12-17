import json

from app.personal.policies import PolicyRegistry


def rule(**changes):
    return dict(id='synthetic-2029',school='合成大学',college='合成学院',graduation_year='2029',competition_names=['合成程序设计竞赛'],
                effect='conditional',conditions=['全国决赛二等奖及以上','团队成员排名前二且实际贡献通过审核'],
                source_url='https://example.sysu.edu.cn/policy',source_title='合成官方规则',verified_at='2026-11-29T00:00:00+08:00',**{})|changes


def write(tmp_path,records):
    path=tmp_path/'rules.json';path.write_text(json.dumps({'version':1,'policies':records}),encoding='utf-8');return PolicyRegistry(path)


def test_only_exact_scope_and_event_match_produces_conditional_rule(tmp_path):
    registry=write(tmp_path,[rule()])
    profile={'evaluation':{'school':'合成大学','college':'合成学院','graduation_year':'2029'}}
    document={'title':'合成程序设计竞赛报名通知','text':'全国决赛获奖后按规则申请认定'}
    result=registry(profile,document)
    assert result['status']=='conditional' and result['policy_id']=='synthetic-2029'
    assert '二等奖及以上' in result['reason'] and '前二' in result['reason']
    assert registry({'evaluation':{**profile['evaluation'],'college':'其他学院'}},document) is None
    assert registry({'evaluation':{**profile['evaluation'],'graduation_year':'2030'}},document) is None
    assert registry(profile,{'title':'其他竞赛','text':'没有这个赛事'}) is None
    assert registry({},document) is None


def test_invalid_missing_or_ambiguous_policy_fails_closed(tmp_path):
    assert PolicyRegistry(tmp_path/'missing.json')({}, {}) is None
    for records in ([rule(source_url='https://evil.example/policy')],[rule(verified_at='bad')],[rule(effect='guaranteed')],[rule(conditions=[])],[rule(),rule(id='conflict')]):
        registry=write(tmp_path,records)
        assert registry({'evaluation':{'school':'合成大学','college':'合成学院','graduation_year':'2029'}},
                        {'title':'合成程序设计竞赛','text':''}) is None


def test_explicit_not_counted_rule_keeps_source(tmp_path):
    registry=write(tmp_path,[rule(effect='not_counted',conditions=['该赛事不在适用认定目录'])])
    result=registry({'evaluation':{'school':'合成大学','college':'合成学院','graduation_year':'2029'}},{'title':'合成程序设计竞赛','text':''})
    assert result['status']=='not_counted' and result['source_url'].startswith('https://example.sysu.edu.cn/')


def test_unrelated_or_negated_body_mention_never_grants_policy_authority(tmp_path):
    registry=write(tmp_path,[rule()])
    who={'evaluation':{'school':'合成大学','college':'合成学院','graduation_year':'2029'}}
    assert registry(who,{'title':'摄影作品展','text':'本展览与合成程序设计竞赛无关，不在其认定范围'}) is None
    assert registry(who,{'title':'合成程序设计竞赛不适用本通知','text':''}) is None
