"""One primary category per notice, derived from saved public text only.

The rules read the participation purpose (what a reader would do with the notice), not
who hosts it or which topic it mentions in passing. Nothing here writes, fetches or calls
a model, so both sources share the same read-only projection.
"""
import re
from enum import Enum


class PrimaryCategory(str, Enum):
    VOLUNTEER = "志愿服务"
    SPORTS = "体育运动"
    COMPETITION = "学科竞赛"
    ACADEMIC = "学术交流"
    RESEARCH = "科研升学"
    CAREER = "就业创业"
    ARTS = "文化艺术"
    CAMPUS = "校园服务"
    UNKNOWN = "unknown"


# --- The post the reader is offered ---------------------------------------------------
# A notice can name a volunteer association while inviting the reader to a lecture, a ball
# game can recruit volunteers instead of players, and a notice can describe what its staff
# volunteers do. So a post only counts when the same clause offers it: the role must not be
# part of an organiser's name, must not be followed by a duty, and must be joined to a
# recruiting action that is not negated.
_CLAUSE = re.compile(r"[。！？；，、：:;!?\n]+")
_NOT_SERVICE = re.compile(r"填报志愿|志愿填报|志愿选择|志愿投档|志愿录取|高考志愿")
_SERVICE_ROLE = re.compile(r"志愿者|义工|志愿服务")
# 招募/招新 offer a post; 报名 and 成为 are what a reader does once one exists.
_RECRUITING = re.compile(r"招募|招新|征集|诚招|急招|招聘|招募令")
_APPLYING = re.compile(r"招募|招新|征集|诚招|急招|招聘|招募令|报名|成为")
_POST_NOUN = re.compile(r"岗位|名额")
# 青年志愿者协会 / 志愿服务总队 are names, not posts. Only suffixes that end a proper name
# are listed, so 志愿者部招新 and 志愿服务队招新 still read as a post on offer.
_ORG_SUFFIX = re.compile(r"^(协会|服务队|服务总队|总队|联合会|分会|总会|团委|团支部|学生会|研究生会|团队)")
# 志愿者负责报名审核 describes staff doing a job; the reader is not offered that post.
_DUTY = re.compile(r"负责|协助|承担|担任|保障|全程|主要")
_DUTY_WINDOW = 6
# 不招募志愿者 is not a recruitment; the window is short so 仅招募 keeps its meaning.
_NEGATION = re.compile(r"不|未|无|非|勿|禁止|谢绝")
_NEGATION_WINDOW = 3

# --- The deciding words, most specific first --------------------------------------------
# A named contest beats the topic it is about; a culture form beats the talk it is wrapped
# in (美育讲座); a camp and a career offer name the reader's goal, so they keep priority
# over the form the notice is delivered in; a lecture names what the reader attends, so it
# beats a subject word such as 体育 that only describes the topic.
_DECIDING_RULES: tuple[tuple[PrimaryCategory, re.Pattern[str]], ...] = (
    (PrimaryCategory.COMPETITION, re.compile(r"竞赛|大赛|技能赛|挑战杯|数学建模|建模|绘图|制图|程序设计|算法")),
    (PrimaryCategory.ARTS, re.compile(r"美育|演出|音乐会|话剧|展览|书画展|摄影展|文艺|合唱|舞蹈")),
    (PrimaryCategory.RESEARCH, re.compile(r"夏令营|学术营|科研招募|研究生招生|招生宣讲|推免|保研|直博|硕士|博士")),
    (PrimaryCategory.CAREER, re.compile(r"招聘|校招|实习|就业|创业|职业规划|求职|生涯规划")),
    (PrimaryCategory.ACADEMIC, re.compile(r"讲座|沙龙|讲堂|论坛|研讨|学术会议|大会|报告会")),
)

