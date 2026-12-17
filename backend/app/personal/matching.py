"""Bounded, explainable lexical matching, not a qualification or semantic model."""
import re
from app.search import SEARCH_TERM_GROUPS, search_match

RULE_VERSION = 'interests-v3-public-phrase-evidence'
FIELDS = ('goals', 'ideas', 'strengths', 'focus', 'interests', 'needs', 'avoid')
LABELS = dict(zip(FIELDS, ('目标', '想法', '特长', '关注点', '兴趣爱好', '当前需求', '暂不关注')))
# Shared concepts are intentionally narrow. Sport themes do not imply volunteering,
# research does not imply every lecture, and skills are not eligibility claims.
CONCEPTS = (
    ('无人机', '航拍', 'UAV'), ('遥感', 'remote sensing'),
    ('摄影', '拍照', '影像创作'), ('视频', '剪辑', '短片', '影视'),
    ('Python',), ('编程', '程序设计', '软件开发', '代码'),
    ('人工智能', 'AI', '机器学习', '深度学习', '大模型'),
    ('数学建模', '建模竞赛'), ('机器人', 'robotics'), ('数据分析', '数据科学'),
    ('设计', '平面设计', '视觉设计'), ('绘画', '绘图', '美术'),
    ('写作', '征文', '文学创作'), ('音乐', '演唱', '合唱', '乐器'),
    ('舞蹈', '舞台表演'), ('戏剧', '话剧'), ('辩论', '演讲'),
    ('篮球',), ('足球',), ('羽毛球',), ('乒乓球',), ('网球',),
    ('游泳',), ('跑步', '田径', '马拉松'), ('健身',),
    ('志愿服务', '志愿活动', '志愿者', '义工', '公益'),
    ('实习', '实习生'), ('就业', '求职', '招聘', '秋招', '春招'),
    ('创业', '创新创业'), ('科研', '研究助理', '科研助理'),
    ('升学', '考研', '保研', '推免', '研究生招生', '夏令营'),
    ('奖学金', '奖助学金'), ('留学', '海外交流', '交换生'),
    ('英语', '英文'), ('日语',), ('法语',), ('德语',),
    ('竞赛', '大赛', '比赛'), ('讲座', '学术报告', '论坛'),
    ('培训', '工作坊', '公开课'), ('社团', '学生组织'),
)
NEGATIVE = re.compile(r'不喜欢|不想|不关注|不考虑|不需要|不感兴趣|暂不|不要|排除|不参加|不安排|不提供|不涉及|不招募|不组织|取消')
GENERIC = re.compile(r'^(?:学习|成长|提升|自己|自我|能力|机会|活动|信息|需求|想法|目标|一些|更多|的|有趣|新东西|可能性|探索|发展|尝试|参与|参加|了解|提升自己|学习成长|属于自己的可能性)+$')
LEADING = re.compile(r'^(?:我|目前|最近|未来|想要|想找到|想找|想|希望|计划|喜欢|擅长|关注|需要|学习|了解|参加|做|找到|寻找|不喜欢|不想|暂不关注|暂不|不关注|不考虑|不参加|不需要|不感兴趣|不要|排除)+')
TRAILING_NEGATIVE = re.compile(r'(?:我)?(?:不感兴趣|不喜欢|不想参加|暂不考虑|暂不关注|不考虑).*$')
SEARCH_ALIASES = {term:group for group in SEARCH_TERM_GROUPS for term in group}
SEARCH_PATTERN = re.compile('|'.join(re.escape(term) for term in sorted(SEARCH_ALIASES,key=len,reverse=True)))


def phrase_pattern(word):
    """Expand only known words while retaining every surrounding phrase part."""
    parts=[];cursor=0
    for match in SEARCH_PATTERN.finditer(word):
        parts.extend((re.escape(word[cursor:match.start()]), '(?:'+'|'.join(re.escape(alias) for alias in SEARCH_ALIASES[match.group()])+')'))
        cursor=match.end()
    parts.append(re.escape(word[cursor:]))
    return ''.join(parts)


def occurrences(text, word):
    # ASCII tokens such as AI must not match the middle of an unrelated word.
    pattern = phrase_pattern(word)
    if word.isascii():
        pattern = r'(?<![A-Za-z0-9])' + pattern + r'(?![A-Za-z0-9])'
    return list(re.finditer(pattern, text, re.I))


def negative_at(text, start):
    prefix = re.split(r'[。！？；;，,\n]', text[max(0, start-20):start])[-1]
    return bool(NEGATIVE.search(prefix))


