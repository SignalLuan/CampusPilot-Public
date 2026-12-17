'use client';
import Link from 'next/link';
import {useEffect,useState,useRef,type FormEvent} from 'react';
import {useAuth} from './auth';
import {ConfirmDialog} from './confirm-dialog';
import {actionsRequest,parseDraft,parseDrafts,parseProject,parseProjects,finishDraft,planRecoveryHref,actionMessage,ActionRequestError,type ActionDraft,type ActionTask,type Project,type ProjectSummary,type ConditionResult} from '@/lib/actions-client';

export function ConditionResults({results}:{results:ConditionResult[]}){
  return <div className="action-condition-results">{results.map((r,index)=><details key={index}><summary>条件对照：{r.status==='pass'?'已知条件符合':r.status==='fail'?'存在明确不符':'信息不足，待核对'}</summary><p>{r.scope}</p>{r.warnings.map((w,i)=><p key={i} className="action-warning">{w}</p>)}{r.checks.map((c,i)=><div className="action-condition" key={i}><strong>{c.status==='pass'?'✓':c.status==='fail'?'!':'?'} {c.label}</strong><p>填写：{c.actual===null||c.actual===undefined?'未提供':String(c.actual)} · 要求：{c.expected===null||c.expected===undefined?'须人工核对':String(c.expected)}</p><blockquote>{c.evidence.excerpt}</blockquote><Link href={c.evidence.href}>查看依据</Link></div>)}</details>)}</div>;
}

export function ActionDraftControls({draft,busy,dirty,error,onConfirm,onCancel,onEdit,onReload}:{draft:ActionDraft;busy:boolean;dirty:boolean;error:string;onConfirm:()=>void;onCancel:()=>void;onEdit:()=>void;onReload?:()=>void}){
  return <div className="action-draft-footer">{draft.blocked_reason&&<p className="action-warning" role="status">{actionMessage(draft.blocked_reason)} 可以取消此草稿，或<a className="text-link" href={planRecoveryHref(draft)}>重新生成计划</a>。</p>}
    <div className="action-buttons"><button type="button" className="button button-primary action-confirm" disabled={busy||dirty||!!draft.blocked_reason} onClick={onConfirm}>{busy?'正在处理…':'确认并创建项目'}</button><button type="button" className="button button-secondary" disabled={busy||!!draft.blocked_reason} onClick={onEdit}>修改计划</button><button type="button" className="text-link" disabled={busy} onClick={onCancel}>取消</button></div>
    {error&&<p className="action-warning" role="alert">{error} {onReload&&<button type="button" className="text-link" disabled={busy} onClick={onReload}>重新读取</button>}</p>}
  </div>;
}