# --- Only consulted when the deciding words say nothing ---------------------------------
# 培训/工作坊 name the format rather than the purpose, a named sport decides on its own
# (篮球比赛 is a match, not a separate contest), and a contest word with no sport attached
# is read as 学科竞赛.
_SUBJECT_RULES: tuple[tuple[PrimaryCategory, re.Pattern[str]], ...] = (
    (PrimaryCategory.ACADEMIC, re.compile(r"培训|工作坊|公开课|观摩课|教研")),
    (PrimaryCategory.SPORTS, re.compile(r"运动会|大运会|体育|篮球|足球|排球|羽毛球|乒乓球|网球|田径|游泳|马拉松|校队|运动员|健美操|体操")),
    (PrimaryCategory.COMPETITION, re.compile(r"比赛|赛")),
    (PrimaryCategory.CAMPUS, re.compile(r"四[、,，]?\s*六级|四级|六级|CET|选课|教务|学籍|成绩|学生票|校园卡|报销|毕业论文|公示|通识|办事指南|服务指南|学分|宣讲团")),
)

# Two signups joined by a coordinator with no stated priority cannot be given one category.
_COORDINATOR = re.compile(r"以及|与|和|及|、|＋|\+|/|／|&")
_COORDINATOR_GAP_BEFORE = 6
_COORDINATOR_GAP_AFTER = 8

_LEAD_LIMIT = 800


def _negated(clause: str, action: re.Match[str]) -> bool:
    return bool(_NEGATION.search(clause[max(0, action.start() - _NEGATION_WINDOW):action.start()]))


def _offers_a_post(clause: str) -> bool:
    if not _SERVICE_ROLE.search(clause) or _NOT_SERVICE.search(clause):
        return False
    for role in _SERVICE_ROLE.finditer(clause):
        if _ORG_SUFFIX.match(clause[role.end():]):
            continue
        # 招募志愿者负责签到 recruits first and assigns a duty second: still a post.
        if any(not _negated(clause, action) for action in _RECRUITING.finditer(clause)):
            return True
        # 志愿者负责报名审核 is staff at work, so nothing is offered to the reader.
        if _DUTY.search(clause[role.end():role.end() + _DUTY_WINDOW]):
            continue
        if any(not _negated(clause, action) for action in _APPLYING.finditer(clause)):
            return True
        if _POST_NOUN.search(clause):
            return True
    return False


def _volunteer_post(value: str) -> bool:
    return any(_offers_a_post(clause) for clause in _CLAUSE.split(value))


def _matches(value: str) -> list[tuple[int, int, PrimaryCategory]]:
    found: list[tuple[int, int, PrimaryCategory]] = []
    for category, pattern in _DECIDING_RULES + _SUBJECT_RULES:
        found.extend((match.start(), match.end(), category) for match in pattern.finditer(value))
    return found


def _states_two_purposes(value: str) -> bool:
    """True when a coordinator joins two different known subjects with no stated priority.

    Spans that contain the coordinator (四、六级, 田径、篮球) stay one item, so only a real
    coordination between two different subjects counts.
    """
    found = _matches(value)
    if len({category for _, _, category in found}) < 2:
        return False
    for coordinator in _COORDINATOR.finditer(value):
        before = {category for _, end, category in found
                  if end <= coordinator.start() and coordinator.start() - end <= _COORDINATOR_GAP_BEFORE}
        after = {category for start, _, category in found
                 if start >= coordinator.end() and start - coordinator.end() <= _COORDINATOR_GAP_AFTER}
        if before and after and before != after:
            return True
    return False


def _purpose(value: str) -> PrimaryCategory | None:
    """The purpose a single field states, or None when it states nothing.

    A coordination between two different subjects is checked first: 篮球赛与建模竞赛 has
    two purposes, so no single word list may pick one of them.
    """
    if _states_two_purposes(value):
        return PrimaryCategory.UNKNOWN
    for category, pattern in _DECIDING_RULES + _SUBJECT_RULES:
        if pattern.search(value):
            return category
    return None


def classify_primary_category(*, title: str, text: str) -> PrimaryCategory:
    """Return exactly one category; unknown when the saved text does not decide it.

    The post decides first, even when it only appears in the saved body: a ball game that
    recruits volunteers is a volunteering notice, so one topic word in the title must not
    skip an explicit post. Otherwise the title's own purpose decides, and the body is read
    only when the title says nothing about the purpose.
    """
    body = text[:_LEAD_LIMIT]
    if _volunteer_post(title) or _volunteer_post(body):
        return PrimaryCategory.VOLUNTEER
    for value in (title, body):
        found = _purpose(value)
        if found is not None:
            return found
    return PrimaryCategory.UNKNOWN
