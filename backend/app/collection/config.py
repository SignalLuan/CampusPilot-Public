from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    list_url: str
    body_class: str | None = None
    allow_wechat: bool = False
    list_class: str | None = 'newslist'
    expected_account: str | None = None
    wechat_only: bool = False
    seed_urls: tuple[str, ...] = ()
    article_pattern: str = r'/(?:article|node)/\d+'
    web_profile: str | None = None
    initial_backfill_days: int = 0

    @property
    def host(self):
        return urlsplit(self.list_url).hostname


SOURCES = (
    Source('wx-sysu-jwb', '中山大学教务部', 'https://jwb.sysu.edu.cn/newscenter/notice', allow_wechat=True, expected_account='中山大学教务部', wechat_only=True),
    Source('wx-sysu-tiyu', '中大体育', 'https://mp.weixin.qq.com/mp/profile_ext?action=home&__biz=MzU3MDg0OTA5MA==&scene=124', allow_wechat=True, list_class=None, expected_account='中大体育', wechat_only=True, seed_urls=('https://mp.weixin.qq.com/s/o1EXKpc8l2Pa2HV0fqm5Aw',)),
    Source('wx-sysu', '中山大学', 'https://www.sysu.edu.cn/', allow_wechat=True, list_class='ablink', expected_account='中山大学', wechat_only=True),
    Source('college-sysu-sges', '中山大学遥感科学与技术学院', 'https://sges.sysu.edu.cn/', allow_wechat=True, list_class=None, expected_account='中山大学遥感科学与技术学院', article_pattern=r'/article/\d+'),
    Source('college-sysu-ise', '中山大学智能工程学院', 'https://ise.sysu.edu.cn/', allow_wechat=True, list_class=None, expected_account='中山大学智能工程学院', article_pattern=r'/article/\d+'),
    Source('college-sysu-sece', '中山大学电子与通信工程学院', 'https://sece.sysu.edu.cn/', body_class='cont', allow_wechat=True, list_class=None, expected_account='中山大学电子与通信工程学院', article_pattern=r'/(?:news|zs/zs\d+|edu/edu\d+|student/student\d+|research/research\d+|rc/rc\d+)/\d+\.htm'),
    Source('public-sysu-news', '中山大学·官网新闻', 'https://www.sysu.edu.cn/', list_class=None, article_pattern=r'/(?:news/)?info/\d+/\d+\.htm', web_profile='sysu-news', initial_backfill_days=7),
    Source('public-sysu-jwb', '中山大学教务部·官网通知', 'https://jwb.sysu.edu.cn/newscenter/notice', list_class=None, web_profile='sysu-drupal', initial_backfill_days=7),
    Source('public-sysu-xsc', '中山大学学工部·官网公开信息', 'https://xsc.sysu.edu.cn/', list_class=None, web_profile='sysu-drupal', initial_backfill_days=7),
    Source('public-scut-news', '华南理工大学·官网新闻', 'https://news.scut.edu.cn/', list_class=None, article_pattern=r'/\d{4}/\d{4}/c\d+a\d+/page\.htm', web_profile='scut-news', initial_backfill_days=7),
    Source('public-scut-student', '华南理工大学学工部·公开通知', 'https://www2.scut.edu.cn/student/xxgg/list.htm', list_class=None, article_pattern=r'/student/\d{4}/\d{4}/c\d+a\d+/page\.htm', web_profile='scut-student', initial_backfill_days=7),
    Source('public-scut-youth', '华南理工大学团委·工作通知', 'https://www2.scut.edu.cn/youth/', list_class=None, article_pattern=r'/youth/\d{4}/\d{4}/c25651a\d+/page\.htm', web_profile='scut-youth', initial_backfill_days=7),
)
INTERVAL_SECONDS = 3600
DAILY_CALL_LIMIT = 6
CALLS_PER_TICK = 2
ARTICLES_PER_TICK = 6