export function ActionDraftCard({draftId,onChanged,onCreated,onCancelled}:{draftId:string;onChanged?:()=>void;onCreated?:(project:Project)=>void;onCancelled?:()=>void}){
  const [draft,setDraft]=useState<ActionDraft|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [title,setTitle]=useState(''),[tasks,setTasks]=useState<ActionDraft['tasks']>([]);
  const [editing,setEditing]=useState(false);
  const feedback=useRef<HTMLDivElement>(null);const [notice,setNotice]=useState('');
  useEffect(()=>{if(error)feedback.current?.scrollIntoView({block:'nearest'});},[error]);
  function adopt(value:ActionDraft){setDraft(value);setTitle(value.title);setTasks(value.tasks);}
  async function reload(){try{adopt(parseDraft(await actionsRequest('drafts/'+draftId)));setError('');}catch(e){setError(e instanceof Error?e.message:'暂时无法读取草稿。');}}
  useEffect(()=>{let alive=true;void actionsRequest('drafts/'+draftId).then(value=>{if(alive)adopt(parseDraft(value));}).catch(e=>{if(alive)setError(e instanceof Error?e.message:'暂时无法读取草稿。');});return()=>{alive=false;};},[draftId]);
  async function save(){if(!draft)return;setBusy(true);setError('');try{adopt(parseDraft(await actionsRequest('drafts/'+draft.id,'PATCH',{revision:draft.revision,changes:{title,tasks:tasks.map(({title,notes,due_date})=>({title,notes,due_date}))}})));setEditing(false);onChanged?.();}catch(e){setError(e instanceof Error?e.message:'草稿未保存。');}finally{setBusy(false);}}
  async function finish(action:'confirm'|'cancel'){if(!draft)return;setBusy(true);setError('');try{const result=await finishDraft(draft,action);adopt(result.draft);setNotice(action==='confirm'?'项目已创建，任务已保存。':'计划已取消，没有创建项目。');if(result.project)onCreated?.(result.project);else onCancelled?.();onChanged?.();}catch(e){if(e instanceof ActionRequestError&&['draft_expired','draft_context_changed','draft_sources_changed','draft_conditions_changed','source_unavailable'].includes(e.code))setDraft(old=>old?{...old,blocked_reason:e.code}:old);setError(e instanceof Error?e.message:'操作结果暂时无法确认，请重新读取。');}finally{setBusy(false);}}
  const dirty=!!draft&&(title!==draft.title||JSON.stringify(tasks)!==JSON.stringify(draft.tasks));
  return <section className={'action-draft-card action-draft-readable'+(editing?' is-editing':'')} aria-label="待确认计划"><header><span className="eyebrow">{draft?.status==='confirmed'?'已创建项目':draft?.status==='cancelled'?'已取消':draft?.blocked_reason==='draft_expired'?'已过期':'待确认'}</span><h3>{draft?.title??'正在读取计划…'}</h3></header>
    {error&&!draft&&<p className="action-warning" role="alert">{error} <button type="button" className="text-link" onClick={()=>void reload()}>重新读取</button></p>}
    {draft&&<><p className="action-caption">{draft.status==='pending'?`${draft.tasks.length} 项任务 · 确认后加入你的项目`:draft.status==='confirmed'?'任务已保存在行动中心。':'此计划已取消，没有创建项目。'}</p>
      {!editing&&<ol className="action-draft-preview">{draft.tasks.map((task,index)=><li key={index}><span className="action-step-number" aria-hidden="true">{String(index+1).padStart(2,'0')}</span><div><h4>{task.title}</h4>{task.notes&&(task.notes.length>100?<details className="action-task-note"><summary>补充说明</summary><p>{task.notes}</p></details>:<p>{task.notes}</p>)}{task.due_date&&<small>安排：{task.due_date}</small>}</div></li>)}</ol>}
      {!!draft.sources.length&&<details className="action-draft-evidence"><summary>查看来源与条件</summary><div className="action-source-links">{draft.sources.map(s=><Link key={s.key} href={s.href}>{s.title} ↗</Link>)}</div><ConditionResults results={draft.checks}/></details>}
      {draft.status==='pending'?<>{editing&&<><label className="action-field">计划名称<input aria-label="计划名称" maxLength={200} value={title} disabled={busy} onChange={e=>setTitle(e.target.value)}/></label>
        <div className="action-task-drafts">{tasks.map((t,index)=><div className="action-task-draft" key={index}><label>任务 {index+1}<input aria-label={'草稿任务 '+(index+1)} value={t.title} maxLength={200} disabled={busy} onChange={e=>setTasks(old=>old.map((x,i)=>i===index?{...x,title:e.target.value}:x))}/></label><label>准备说明<textarea aria-label={'任务说明 '+(index+1)} maxLength={2000} value={t.notes} disabled={busy} onChange={e=>setTasks(old=>old.map((x,i)=>i===index?{...x,notes:e.target.value}:x))}/></label><label>本人安排日期（可不填）<input aria-label={'安排日期 '+(index+1)} type="date" value={t.due_date??''} disabled={busy} onChange={e=>setTasks(old=>old.map((x,i)=>i===index?{...x,due_date:e.target.value||null,due_kind:e.target.value?'personal':'unset'}:x))}/></label><button type="button" className="text-link" disabled={busy||tasks.length<=1} onClick={()=>setTasks(old=>old.filter((_,i)=>i!==index))}>移除任务</button></div>)}</div>
        <div className="action-buttons"><button type="button" className="button button-secondary" disabled={busy||tasks.length>=20} onClick={()=>setTasks(old=>[...old,{title:'',notes:'',due_date:null,due_kind:'unset'}])}>添加任务</button><button type="button" className="button button-primary" disabled={busy||!dirty||!title.trim()||tasks.some(t=>!t.title.trim())} onClick={()=>void save()}>保存修改</button><button type="button" className="text-link" disabled={busy} onClick={()=>{adopt(draft);setEditing(false);}}>放弃修改</button></div></>}
        <div ref={feedback}>{!editing?<ActionDraftControls draft={draft} busy={busy} dirty={dirty} error={error} onConfirm={()=>void finish('confirm')} onCancel={()=>void finish('cancel')} onEdit={()=>setEditing(true)} onReload={()=>void reload()}/>:error&&<p className="action-warning" role="alert">{error}</p>}</div>
      </>:<div ref={feedback}>{notice&&<p role="status">{notice}</p>}{draft.project_id?<Link className="button button-primary" href={'/actions?project='+draft.project_id}>前往行动中心</Link>:<p>此草稿已取消，没有创建正式任务。</p>}</div>}</>}
  </section>;
}

