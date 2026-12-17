"""Deterministic, explicitly labelled estimates; never an AI or policy verdict.

The shared priors are manual starting values, not measured historical averages.
Only immutable public text features are cached. Personal comparisons and DTOs
are freshly built for each invocation and never enter that cache.
"""
import copy
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

from .scoring import DIMENSIONS, STATUSES, VERSION as RATING_VERSION, weighted_rating


_CONFIG = json.loads((Path(__file__).resolve().parents[3] / 'contracts' /
                           'direction-estimation.json').read_text(encoding='utf-8'))
VERSION = _CONFIG['version']
_CLAUSE = re.compile(r'[。！？；;，,\n]|但是|不过|然而|但')
_NEGATIVE = re.compile(r'不喜欢|不想|不关注|不考虑|不需要|不感兴趣|暂不|不要|排除|不参加|不安排|不提供|不涉及|不要求|不含|并非|无需|没有|取消|不会')
# Only adjacent postposed denial applies to this keyword. Horizontal spacing,
# a colon or an opening parenthesis may intervene, never a new sentence/line.
_SUFFIX_NEGATIVE = re.compile(
    r'^[ \t:：（(]*(?:我)?(?:均|都|皆)?(?:不感兴趣|不喜欢|不想参加|暂不考虑|暂不关注|不考虑'
    r'|不提供|不安排|不要求|不涉及|不参加|不需要|不含|未提供|未安排|未要求|未涉及|已取消)')
_ESTIMATE_WARNING = '初评采用人工类型基准及文字信号预估，并非历史统计或AI核验；报名资格与官方政策仍须单独核实。'


class PublicFeatures(NamedTuple):
    type_index: int
    type_proof: tuple | None
    concepts: tuple
    features: tuple


def _text(value, limit=None):
    value = value if isinstance(value, str) else ''
    return value if limit is None else value[:limit]


def _positive_match(source, keyword):
    pattern = re.escape(keyword)
    if keyword.isascii():
        pattern = r'(?<![A-Za-z0-9])' + pattern + r'(?![A-Za-z0-9])'
    for match in re.finditer(pattern, source, re.I):
        prefix = _CLAUSE.split(source[max(0, match.start()-20):match.start()])[-1]
        if _NEGATIVE.search(prefix) or _SUFFIX_NEGATIVE.match(source[match.end():]):
            continue
        return match.group(0)
    return None


def _proof(title, body, keywords):
    for location, source in (('title', title), ('body', body)):
        for keyword in keywords:
            found = _positive_match(source, keyword)
            if found is not None:
                return location, found
    return None


@lru_cache(maxsize=2048)
def public_features(title, body):
    """Bounded shared cache keyed solely by public title and bounded body text."""
    type_index, type_proof = -1, None
    for location, source in (('title', title), ('body', body)):
        for index, entry in enumerate(_CONFIG['types']):
            found = next((found for keyword in entry['keywords']
                          if (found := _positive_match(source, keyword)) is not None), None)
            if found is not None:
                type_index, type_proof = index, (location, found)
                break
        if type_index >= 0:
            break
    concept_hits = tuple((index, proof) for index, aliases in enumerate(_CONFIG['concepts'])
                         if (proof := _proof(title, body, aliases)) is not None)
    feature_hits = tuple((key, proof) for key, keywords in _CONFIG['features'].items()
                         if (proof := _proof(title, body, keywords)) is not None)
    return PublicFeatures(type_index, type_proof, concept_hits, feature_hits)


def _evidence(proof):
    return [dict(location=proof[0], excerpt=proof[1])] if proof else []


