'use client';
import {useEffect,useState} from 'react';
import {parseFacts,type Facts} from '@/lib/assistant-client';
export function AssistantConditions({facts,onSave,disabled}:{facts:Facts;onSave:(facts:Facts)=>Promise<void>;disabled:boolean}){
  const [values,setValues]=useState<Record<string,string>>({}),[error,setError]=useState('');const snapshot=JSON.stringify(facts);
  useEffect(()=>{setValues(Object.fromEntries(Object.entries(JSON.parse(snapshot)).map(([k,v])=>[k,String(v)])));},[snapshot]);
  async function save(){try{const raw=Object.fromEntries(Object.entries(values).filter(([,v])=>v.trim()).map(([k,v])=>[k,['graduation_year','cet4_score','rank_percent'].includes(k)?Number(v):v]));await onSave(parseFacts(raw));setError('');}catch{setError('请检查填写内容；届别、四级分数和排名百分比需为有效整数。');}}
  const labels=[['graduation_year','毕业年份，如2027'],['education','学籍层次，如本科'],['school','学校全称'],['college','学院全称'],['cet4_score','英语四级成绩，0—710'],['rank_percent','成绩排名前百分之几，0—100']];
  return <details className="assistant-conditions"><summary>本次条件对照（选填）</summary><p>用于所选通知的已知条件核对，不写入“我的方向”。缺少的条件保持未知；填写内容会随本次问题发送给 DeepSeek。</p><div className="assistant-condition-fields">{labels.map(([key,label])=><label key={key}>{label}<input aria-label={label} value={values[key]??''} maxLength={100} inputMode={['graduation_year','cet4_score','rank_percent'].includes(key)?'numeric':undefined} disabled={disabled} onChange={e=>setValues(old=>({...old,[key]:e.target.value}))}/></label>)}</div>{error&&<p role="alert">{error}</p>}<div className="action-buttons"><button type="button" className="button button-secondary" disabled={disabled} onClick={()=>void save()}>保存本次条件</button><button type="button" className="text-link" disabled={disabled} onClick={()=>void onSave({}).then(()=>setValues({})).catch(()=>setError('条件未清除，请重试。'))}>清除本次条件</button></div></details>;
}