function TaskEditor({task,onSave,disabled}:{task:ActionTask;onSave:(task:ActionTask,changes:Record<string,unknown>)=>Promise<void>;disabled:boolean}){
  const [title,setTitle]=useState(task.title),[notes,setNotes]=useState(task.notes),[due,setDue]=useState(task.due_date??'');
  useEffect(()=>{setTitle(task.title);setNotes(task.notes);setDue(task.due_date??'');},[task.id,task.revision,task.title,task.notes,task.due_date]);
  function submit(e:FormEvent){e.preventDefault();void onSave(task,{title,notes,due_date:due||null});}
  return <article className={'action-saved-task'+(task.done?' is-done':'')}><label className="action-task-completion"><input type="checkbox" checked={task.done} disabled={disabled} onChange={e=>void onSave(task,{done:e.target.checked})}/><strong>{task.title}</strong></label><p className="action-caption">{task.due_date?'本人安排：'+task.due_date:'未设置安排日期'}</p><details><summary>编辑任务</summary><form onSubmit={submit}><label>名称<input maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/></label><label>说明<textarea maxLength={2000} value={notes} onChange={e=>setNotes(e.target.value)}/></label><label>本人安排日期<input type="date" value={due} onChange={e=>setDue(e.target.value)}/></label><button className="button button-secondary" type="submit" disabled={disabled||!title.trim()}>保存任务</button></form></details></article>;
}