def _personal_dimension(profile, fields, feature, prior, label):
    populated = any(_text(profile.get(field)).strip() for field in fields)
    if not populated:
        return dict(score=prior, reason=f'初评：未填写相关方向资料，暂按{label}人工类型基准预估，个人适合程度待确认。',
                    evidence=_evidence(feature.type_proof))
    for index, proof in feature.concepts:
        if any(_positive_match(_text(profile.get(field)), alias) is not None
               for field in fields for alias in _CONFIG['concepts'][index]):
            return dict(score=4, reason='初评：已填写方向与文章有同主题文字信号，关联价值预估为4分；仍需确认具体内容。',
                        evidence=_evidence(proof))
    return dict(score=2, reason='初评：已填写相关方向，但暂未找到明确的同主题文字信号，保守预估为2分；不代表实际没有价值。', evidence=[])


def _advancement(profile):
    keywords = ('升学', '保研', '推免', '研究生招生', '夏令营', '留学', '海外交流', '交换生')
    intent = any(_positive_match(_text(profile.get(field)), keyword) is not None
                 for field in ('goals', 'ideas', 'needs', 'interests', 'focus') for keyword in keywords)
    return dict(status='pending' if intent else 'not_applicable',
                reason='初评不能确认推免、加分或录取；尚需适用且经审核的官方政策。' if intent else '当前资料未表达明确升学意图；初评不作官方政策判断。',
                source_url=None, policy_id=None)


def _valid_ai_dimension(dimension, sources):
    if not isinstance(dimension, dict) or dimension.get('basis') == 'estimate':
        return False
    score, proofs = dimension.get('score'), dimension.get('evidence')
    if type(score) is not int or not 0 <= score <= 5 or not isinstance(proofs, list) or not proofs:
        return False
    if not isinstance(dimension.get('reason'), str) or not dimension['reason'].strip():
        return False
    return all(isinstance(proof, dict) and isinstance(proof.get('location'), str)
               and proof['location'] in sources and isinstance(proof.get('excerpt'), str)
               and bool(proof['excerpt'].strip()) and proof['excerpt'] in sources[proof['location']]
               for proof in proofs)


