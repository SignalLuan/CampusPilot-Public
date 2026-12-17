"""Prepare public review candidates, without labelling them human gold."""
import hashlib,json,re
from pathlib import Path
root=Path(__file__).resolve().parents[1]

def prepare():
    catalog=json.loads((root/'data/public_catalog.json').read_text(encoding='utf-8'))
    result=[]
    for entry in catalog['samples']:
        path=root/'data/samples'/entry['directory']/'source.txt'
        raw=path.read_bytes();text=raw.decode('utf-8-sig');selected=0
        for clause in re.split(r'[。；\n]',text):
            clause=clause.strip()
            if not re.search(r'截止|条件|材料|报名|提交',clause) or not 8<=len(clause)<=400:continue
            if '@' in clause or re.search(r'\d{11}',clause):continue
            result.append(dict(id=entry['id']+'-'+str(selected+1),source_file=path.relative_to(root).as_posix(),source_sha256=hashlib.sha256(raw).hexdigest(),excerpt=clause,
                annotation_status='pending_human_review',fields={'date_role':None,'deadline':None,'eligibility':None,'materials':None},reviewer=None,reviewed_at=None))
            selected+=1
            if selected==5:break
    return dict(version=1,human_gold=False,candidates=result,note='候选来自现有公开参考通知；字段尚未由人工核验，不计入真实抽取准确率。')

if __name__=='__main__':
    result=prepare();path=root/'data/eval/public-review-candidates.json';path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'candidates':len(result['candidates']),'human_gold':False}))
