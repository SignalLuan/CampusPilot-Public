'use client';
import Link from 'next/link';
import {useAuth} from './auth';
import {useEffect,useRef,useState,type FormEvent} from 'react';
import {emptyProfile,type DirectionProfile,type ProfileField} from '@/lib/profile-client';
import {usePersonal} from './personal-match';
import {DirectionPreferenceFields} from './direction-rating';
import {defaultEvaluation} from '@/lib/direction-scoring';

const FIELDS:{key:ProfileField;title:string;hint:string;placeholder:string}[]=[
  {key:'goals',title:'我的目标',hint:'接下来希望实现什么？',placeholder:'这学期想参加无人机项目，积累作品，为实习做准备。'},
  {key:'ideas',title:'我的想法',hint:'还没成形的念头，也可以写在这里。',placeholder:'想把摄影和校园故事结合，试着做一个短片。'},
  {key:'strengths',title:'我的特长',hint:'擅长什么，或愿意贡献什么？',placeholder:'Python、视频剪辑、文案写作，也擅长组织活动。'},
  {key:'focus',title:'我关注的点',hint:'希望持续追踪的话题和方向。',placeholder:'遥感、人工智能、创新创业、海外交流。'},
  {key:'interests',title:'我的兴趣爱好',hint:'愿意花时间去做的事。',placeholder:'摄影、篮球、音乐、志愿服务。'},
  {key:'needs',title:'我现在的需求',hint:'眼下最希望找到什么机会或支持？',placeholder:'找暑期实习，找数学建模队友，参加摄影工作坊。'},
];

