"""Offline deterministic replay. No network, model credentials or private profiles."""
import argparse,hashlib,json,sys
from pathlib import Path
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'backend'))
from app.eligibility.rules import evaluate

def replay(path):
    dataset=json.loads(Path(path).read_text(encoding='utf-8'))
    if dataset.get('version')!=1 or not isinstance(dataset.get('cases'),list):raise ValueError('invalid_dataset')
    rows=[];unsupported=0;tp=fp=fn=0
    for case in dataset['cases']:
        text=case['text'];doc=dict(key='reference:eval_'+case['id'],title='合成条件案例',text=text,complete=case.get('complete',True),href='/opportunities/eval_'+case['id'],fingerprint=hashlib.sha256(text.encode()).hexdigest())
        result=evaluate(doc,case['facts'],as_of=dataset['as_of'])
        expected_fields=set(case['expected_fields'])
        actual_fields={c['field'] for c in result['checks'] if c['field']!='unresolved'}
        tp+=len(expected_fields&actual_fields);fp+=len(actual_fields-expected_fields);fn+=len(expected_fields-actual_fields)
        unsupported+=sum(c['evidence']['excerpt'] not in text for c in result['checks'])
        rows.append(dict(id=case['id'],expected=case['expected'],actual=result['status'],passed=result['status']==case['expected'],missing_fields=sorted(expected_fields-actual_fields),extra_fields=sorted(actual_fields-expected_fields)))
    return dict(dataset_kind=dataset.get('kind','unverified'),human_gold=dataset.get('human_gold') is True,
        samples=len(rows),passed=sum(r['passed'] for r in rows),failed=[r for r in rows if not r['passed']],
        evidence_membership_violations=unsupported,field_precision=tp/(tp+fp) if tp+fp else 1.0,field_recall=tp/(tp+fn) if tp+fn else 1.0,
        scope='固定合成输入的规则回放，不是模型准确率或语义幻觉率。',cases=rows)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--cases',type=Path,default=root/'data/eval/conditions.json');parser.add_argument('--output',type=Path)
    args=parser.parse_args();result=replay(args.cases)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('cases','failed')},ensure_ascii=True))
    raise SystemExit(1 if result['failed'] or result['evidence_membership_violations'] else 0)