def basic_rating(profile, document, ai_rating=None):
    """Return six 1–5 reference scores without IO, model calls, or personal cache.

    Existing grounded AI dimensions replace local estimates individually. The
    original lifecycle remains in ``ai_status`` while a mixed/local DTO is
    ``partial`` with no total. Coverage means available score weight, not truth.
    """
    profile = profile if isinstance(profile, dict) else {}
    if isinstance(ai_rating,dict) and ai_rating.get('rules_version')=='direction-rules-v2':
        result=copy.deepcopy(ai_rating);local=basic_rating(profile,document)
        certificate=public_features(_text(document.get('title'),500),'').type_index==0 and not any(w in document.get('title','') for w in _CONFIG['qualification_exclusions'])
        dimensions=[]
        floors={'goal':4,'growth':3,'output':4,'recognition':5,'efficiency':3}
        for base,old in zip(local['dimensions'],ai_rating['dimensions']):
            score=old.get('score');key=base['id']
            replace=type(score) is not int or certificate and score<floors.get(key,1)
            if replace:
                value=copy.deepcopy(base)
                if certificate:value['score']=max(value['score'],floors.get(key,1))
                value.update(assessment='scored',confidence='low',missing=old.get('missing',[]))
                value['reason']='预估：'+('考试与证书的通用实用价值；未确认本人是否需要或已通过。' if certificate else '依当前事项类型给出参考分，个人适用性待确认。')+' '+old.get('reason','')[:300]
            else:value=copy.deepcopy(old);value['basis']='evidence' if _valid_ai_dimension(old,dict(title=_text(document.get('title'),500),body=_text(document.get('text'),6000))) else 'estimate'
            dimensions.append(value)
        result.update(dimensions=dimensions,method='hybrid' if any(d.get('basis')=='estimate' for d in dimensions) else 'ai',status='partial' if any(d.get('basis')=='estimate' for d in dimensions) else result['status'])
        return weighted_rating(result,profile)
    title, body = _text(document.get('title'), 500), _text(document.get('text'), 6000)
    feature = public_features(title, body)
    entry = _CONFIG['types'][feature.type_index] if feature.type_index >= 0 else None
    if entry and entry['id']=='qualification' and any(w in title for w in _CONFIG['qualification_exclusions']):entry=None
    priors = entry['scores'] if entry else _CONFIG['generic']
    label = entry['label'] if entry else '通用保守'
    by_id = {key: dict(id=key, score=prior, basis='estimate',
                       reason=f'初评：采用{label}人工类型基准预估，非历史统计；实际价值待确认。',
                       evidence=_evidence(feature.type_proof))
             for key, prior in zip(DIMENSIONS, priors)}
    for key, fields in (('goal', ('goals', 'ideas', 'needs')), ('interest', ('interests', 'focus'))):
        by_id[key].update(_personal_dimension(profile, fields, feature, by_id[key]['score'], label))
    hits = dict(feature.features)
    growth_proof = hits.get('practice') or hits.get('feedback')
    if growth_proof:
        by_id['growth'].update(score=4, reason='初评：原文含实践或反馈文字信号，成长机会预估为4分；具体质量及适合程度待确认。', evidence=_evidence(growth_proof))
    if hits.get('outputs'):
        by_id['output'].update(score=4, reason='初评：原文含可交付成果文字信号，成果积累预估为4分；不代表已经获得成果。', evidence=_evidence(hits['outputs']))
    if hits.get('long_commitment'):
        by_id['efficiency'].update(score=min(by_id['efficiency']['score'], 2), reason='初评：原文含持续投入文字信号，投入回报保守预估；未推断个人空闲或实际小时数。', evidence=_evidence(hits['long_commitment']))
    elif hits.get('short_commitment'):
        by_id['efficiency'].update(score=4, reason='初评：原文含较短活动时长文字信号，投入回报预估为4分；准备及后续成本待确认。', evidence=_evidence(hits['short_commitment']))

    result = dict(version=RATING_VERSION, status='partial', method='estimate',
                  eligibility=dict(status='unknown', reason='初评不核定报名资格，请核对原文及个人条件。', evidence=[]),
                  advancement=_advancement(profile), warnings=[], evaluated_at=None)
    ai = ai_rating if isinstance(ai_rating, dict) else {}
    valid_count = 0
    if ai.get('method', 'ai') != 'estimate':
        sources = dict(title=title, body=body)
        for dimension in ai.get('dimensions', []) if isinstance(ai.get('dimensions'), list) else []:
            key = dimension.get('id') if isinstance(dimension, dict) else None
            if isinstance(key, str) and key in by_id and _valid_ai_dimension(dimension, sources) and by_id[key]['basis'] != 'evidence':
                by_id[key] = copy.deepcopy(dimension)
                by_id[key].update(score=max(1, dimension['score']), basis='evidence')
                valid_count += 1
    for key in ('eligibility', 'advancement'):
        if isinstance(ai.get(key), dict):
            result[key] = copy.deepcopy(ai[key])
    if isinstance(ai.get('warnings'), list):
        result['warnings'] = copy.deepcopy(ai['warnings'])
    if ai.get('method') != 'estimate' and isinstance(ai.get('evaluated_at'), str):
        result['evaluated_at'] = ai['evaluated_at']
    original_status = ai.get('ai_status', ai.get('status') if ai.get('method') != 'estimate' else None)
    if isinstance(original_status, str) and original_status in STATUSES:
        result['ai_status'] = original_status
    result['dimensions'] = [by_id[key] for key in DIMENSIONS]
    result['method'] = 'ai' if valid_count == 6 else 'hybrid' if valid_count else 'estimate'
    if valid_count == 6 and isinstance(ai.get('status'), str) and ai['status'] in STATUSES:
        result['status'] = ai['status']
    if valid_count < 6:
        result['warnings'].append(_ESTIMATE_WARNING)
    result = weighted_rating(result, profile)
    if valid_count < 6:
        result['total'] = None
    return result