export function ProfilePage(){
  const {snapshot,loading,error,reload,persist}=usePersonal();
  const {session,loading:authLoading,error:authError,reload:reloadAuth}=useAuth();
  const [draft,setDraft]=useState<DirectionProfile>(emptyProfile),[busy,setBusy]=useState(false),[message,setMessage]=useState(''),[saveError,setSaveError]=useState(''),[confirmDelete,setConfirmDelete]=useState(false);
  const initialized=useRef(false);
  useEffect(()=>{if(snapshot&&!initialized.current){setDraft(snapshot.profile??emptyProfile());initialized.current=true;}},[snapshot]);
  async function save(event:FormEvent){
    event.preventDefault();setBusy(true);setMessage('');setSaveError('');
    try{const result=await persist({...draft,evaluation:draft.evaluation??defaultEvaluation()});setDraft(result.profile??emptyProfile());setMessage(result.error?'方向已保存。文章扫描暂时失败，后台会重试。':'方向已保存，已有文章已重新匹配。之后的新文章会由后台自动对照。');}
    catch(e){setSaveError(e instanceof Error?e.message:'保存失败，请重试。');}finally{setBusy(false);}
  }
  async function remove(){
    setBusy(true);setMessage('');setSaveError('');
    try{await persist(null);setDraft(emptyProfile());setConfirmDelete(false);setMessage('已删除个人信息与匹配结果。之后将停止个人匹配。');}
    catch{setSaveError('删除未完成，已保存的信息可能仍在，请重试。');}finally{setBusy(false);}
  }
  if(authLoading)return <main id="main" className="page-shell"><p role="status">正在读取登录状态…</p></main>;
  if(!session)return <main id="main" className="page-shell"><p role="alert">{authError??'暂时无法读取登录状态。'}</p><button type="button" className="text-link" onClick={()=>void reloadAuth()}>重新读取</button></main>;
  if(session.mode==='accounts'&&!session.user)return <main id="main" className="page-shell direction-page"><h1>我的方向</h1><p>登录后即可编辑个人方向，查看属于你的匹配结果。</p><Link className="button button-primary" href="/account">登录 / 注册</Link></main>;
  const filled=FIELDS.filter(({key})=>(snapshot?.profile?.[key]??'').trim()).length;
  return <main id="main" className="page-shell direction-page">
    <section className="direction-hero"><div><h1>编辑我的方向</h1><Link href="/" className="text-link">← 返回推荐首页</Link></div></section>
    {error&&<div className="direction-notice" role="alert">{error} <button className="text-link" type="button" onClick={()=>void reload()}>重新读取</button></div>}
    <div className="direction-workspace"><section aria-labelledby="direction-form-heading">
      <div className="direction-section-title"><div><h2 id="direction-form-heading">我的方向与需要</h2></div><span>{snapshot?.profile?(session.mode==='accounts'?'已保存到你的账号':'已在本机保存'):'从你最确定的一点开始'}</span></div>
      <p className="secondary-text">每项都可以留空。写具体主题或机会，会更容易找到关联；多个关注点可用逗号分开。</p>
      <form onSubmit={save} className="direction-form">
        <fieldset disabled={busy||loading||!initialized.current}><legend className="visually-hidden">个人方向</legend><div className="direction-fields">{FIELDS.map((f,index)=><div className="direction-field" key={f.key}><label htmlFor={'direction-'+f.key}><span className="direction-number">0{index+1}</span>{f.title}</label><p>{f.hint}</p><textarea id={'direction-'+f.key} name={f.key} maxLength={2000} rows={4} value={draft[f.key]} placeholder={f.placeholder} onChange={e=>setDraft({...draft,[f.key]:e.target.value})}/></div>)}</div>
          <div className="direction-avoid"><label htmlFor="direction-avoid">暂不关注的内容 <span>可选</span></label><p>例如暂时不考虑的主题。命中这些内容的文章会单独列出。</p><textarea id="direction-avoid" name="avoid" maxLength={2000} rows={2} value={draft.avoid} placeholder="例如：篮球、创业" onChange={e=>setDraft({...draft,avoid:e.target.value})}/></div>
          <details className="profile-optional"><summary>评分与个人条件（可选）</summary><DirectionPreferenceFields value={draft.evaluation??defaultEvaluation()} onChange={evaluation=>setDraft({...draft,evaluation})}/></details>
          <div className="direction-form-actions"><button className="button button-primary" type="submit">{busy?'正在处理…':'保存方向，更新匹配'}</button><span>修改后保存，已有文章也会重新对照。</span></div>
        </fieldset>
      </form>
      {loading&&<p role="status">正在读取你的方向…</p>}
      {message&&<p className="direction-notice" role="status">{message}</p>}{saveError&&<p role="alert" className="direction-notice">{saveError}</p>}
    </section><aside className="direction-aside"><span className="eyebrow">YOUR COMPASS</span><h2>方向可以慢慢清晰</h2><p>你已记录 <strong>{filled}</strong> 个方面。保存后返回首页查看推荐。</p><div className="direction-aside-rule"/><h3>保存之后会怎样？</h3><p>后台每 5 秒检查已保存的文章。新采集到文章或正文更新后，会自动与你的方向比较。</p><p>{session.mode==='accounts'?'关掉网页也会继续；后台服务需要保持运行。':'关掉网页也会继续；电脑、采集程序和本机 API 需要保持运行。'}</p><h3>你的信息放在哪里？</h3><p>{session.mode==='accounts'?'保存在你的账号下，与其他账号分开。只有明确勾选同意并保存后，后台评价才会将个人方向、可选参考资料与公开公告发送给 DeepSeek API。':'保存在本机后端。只有明确勾选同意并保存后，后台评价才会将个人方向、可选参考资料与公开公告发送给 DeepSeek API；同一台机器的使用者共用这份方向。'}</p><h3>为什么有些文章没匹配上？</h3><p>先按具体词语和常见别名查找相关候选，再由后台结合原文做六维评价。资料或原文不足时保留未知，报名资格和升学政策仍需核对。</p>
      {snapshot?.profile&&<div className="direction-delete">{confirmDelete?<><p>确认删除全部个人信息和匹配结果？</p><button className="text-link" disabled={busy} type="button" onClick={()=>void remove()}>确认删除</button><button className="text-link" disabled={busy} type="button" onClick={()=>setConfirmDelete(false)}>取消</button></>:<button type="button" className="text-link" disabled={busy} onClick={()=>setConfirmDelete(true)}>删除个人信息与匹配</button>}</div>}
    </aside></div>
  </main>;
}
