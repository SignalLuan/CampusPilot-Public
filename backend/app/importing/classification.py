import re

def classify_notice(title,text):
    lead=(title or '')+'\n'+text[:6000]
    if re.search(r'圆满落幕|成功举办|比赛回顾|赛事回顾|斩获|喜获',lead):return 'historical_report'
    if re.search(r'正式开放|开放时间|开放安排|学习空间.{0,20}(?:落地|启用|开放)|欢迎借阅',lead) and not re.search(r'报名|招募|申请',title or ''):return 'opening_information'
    if re.search(r'报名|通知|招募|申请',lead):return 'opportunity_notice'
    return 'information_notice'