function OwnedActions({initialProject}:{initialProject?:string}){
  const [projects,setProjects]=useState<ProjectSummary[]>([]),[drafts,setDrafts]=useState<ActionDraft[]>([]),[project,setProject]=useState<Project|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [tab,setTab]=useState<'projects'|'drafts'>('projects'),[selectedDraft,setSelectedDraft]=useState<string|null>(null),[loaded,setLoaded]=useState(false),[feedback,setFeedback]=useState('');
  async function reload(){const ticket=++reloadVersion.current;const [p,d]=await Promise.all([actionsRequest('projects'),actionsRequest('drafts')]);if(!mounted.current||ticket!==reloadVersion.current)return;setProjects(parseProjects(p).items);setDrafts(parseDrafts(d).items);setLoaded(true);setError('');}
  useEffect(()=>{let alive=true;if(initialProject){setTab('projects');setSelectedDraft(null);}void Promise.all([actionsRequest('projects'),actionsRequest('drafts'),initialProject?actionsRequest('projects/'+initialProject):Promise.resolve(null)]).then(([p,d,item])=>{if(alive){setProjects(parseProjects(p).items);setDrafts(parseDrafts(d).items);if(item)setProject(parseProject(item));setLoaded(true);}}).catch(e=>{if(alive){setError(e instanceof Error?e.message:'读取失败');setLoaded(true);}});return()=>{alive=false;};},[initialProject]);
  async function open(id:string){setBusy(true);setError('');try{setProject(parseProject(await actionsRequest('projects/'+id)));window.history.replaceState(null,'','/actions?project='+id);}catch(e){setError(e instanceof Error?e.message:'读取失败');}finally{setBusy(false);}}
  async function save(task:ActionTask,changes:Record<string,unknown>){if(!project)return;setBusy(true);setError('');try{await actionsRequest('tasks/'+task.id,'PATCH',{revision:task.revision,changes});setProject(parseProject(await actionsRequest('projects/'+project.id)));await reload();}catch(e){setError(e instanceof Error?e.message:'保存失败');}finally{setBusy(false);}}
  const [deleteTarget,setDeleteTarget]=useState<Project|null>(null);
  const mounted=useRef(true),reloadVersion=useRef(0);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  async function remove(target:Project){
    reloadVersion.current++;setBusy(true);setError('');
    try{await actionsRequest('projects/'+target.id,'DELETE');if(!mounted.current)return;
      setProject(null);setProjects(previous=>previous.filter(item=>item.id!==target.id));setFeedback('项目及站内任务已删除。');window.history.replaceState(null,'','/actions');
      void reload().catch(()=>{if(mounted.current)setError('项目已删除，列表暂未刷新，请重新读取。');});
    }finally{if(mounted.current)setBusy(false);}
  }
  const pendingDrafts=drafts.filter(d=>d.status==='pending');
  function created(value:Project){setProject(value);setTab('projects');setSelectedDraft(null);setFeedback('项目已创建，任务已保存。');window.history.replaceState(null,'','/actions?project='+value.id);}
  function cancelled(){setSelectedDraft(null);setFeedback('计划已取消，没有创建项目。');}
  function back(){setProject(null);window.history.replaceState(null,'','/actions');}
  function changeTab(next:'projects'|'drafts'){setTab(next);setSelectedDraft(null);back();}
  return <>
    {deleteTarget&&<ConfirmDialog key={deleteTarget.id} title="删除这个项目？" itemName={deleteTarget.title} description="该项目及其中的站内任务将被删除，删除后无法恢复。来源通知不会被删除。" confirmLabel="删除项目" onConfirm={()=>remove(deleteTarget)} onClose={()=>setDeleteTarget(null)}/>}
    <div className="action-tabs" role="tablist" aria-label="行动分类"><button type="button" role="tab" id="projects-tab" aria-controls="action-project-panel" aria-selected={tab==='projects'} onClick={()=>changeTab('projects')}>我的项目 <span>{projects.length}</span></button><button type="button" role="tab" id="drafts-tab" aria-controls="action-draft-panel" aria-selected={tab==='drafts'} onClick={()=>changeTab('drafts')}>待确认 <span>{pendingDrafts.length}</span></button></div>
    {error&&<p className="action-warning" role="alert">{error} <button className="text-link" onClick={()=>void reload().catch(()=>setError('暂时无法重新读取。'))}>重新读取</button></p>}
    {feedback&&<p className="direction-notice" role="status">{feedback}</p>}
    {!loaded?<p className="actions-loading" role="status">正在读取你的项目…</p>:tab==='projects'?<section role="tabpanel" aria-labelledby="projects-tab" id="action-project-panel">
      {project?<div className="action-project-open"><button type="button" className="action-back" onClick={back}>← 所有项目</button><section className="actions-project-detail"><header><div><h2>{project.title}</h2><p className="action-caption">{project.tasks.filter(t=>t.done).length} / {project.tasks.length} 项已完成</p></div><button className="text-link" disabled={busy} onClick={()=>setDeleteTarget(project)}>删除项目</button></header><progress aria-label="项目完成进度" max={project.tasks.length||1} value={project.tasks.filter(t=>t.done).length}/>{!!project.sources.length&&<details className="action-project-sources"><summary>查看来源通知</summary><div className="action-source-links">{project.sources.map(s=><Link key={s.key} href={s.href}>{s.title} ↗</Link>)}</div></details>}<div className="action-task-list">{project.tasks.map(t=><TaskEditor key={t.id} task={t} onSave={save} disabled={busy}/>)}</div></section></div>:
      projects.length?<div className="action-project-grid">{projects.map(p=><button className="action-project-tile" disabled={busy} type="button" key={p.id} onClick={()=>void open(p.id)}><span className="action-tile-symbol" aria-hidden="true">{p.task_count>0&&p.done_count===p.task_count?'✓':'↗'}</span><h2>{p.title}</h2><div><small>{p.done_count} / {p.task_count} 项已完成</small><span aria-hidden="true">→</span></div><progress aria-label={p.title+'完成进度'} max={p.task_count||1} value={p.done_count}/></button>)}</div>:
      <div className="actions-empty"><span className="actions-empty-icon" aria-hidden="true">✓</span><h2>从一个小计划开始</h2><p>和助理聊聊，把想做的事变成一步步的行动。</p>{pendingDrafts.length?<button type="button" className="button button-primary" onClick={()=>changeTab('drafts')}>查看待确认计划</button>:<Link className="button button-primary" href="/assistant?plan=1">去聊聊 <span aria-hidden="true">↗</span></Link>}</div>}
    </section>:<section role="tabpanel" aria-labelledby="drafts-tab" id="action-draft-panel">{selectedDraft?<><button type="button" className="action-back" onClick={()=>setSelectedDraft(null)}>← 所有待确认计划</button><ActionDraftCard key={selectedDraft} draftId={selectedDraft} onCreated={created} onCancelled={cancelled} onChanged={()=>void reload().catch(()=>setError('列表暂未刷新，请重新读取。'))}/></>:pendingDrafts.length?<><p className="action-list-caption">确认后，计划才会加入你的项目。</p><div className="action-draft-list">{pendingDrafts.map(d=><button type="button" className="action-draft-row" key={d.id} onClick={()=>setSelectedDraft(d.id)}><div><h2>{d.title}</h2><p>{d.tasks.length} 项准备事项</p></div><span>查看并确认 →</span></button>)}</div></>:<div className="actions-empty"><span className="actions-empty-icon" aria-hidden="true">✧</span><h2>没有待确认的计划</h2><p>助理生成的计划会先放在这里，由你决定是否创建。</p><Link className="button button-primary" href="/assistant?plan=1">打开智能助理 <span aria-hidden="true">↗</span></Link></div>}</section>}
  </>;
}

export function ActionsPage({initialProject}:{initialProject?:string}){const {session,loading}=useAuth();return <main id="main" className="page-shell actions-page actions-simple"><header className="actions-heading"><div><h1>行动中心</h1></div>{session?.user&&<Link className="action-create-link" href="/assistant?plan=1">＋ 和助理制定计划</Link>}</header>{loading?<p role="status">正在读取账号…</p>:!session?.user?<p>请先<Link className="text-link" href="/account">登录</Link>，查看本人项目与任务。</p>:<OwnedActions key={session.user.id} initialProject={initialProject}/>}</main>;}
