"""Conservative, versioned conditions grounded in saved public body clauses."""
import re
from datetime import date,datetime
from zoneinfo import ZoneInfo

VERSION='eligibility-v1'
FIELDS={'graduation_year','education','school','college','cet4_score','rank_percent'}

def validate_facts(value):
    if not isinstance(value,dict) or set(value)-FIELDS:raise ValueError('invalid_facts')
    result={}
    for key,item in value.items():
        if item in ('',None):continue
        if key in ('graduation_year','cet4_score','rank_percent'):
            bounds={'graduation_year':(2000,2100),'cet4_score':(0,710),'rank_percent':(0,100)}[key]
            if type(item) is not int or not bounds[0]<=item<=bounds[1]:raise ValueError('invalid_facts')
        elif not isinstance(item,str) or not item.strip() or len(item)>100:raise ValueError('invalid_facts')
        result[key]=item.strip() if isinstance(item,str) else item
    return result

def evaluate(document,facts,*,as_of=None):
    facts=validate_facts(facts)
    today=date.fromisoformat(as_of) if as_of else datetime.now(ZoneInfo('Asia/Shanghai')).date()
    text=document['text'];checks=[];warnings=[]
    if isinstance(document.get('parts'),list):
        text='\n'.join(p['text'] for p in document['parts'] if p.get('source_id')=='body' and isinstance(p.get('text'),str))
        if any(p.get('source_id')!='body' for p in document['parts']):warnings.append('图片及附件文字未作为资格裁定依据，请人工核对。')
    if not document.get('complete'):warnings.append('已读取范围不完整，不能据此确认全部条件。')
    def add(clause,field,operator,expected,label):
        actual=today.isoformat() if field=='as_of' else facts.get(field)
        if actual is None:status='unknown'
        elif operator=='eq':status='pass' if actual==expected else 'fail'
        elif operator=='gte':status='pass' if actual>=expected else 'fail'
        elif operator=='lte':status='pass' if actual<=expected else 'fail'
        elif operator=='before':status='pass' if actual<expected else 'fail' if actual>expected else 'unknown'
        else:status='unknown'
        checks.append(dict(field=field,operator=operator,expected=expected,actual=actual,status=status,label=label,
            evidence=dict(notice_id=document['key'],href=document['href'],fingerprint=document['fingerprint'],excerpt=clause)))
    for raw in re.split(r'[。；;\n]',text):
        if len(checks)>=180:
            warnings.append('条件数量超过本次自动核对范围，其余条件须人工核对。');break
        clause=raw.strip()
        if not clause:continue
        if not re.search(r'报名|申请|仅限|须|需|要求|条件|四级|排名|截止',clause):continue
        if re.search(r'或|之一|任一|不要求|无需|不限|除外|不得|不接受|优先|审核|资格取消',clause):
            add(clause,'unresolved','unknown',None,'复合、否定或需审核条件，人工核对');continue
        found=False
        if match:=re.search(r'(20\d{2})\s*届',clause):
            add(clause,'graduation_year','eq',int(match[1]),'毕业届别');found=True
        if '本科生' in clause:
            add(clause,'education','eq','本科','学籍层次');found=True
        if match:=re.search(r'仅限\s*([^，,：:]{2,35}大学)\s*(?:在校|学生|报名)',clause):
            add(clause,'school','eq',match[1],'学校');found=True
        if match:=re.search(r'(?:仅限|须为)\s*([^，,：:]{2,35}学院)\s*(?:在校|学生|报名)',clause):
            add(clause,'college','eq',match[1],'学院');found=True
        if match:=re.search(r'(?:英语)?四级(?:考试)?(?:成绩)?\s*(?:不低于|至少|达到|≥)\s*(\d{3})\s*分',clause):
            add(clause,'cet4_score','gte',int(match[1]),'英语四级');found=True
        if match:=re.search(r'排名(?:在)?前\s*(\d{1,3})\s*[%％]',clause):
            add(clause,'rank_percent','lte',int(match[1]),'成绩排名百分比');found=True
        if '截止' in clause and ('报名' in clause or '申请' in clause):
            match=re.search(r'截止(?:时间|日期)?[为至到于:：\s]*(20\d{2})年\s*(\d{1,2})月\s*(\d{1,2})日',clause)
            try:deadline=date(*map(int,match.groups())).isoformat() if match else None
            except ValueError:deadline=None
            if deadline:add(clause,'as_of','before',deadline,'报名截止日期')
            else:add(clause,'unresolved','unknown',None,'截止日期缺少年份或无效，不补造年份')
            found=True
        # Clauses with further hard restrictions remain unknown even after a recognized comparison.
        if not found or re.search(r'专业|推荐信|资格证|党员|团员|年龄|奖项|无违纪|绩点|学分|身体|自费',clause):
            add(clause,'unresolved','unknown',None,'当前规则未覆盖的要求，须核对原文')
        elif found:
            remainder=clause
            for pattern in (r'20\d{2}\s*届',r'本科生',r'(?:英语)?四级(?:考试)?(?:成绩)?\s*(?:不低于|至少|达到|≥)\s*\d{3}\s*分',r'排名(?:在)?前\s*\d{1,3}\s*[%％]',r'20\d{2}年\s*\d{1,2}月\s*\d{1,2}日',r'仅限\s*[^，,：:]{2,35}(?:大学|学院)\s*(?:在校|学生|报名)'):
                remainder=re.sub(pattern,'',remainder)
            remainder=re.sub(r'仅限|面向|报名|申请|截止|时间|日期|要求|条件|需|须|为|且|并且|以及|的|[\s，,：:、]','',remainder)
            if remainder and not any(c['field']=='unresolved' and c['evidence']['excerpt']==clause for c in checks):
                add(clause,'unresolved','unknown',None,'存在未完整解析的条件，不据部分匹配判定符合')
        if any(c['field']=='unresolved' and c['evidence']['excerpt']==clause for c in checks):
            for c in checks:
                if c['evidence']['excerpt']==clause:c['status']='unknown'
    conflicts={c['field'] for c in checks if c['field']!='unresolved' and len({str(r['expected']) for r in checks if r['field']==c['field']})>1}
    if conflicts:
        warnings.append('同一条件存在不同要求，无法自动确定适用范围，请核对冲突原文。')
        for c in checks:
            if c['field'] in conflicts:c['status']='unknown'
    if not checks:warnings.append('没有识别出可直接核对的完整条件，不能据此判断符合。')
    status='unknown' if conflicts else 'fail' if any(c['status']=='fail' for c in checks) else 'pass' if checks and not warnings and all(c['status']=='pass' for c in checks) else 'unknown'
    return dict(version=VERSION,status=status,checks=checks,warnings=warnings,as_of=today.isoformat(),
                scope='仅核对明确已知条件；不替代主办方审核。')