def concepts(value, *, excluded=False):
    result = []
    for clause in re.split(r'[。！？；;，,\n]|但是|不过|然而|但', value):
        cursor = 0
        for segment in re.split(r'、|以及|还有|和|与', clause):
            offset = clause.find(segment, cursor)
            cursor = offset + len(segment)
            if not segment.strip():
                continue
            # Explicit exclusions preserve the complete concrete phrase. An
            # avoided 摄影比赛 must not exclude every 摄影 article or every 比赛.
            negative=excluded or negative_at(clause,offset) or bool(NEGATIVE.search(segment))
            if negative:
                phrase=TRAILING_NEGATIVE.sub('',LEADING.sub('',segment)).strip(' ：:')
                if 2 <= len(phrase) <= 24 and not GENERIC.fullmatch(phrase):
                    aliases=next((group for group in CONCEPTS if phrase.lower() in [term.lower() for term in group]),(phrase,))
                    result.append((aliases,phrase,True))
                continue
            # Topic + activity phrases retain their joint meaning. Splitting
            # 摄影比赛 into independent 摄影 / 比赛 would recommend unrelated sports.
            groups=[(group,[m for alias in group for m in occurrences(segment,alias)]) for group in CONCEPTS]
            groups=[(group,matches) for group,matches in groups if matches]
            if len(groups)>1 and any(group[0] in ('竞赛','讲座','培训') for group,_ in groups):
                matches=[m for _,found_matches in groups for m in found_matches]
                begin,end=min(m.start() for m in matches),max(m.end() for m in matches)
                phrase=segment[begin:end]
                if 2 <= len(phrase) <= 24:
                    alias=phrase
                    topics=[m for group,found_matches in groups if group[0] not in ('竞赛','讲座','培训') for m in found_matches]
                    activities=[m for group,found_matches in groups if group[0] in ('竞赛','讲座','培训') for m in found_matches]
                    glue=[]
                    for activity in activities:
                        preceding=[topic for topic in topics if topic.end()<=activity.start()]
                        if preceding:
                            topic=max(preceding,key=lambda match:match.end())
                            if segment[topic.end():activity.start()] in ('相关','相关的','的'):
                                glue.append((topic.end()-begin,activity.start()-begin))
                    for left,right in sorted(set(glue),reverse=True):
                        alias=alias[:left]+alias[right:]
                    result.append(((phrase,alias) if alias!=phrase else (phrase,),phrase,False))
                    continue
            found = False
            for aliases in CONCEPTS:
                matches = [match for alias in aliases for match in occurrences(segment, alias)]
                if matches:
                    match = min(matches, key=lambda m: m.start())
                    suffix_negative = bool(re.match(r'(?:我)?(?:不感兴趣|不喜欢|不想参加|暂不考虑|暂不关注|不考虑)', segment[match.end():]))
                    result.append((aliases, match.group(0), excluded or negative_at(clause, offset+match.start()) or suffix_negative))
                    found = True
            if not found:
                phrase = LEADING.sub('',segment).strip(' ：:')
                if 2 <= len(phrase) <= 24 and not GENERIC.fullmatch(phrase):
                    # An unfamiliar concrete phrase can still match literally.
                    result.append(((phrase,), phrase, excluded or negative_at(clause, offset) or bool(NEGATIVE.search(segment))))
    return result[:40]


def evidence(title, text, aliases):
    for location, source in (('title', title), ('body', text)):
        for alias in aliases:
            if not search_match(alias,source):
                continue
            for match in occurrences(source, alias):
                if negative_at(source, match.start()):
                    continue
                begin, end = max(0, match.start()-35), min(len(source), match.end()+65)
                return dict(word=source[match.start():match.end()], location=location, excerpt=source[begin:end])
    return None


def match_article(profile, title, text):
    reasons, excluded, unrecognized = [], [], []
    for field in FIELDS:
        value = profile.get(field, '')
        parsed = concepts(value, excluded=field == 'avoid')
        if value.strip() and not parsed:
            unrecognized.append(field)
        for aliases, original, is_excluded in parsed:
            proof = evidence(title, text, aliases)
            if proof:
                entry = dict(field=field, label=LABELS[field], profile_excerpt=original, **proof)
                (excluded if is_excluded else reasons).append(entry)
    return dict(status='excluded' if excluded else 'related' if reasons else 'undetermined',
                reasons=reasons[:12], excluded=excluded[:12], unrecognized=unrecognized)
