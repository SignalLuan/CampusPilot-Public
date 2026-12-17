'use client';
import Link from 'next/link';
import {useCallback,useEffect,useMemo,useRef,useState,type FormEvent} from 'react';
import {useAuth} from './auth';
import {assistantMessage,assistantRequest,assistantStream,parseConversation,parseConversations,parseNotices,parseSourceStatuses,type SourceStatus,type Conversation,type NoticeMeta,type Turn} from '@/lib/assistant-client';
import {toggleNotice,validNoticeKey} from '@/lib/assistant-selection';
import {ActionDraftCard} from './actions';
import {AssistantConditions} from './assistant-conditions';
import type {Facts} from '@/lib/assistant-client';
import {ChatText} from './chat-text';
import {AssistantPictures} from './assistant-pictures';
import {readImageFiles,pictureMessage,messageIdentity,type ImageInput} from '@/lib/assistant-images';
import './assistant-images.css';
import {ConfirmDialog} from './confirm-dialog';
import {AssistantPanel} from './assistant-panel';
import {groupConversationHistory} from '@/lib/conversation-history';

function pending(chat:Conversation|null){return chat?.turns?.some(t=>t.status==='queued'||t.status==='running')??false;}
function fallback(key:string):NoticeMeta{return {key,title:'所选通知',href:(key.startsWith('reference:')?'/opportunities/':'/updates/')+key.split(':')[1]};}
function locateHistoryMenu(menu:HTMLDetailsElement){
  if(!menu.open)return;
  document.querySelectorAll<HTMLDetailsElement>('.assistant-history-menu[open]').forEach(other=>{if(other!==menu)other.open=false;});
  const rect=menu.querySelector('summary')!.getBoundingClientRect();
  menu.style.setProperty('--menu-top',Math.min(rect.bottom+6,window.innerHeight-110)+'px');
  menu.style.setProperty('--menu-left',Math.max(10,Math.min(rect.right-150,window.innerWidth-160))+'px');
}

export function AssistantPage({initialIds=[],initialConversation,initialIntent='chat'}:{initialIds?:string[];initialConversation?:string;initialIntent?:'chat'|'plan'}){
  const {session,loading}=useAuth();const owner=session?.user?.id;
  const [chats,setChats]=useState<Conversation[]>([]),[active,setActive]=useState<Conversation|null>(null);
  const [selected,setSelected]=useState<NoticeMeta[]>([]),[catalog,setCatalog]=useState<NoticeMeta[]>([]),[total,setTotal]=useState(0);
  const [picker,setPicker]=useState(false),[search,setSearch]=useState(''),[question,setQuestion]=useState(''),[useProfile,setUseProfile]=useState(false);
  const [error,setError]=useState(''),[busy,setBusy]=useState(false),[renaming,setRenaming]=useState(false),[title,setTitle]=useState('');
  const [deleteTarget,setDeleteTarget]=useState<Conversation|null>(null),[feedback,setFeedback]=useState('');
  const [historyOpen,setHistoryOpen]=useState(false),[settingsOpen,setSettingsOpen]=useState(false);
  const historyGroups=useMemo(()=>groupConversationHistory(chats),[chats,historyOpen]);
  const [sourceStates,setSourceStates]=useState<Record<string,SourceStatus>>({});
  const [images,setImages]=useState<ImageInput[]>([]),[thinking,setThinking]=useState(false),[readingImages,setReadingImages]=useState(false);
  const [viewOwner,setViewOwner]=useState(owner);const ownerRef=useRef(owner);ownerRef.current=owner;
  const imageRead=useRef(0),fileInput=useRef<HTMLInputElement>(null);
  const [intent,setIntent]=useState<'chat'|'plan'>('chat');
  const [liveTurn,setLiveTurn]=useState<string|null>(null),[liveText,setLiveText]=useState('');
  const streamController=useRef<AbortController|null>(null),stopped=useRef(false);
  const streamBuffer=useRef('');
  const current=useRef<string|null>(null),alive=useRef(true),entry=useRef(''),attempt=useRef<{chat:string;identity:string;id:string}|null>(null);
  const generation=useRef(0);
  const listRequest=useRef(0);
  const seenRevision=useRef(0);
  const tail=useRef<HTMLDivElement>(null);
  const pickerDialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{if(picker&&!pickerDialog.current?.open)pickerDialog.current?.showModal();},[picker]);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;};},[]);
  useEffect(()=>{
    generation.current++;imageRead.current++;seenRevision.current=0;current.current=null;attempt.current=null;entry.current='';
    setViewOwner(owner);setHistoryOpen(false);setSettingsOpen(false);setDeleteTarget(null);setFeedback('');setChats([]);setActive(null);setSelected([]);setSourceStates({});setQuestion('');setImages([]);setThinking(false);setReadingImages(false);setUseProfile(false);setError('');setBusy(false);setLiveTurn(null);setLiveText('');setIntent('chat');
    return()=>{streamController.current?.abort();};
  },[owner]);
  useEffect(()=>{const close=(event:Event)=>{if(event.type==='pointerdown'&&(event.target as Element)?.closest?.('.assistant-history-menu'))return;if(event.type==='keydown'&&(event as KeyboardEvent).key!=='Escape')return;document.querySelectorAll<HTMLDetailsElement>('.assistant-history-menu[open]').forEach(menu=>{menu.open=false;});};document.addEventListener('pointerdown',close);document.addEventListener('keydown',close);return()=>{document.removeEventListener('pointerdown',close);document.removeEventListener('keydown',close);};},[]);
  useEffect(()=>{
    const update=()=>{
      if(window.matchMedia('(max-width: 800px)').matches)document.documentElement.style.setProperty('--assistant-mobile-height',(window.visualViewport?.height??window.innerHeight)+'px');
      else{document.documentElement.style.removeProperty('--assistant-mobile-height');setHistoryOpen(false);}
    };
    update();window.addEventListener('resize',update);window.visualViewport?.addEventListener('resize',update);
    return()=>{window.removeEventListener('resize',update);window.visualViewport?.removeEventListener('resize',update);document.documentElement.style.removeProperty('--assistant-mobile-height');};
  },[]);
  function focusComposer(){requestAnimationFrame(()=>{if(alive.current)document.getElementById('assistant-question')?.focus();});}
  function closeHistory(){setHistoryOpen(false);focusComposer();}
  function closeSettings(){setSettingsOpen(false);focusComposer();}
  function closePicker(){setPicker(false);focusComposer();}
  const refreshList=useCallback(async()=>{const account=ownerRef.current,ticket=++listRequest.current;const value=parseConversations(await assistantRequest('conversations'));if(alive.current&&ownerRef.current===account&&ticket===listRequest.current)setChats(value.items);},[]);
  function adopt(chat:Conversation){if(ownerRef.current!==owner)return;if(chat.revision<seenRevision.current)return;seenRevision.current=chat.revision;setActive(previous=>{
    if(previous?.id!==chat.id)return chat;
    const turns=[...new Map([...(previous.turns??[]),...(chat.turns??[])].map(turn=>[turn.id,turn])).values()].sort((a,b)=>(a.seq??0)-(b.seq??0));
    const older=(previous.turns??[]).some(t=>(t.seq??0)<(chat.turns?.[0]?.seq??0));
    return {...chat,turns,...(older?{has_more:previous.has_more,next_before:previous.next_before}:{})};
  });setUseProfile(chat.use_profile);setTitle(chat.title);}
  async function materials(keys:string[],ticket=generation.current){
    if(!keys.length){if(ticket===generation.current)setSelected([]);return;}
    const query=new URLSearchParams();for(const key of keys)query.append('notice',key);
    try{const result=parseNotices(await assistantRequest('notices?'+query));if(alive.current&&ticket===generation.current)setSelected(result.items);}
    catch{if(alive.current&&ticket===generation.current)setSelected(keys.map(fallback));}
  }
  async function openChat(id:string){
    setIntent("chat");imageRead.current++;setImages([]);setThinking(false);setReadingImages(false);
    const ticket=++generation.current;seenRevision.current=0;current.current=id;setActive(null);setSelected([]);setSourceStates({});setQuestion('');setError('');setRenaming(false);attempt.current=null;
    try{const chat=parseConversation(await assistantRequest('conversations/'+id));if(!alive.current||current.current!==id||ticket!==generation.current)return;adopt(chat);window.history.replaceState(null,'','/assistant?conversation='+id);await materials(chat.notice_ids,ticket);}
    catch(error){if(current.current===id)setError(error instanceof Error?error.message:'暂时无法打开会话。');}
  }
  const entryKey=JSON.stringify([initialIds,initialConversation,initialIntent]);
  useEffect(()=>{
    if(!owner||entry.current===owner+entryKey)return;entry.current=owner+entryKey;
    void refreshList().catch(()=>setError('暂时无法读取历史对话。'));
    if(initialConversation){void openChat(initialConversation).then(()=>setIntent(initialIntent));return;}
    // A source/plan entry starts a new scope; never reuse another conversation's materials or consent.
    streamController.current?.abort();streamController.current=null;generation.current++;imageRead.current++;
    seenRevision.current=0;current.current=null;attempt.current=null;
    setActive(null);setSelected([]);setSourceStates({});setQuestion('');setUseProfile(false);setImages([]);
    setThinking(false);setReadingImages(false);setBusy(false);setError('');setRenaming(false);setLiveTurn(null);setLiveText('');
    setIntent(initialIntent);
    const keys=[...new Set(initialIds.filter(validNoticeKey))].slice(0,5);void materials(keys);setPicker(false);
    // Initial navigation is applied once per account. Replies do not reset selection.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[owner,entryKey,refreshList]);
  useEffect(()=>{
    if(!owner||!picker)return;let valid=true;
    const timer=setTimeout(()=>{void assistantRequest('notices?q='+encodeURIComponent(search)).then(value=>{const result=parseNotices(value);if(valid){setCatalog(result.items);setTotal(result.total);}}).catch(()=>{if(valid)setError('通知列表暂不可用，请稍后重试。');});},250);
    return()=>{valid=false;clearTimeout(timer);};
  },[owner,picker,search]);
  const waiting=pending(active),activeId=active?.id;
  const sourceKeys=JSON.stringify([...new Set([...selected.map(n=>n.key),...(active?.turns??[]).flatMap(t=>t.sources.map(n=>n.key))])].sort());
  useEffect(()=>{
    if(!owner)return;let valid=true;const ticket=generation.current,keys=JSON.parse(sourceKeys) as string[];
    for(let start=0;start<keys.length;start+=5){const batch=keys.slice(start,start+5),query=new URLSearchParams();for(const key of batch)query.append('notice',key);
      void assistantRequest('notice-status?'+query).then(value=>{
        const statuses=parseSourceStatuses(value);if(valid&&ticket===generation.current)setSourceStates(previous=>({...previous,...Object.fromEntries(statuses.items.map(s=>[s.key,s]))}));
      }).catch(()=>{if(valid&&ticket===generation.current)setSourceStates(previous=>({...previous,...Object.fromEntries(batch.map(key=>[key,{key,state:'temporary' as const,fingerprint:null}]))}));});
    }
    return()=>{valid=false;};
  },[owner,sourceKeys,activeId]);
  useEffect(()=>{
    if(!owner||!activeId||!waiting||liveTurn)return;let valid=true;
    const timer=setInterval(()=>{void assistantRequest('conversations/'+activeId).then(value=>{const chat=parseConversation(value);if(valid&&current.current===activeId)adopt(chat);}).catch(()=>{if(valid)setError('状态暂时无法读取；未重新发送问题，可稍后重新打开会话。');});},1800);
    return()=>{valid=false;clearInterval(timer);};
  },[owner,activeId,waiting,liveTurn]);
  useEffect(()=>{tail.current?.scrollIntoView({block:'nearest',behavior:'smooth'});},[active?.turns?.length,active?.turns?.map(t=>t.status).join(',')]);
  useEffect(()=>{if(liveText)tail.current?.scrollIntoView({block:'nearest'});},[liveText]);
  function reset(){imageRead.current++;setImages([]);setThinking(false);setReadingImages(false);setIntent("chat");generation.current++;seenRevision.current=0;current.current=null;setActive(null);setSelected([]);setSourceStates({});setQuestion('');setUseProfile(false);setError('');setPicker(false);setRenaming(false);attempt.current=null;window.history.replaceState(null,'','/assistant');}
  async function choose(item:NoticeMeta){
    if(busy||waiting)return;setError('');
    try{const next=toggleNotice(selected,item);generation.current++;if(active){setBusy(true);const chat=parseConversation(await assistantRequest('conversations/'+active.id,'PATCH',{notice_ids:next.map(n=>n.key)}));adopt(chat);setSelected(next.filter(n=>chat.notice_ids.includes(n.key)));}else setSelected(next);}
    catch(error){setError(error instanceof Error?error.message:'通知选择未保存。');}finally{setBusy(false);}
  }
  async function profileChoice(enabled:boolean){
    setError('');if(!active){setUseProfile(enabled);return;}
    setBusy(true);try{adopt(parseConversation(await assistantRequest('conversations/'+active.id,'PATCH',{use_profile:enabled})));}
    catch(error){setError(error instanceof Error?error.message:'设置未保存。');}finally{setBusy(false);}
  }
  async function saveFacts(facts:Facts){
    setBusy(true);setError('');
    try{
      let chat=active;
      if(!chat){chat=parseConversation(await assistantRequest('conversations','POST',{notice_ids:selected.map(n=>n.key)}));seenRevision.current=0;current.current=chat.id;window.history.replaceState(null,'','/assistant?conversation='+chat.id);
        if(useProfile)chat=parseConversation(await assistantRequest('conversations/'+chat.id,'PATCH',{use_profile:true}));}
      adopt(parseConversation(await assistantRequest('conversations/'+chat.id,'PATCH',{facts})));attempt.current=null;await refreshList();
    }catch(e){setError(e instanceof Error?e.message:'条件未保存。');throw e;}finally{setBusy(false);}
  }
  async function addImages(files:File[]){
    if(busy||waiting||readingImages||!files.length)return;
    const ticket=++imageRead.current,scope=current.current,account=ownerRef.current;
    const valid=()=>alive.current&&ticket===imageRead.current&&scope===current.current&&account===ownerRef.current;
    setReadingImages(true);setError('');
    try{const next=await readImageFiles(files,images,valid);if(next&&valid())setImages(next);}
    catch(e){if(valid())setError(e instanceof Error?e.message:'图片读取失败。');}
    finally{if(valid())setReadingImages(false);}
  }
  async function retry(turn:Turn){
    if(busy||waiting||readingImages)return;
    const ticket=++imageRead.current,scope=current.current,account=ownerRef.current;
    const valid=()=>alive.current&&ticket===imageRead.current&&scope===current.current&&account===ownerRef.current;
    setReadingImages(true);setError('');
    try{
      const files=await Promise.all(turn.images.map(async image=>{
        const response=await fetch(image.href,{credentials:'same-origin',cache:'no-store',signal:AbortSignal.timeout(15000)});
        if(!response.ok)throw new Error('原图片暂时无法读取，请重新添加后发送。');
        return new File([await response.blob()],image.name,{type:image.content_type});
      }));
      const restored=await readImageFiles(files,[],valid);if(!valid()||!restored)return;
      setQuestion(turn.text);setImages(restored);setThinking(turn.thinking);setIntent('chat');attempt.current=null;
      document.getElementById('assistant-question')?.focus();
    }catch(e){if(valid())setError(e instanceof Error?e.message:'原图片暂时无法读取，请重新添加后发送。');}
    finally{if(valid())setReadingImages(false);}
  }
  async function submit(event:FormEvent){
    event.preventDefault();if(busy||waiting||readingImages||!question.trim()&&!images.length)return;
    let message;try{message=pictureMessage({text:question,images,thinking,intent});}catch(e){setError(e instanceof Error?e.message:'图片无法发送。');return;}
    const ticket=generation.current,account=ownerRef.current,valid=()=>alive.current&&ticket===generation.current&&account===ownerRef.current;
    setBusy(true);setError('');stopped.current=false;streamBuffer.current='';setLiveText('');let started=false,acknowledgedTurn:string|undefined;
    try{
      let chat=active;
      if(!chat){chat=parseConversation(await assistantRequest('conversations','POST',{notice_ids:selected.map(n=>n.key)}));if(!valid())return;seenRevision.current=0;current.current=chat.id;adopt(chat);setSelected(previous=>previous.filter(n=>chat!.notice_ids.includes(n.key)));window.history.replaceState(null,'','/assistant?conversation='+chat.id);
        if(useProfile){chat=parseConversation(await assistantRequest('conversations/'+chat.id,'PATCH',{use_profile:true}));if(!valid())return;adopt(chat);}}
      const identity=messageIdentity(message);
      if(!attempt.current||attempt.current.chat!==chat.id||attempt.current.identity!==identity)attempt.current={chat:chat.id,identity,id:crypto.randomUUID().replaceAll('-','')};
      const controller=new AbortController();streamController.current=controller;
      await assistantStream('conversations/'+chat.id+'/stream',{request_id:attempt.current.id,...message,expected_revision:chat.revision},event=>{
        if(!valid()||current.current!==chat!.id)return;
        if(event.type==='delta'){streamBuffer.current+=event.text;setLiveText(streamBuffer.current);return;}
        if(event.type==='error'){setError(assistantMessage(event.code));return;}
        if(event.type==='turn'){started=true;acknowledgedTurn=event.turn.id;setLiveTurn(event.turn.id);}
        setActive(previous=>previous?.id===chat!.id?{...previous,turns:[...new Map([...(previous.turns??[]),event.turn].map(turn=>[turn.id,turn])).values()].sort((a,b)=>(a.seq??0)-(b.seq??0))}:previous);
      },controller.signal);
      if(!valid())return;
      const fresh=parseConversation(await assistantRequest('conversations/'+chat.id));if(valid()&&current.current===chat.id){adopt(fresh);const sent=fresh.turns?.find(turn=>turn.id===acknowledgedTurn);if(sent?.status==='finished'){setQuestion('');setImages([]);imageRead.current++;}attempt.current=null;setPicker(false);}if(valid())await refreshList();
    }catch(error){if(!valid())return;if(!stopped.current)setError(error instanceof Error?error.message:'回复连接中断，请重新打开对话查看。');if(started&&current.current){try{const fresh=parseConversation(await assistantRequest('conversations/'+current.current));if(!valid())return;if(stopped.current&&streamBuffer.current)fresh.turns=fresh.turns?.map(turn=>turn.id===acknowledgedTurn&&turn.status==='interrupted'&&turn.reason==='cancelled_may_have_been_sent'&&!turn.answer?{...turn,answer:{paragraphs:[{kind:'message',text:streamBuffer.current,citations:[]}]}}:turn);adopt(fresh);}catch{/* Keep drafts when reload fails. */}}}
    finally{if(valid()){if(started)attempt.current=null;streamController.current=null;setLiveTurn(null);setLiveText('');setBusy(false);}}
  }
  async function cancel(){if(!active)return;stopped.current=true;try{adopt(parseConversation(await assistantRequest('conversations/'+active.id+'/cancel','POST',{})));streamController.current?.abort();}catch{setError('停止结果未确认，请重新读取会话。');}}
  async function remove(id:string){
    const account=ownerRef.current;listRequest.current++;setBusy(true);setError('');
    try{await assistantRequest('conversations/'+id,'DELETE');
      if(!alive.current||ownerRef.current!==account)return;
      if(current.current===id)reset();setChats(previous=>previous.filter(chat=>chat.id!==id));setFeedback('对话已删除。');
      void refreshList().catch(()=>{if(alive.current&&ownerRef.current===account)setError('对话已删除，历史列表暂未刷新，请稍后重新读取。');});
    }catch(e){throw new Error(e instanceof Error?e.message:'删除未完成，请稍后重试。');}
    finally{if(alive.current&&ownerRef.current===account)setBusy(false);}
  }
  async function pin(chat:Conversation){setBusy(true);setError('');try{const updated=parseConversation(await assistantRequest('conversations/'+chat.id,'PATCH',{pinned:!chat.pinned}));if(active?.id===chat.id)adopt(updated);await refreshList();}catch(e){setError(e instanceof Error?e.message:'置顶设置未保存。');}finally{setBusy(false);}}
  async function rename(){if(!active||!title.trim())return;setBusy(true);try{adopt(parseConversation(await assistantRequest('conversations/'+active.id,'PATCH',{title:title.trim()})));setRenaming(false);await refreshList();}catch{setError('名称未保存。');}finally{setBusy(false);}}
  async function older(){if(!active?.next_before)return;const id=active.id,ticket=generation.current;setBusy(true);try{
    const page=parseConversation(await assistantRequest(`conversations/${id}?before=${active.next_before}`));
    if(ticket===generation.current)setActive(previous=>previous?.id===id?{...previous,turns:[...new Map([...(page.turns??[]),...(previous.turns??[])].map(t=>[t.id,t])).values()].sort((a,b)=>(a.seq??0)-(b.seq??0)),has_more:page.has_more,next_before:page.next_before}:previous);
  }catch{setError('较早记录暂时无法读取，当前对话仍保留。');}finally{setBusy(false);}}
  if(loading||viewOwner!==owner)return <main id="main" className="page-shell"><p role="status">正在读取登录状态…</p></main>;
  if(!owner)return <main id="main" className="page-shell assistant-login"><h1>你好，想聊点什么？</h1><p>登录后开始聊天，对话会保存在你的账号下。</p><Link href="/account" className="button button-primary">登录 / 注册</Link></main>;
  const hasMessages=!!active?.turns?.length;
  const historyContent=<>
      <button type="button" className="assistant-new-chat" disabled={busy} onClick={()=>{setHistoryOpen(false);reset();}}><span aria-hidden="true">＋</span> 开启新对话</button>
      {!chats.length&&<p className="assistant-history-empty">聊过的内容会留在这里</p>}
      <nav>{historyGroups.map(group=><section className="assistant-history-group" key={group.label} aria-label={group.label}><h2>{group.label}</h2>{group.items.map(chat=><div key={chat.id} className={'assistant-history-row'+(activeId===chat.id?' is-active':'')}><button type="button" className="assistant-history-open" title={chat.title} aria-current={activeId===chat.id?'page':undefined} disabled={busy} onClick={()=>{setHistoryOpen(false);void openChat(chat.id);}}>{chat.title}</button><details className="assistant-history-menu" onToggle={e=>locateHistoryMenu(e.currentTarget)}><summary aria-label={'管理对话：'+chat.title}>•••</summary><div role="menu"><button type="button" role="menuitem" disabled={busy} onClick={e=>{e.currentTarget.closest('details')?.removeAttribute('open');void pin(chat);}}>{chat.pinned?'取消置顶':'置顶对话'}</button><button type="button" role="menuitem" disabled={busy} onClick={e=>{e.currentTarget.closest('details')?.removeAttribute('open');setHistoryOpen(false);setDeleteTarget(chat);}}>删除对话</button></div></details></div>)}</section>)}</nav>
      <Link className="assistant-history-actions" href="/actions">我的项目与任务 <span aria-hidden="true">↗</span></Link>
  </>;
  return <main id="main" className="page-shell assistant-page">
    {deleteTarget&&<ConfirmDialog key={deleteTarget.id} title="删除这段对话？" itemName={deleteTarget.title} description="此对话及其中的聊天记录、图片将被删除，删除后无法恢复。" confirmLabel="删除对话" onConfirm={()=>remove(deleteTarget.id)} onClose={()=>{setDeleteTarget(null);focusComposer();}}/>}
    <aside className="assistant-history assistant-desktop-history" aria-label="历史对话">{historyContent}</aside>
    {historyOpen&&<AssistantPanel title="历史对话" className="assistant-history-dialog" onClose={closeHistory}><aside className="assistant-history" aria-label="手机历史对话">{historyContent}</aside></AssistantPanel>}
    <AssistantPanel open={settingsOpen} title="对话设置" className="assistant-settings-dialog" onClose={closeSettings}>
      <div className="assistant-panel-tools"><button type="button" className="button button-secondary" disabled={busy||waiting} onClick={()=>{setSettingsOpen(false);setPicker(true);}}>添加通知{selected.length?' · '+selected.length:''}</button><button type="button" className={'button '+(intent==='plan'?'button-primary':'button-secondary')} aria-pressed={intent==='plan'} disabled={busy||waiting} onClick={()=>{setIntent(intent==='plan'?'chat':'plan');closeSettings();}}>生成计划</button></div>
      <section className="assistant-profile-option"><label><input type="checkbox" checked={useProfile} disabled={busy||waiting} onChange={e=>void profileChoice(e.target.checked)}/>结合我的方向</label><p className="assistant-panel-note">勾选后，本次对话可使用你的目标、兴趣、技能和评分偏好；关闭后不再发送依赖这些资料的历史。</p></section>
      <AssistantConditions key={activeId??'new'} facts={active?.facts??{}} onSave={saveFacts} disabled={busy||waiting}/>
      <details className="assistant-panel-help"><summary>对话与图片说明</summary><p className="assistant-panel-note">可上传或粘贴图片，最多3张、每张4 MiB。发送后由 DeepSeek 处理本问题、图片、有限历史以及所选通知和条件。个人方向仅在勾选后附带。生成的计划需本人确认才会创建正式项目。</p></details>
    </AssistantPanel>
    <section className={'assistant-conversation'+(hasMessages?' has-messages':' is-new')} aria-label="智能助理对话">
      <header className="assistant-chat-heading"><button type="button" className="assistant-mobile-history-trigger" aria-haspopup="dialog" aria-expanded={historyOpen} onClick={()=>setHistoryOpen(true)}>历史对话</button><h1>{active?.title??'智能助理'}</h1><button type="button" className="assistant-mobile-new" disabled={busy} onClick={reset}>新对话</button>{active&&<details className="assistant-chat-menu"><summary aria-label="对话选项">•••</summary><div><button type="button" disabled={busy} onClick={()=>void pin(active)}>{active.pinned?'取消置顶':'置顶对话'}</button><button type="button" disabled={busy} onClick={()=>setRenaming(v=>!v)}>重命名</button><button type="button" disabled={busy} onClick={e=>{e.currentTarget.closest('details')?.removeAttribute('open');setDeleteTarget(active);}}>删除对话</button></div></details>}</header>
      {renaming&&<form className="assistant-rename" onSubmit={e=>{e.preventDefault();void rename();}}><input aria-label="对话名称" value={title} maxLength={80} onChange={e=>setTitle(e.target.value)}/><button type="submit" disabled={busy}>保存</button></form>}
      <div className="assistant-messages" role="log" aria-live="polite" aria-label="聊天记录">
        {active?.has_more&&<button className="text-link assistant-older" disabled={busy} type="button" onClick={()=>void older()}>读取较早的对话</button>}
        {!hasMessages?<div className="assistant-welcome"><span className="assistant-welcome-mark" aria-hidden="true">✧</span><h2>你好，想聊点什么？</h2><p>学习、写作、生活，或者一个新想法。</p></div>:active!.turns!.map(turn=><TurnView key={turn.id} turn={turn} states={sourceStates} liveText={liveTurn===turn.id?liveText:undefined} onRetry={()=>void retry(turn)}/>)}<div ref={tail}/>
      </div>
      <div className="assistant-input-area">
        {feedback&&<p className="assistant-feedback" role="status">{feedback}</p>}
        {error&&<p className="assistant-error" role="alert">{error}{active&&<button type="button" className="text-link" disabled={busy} onClick={()=>{const draft=question;void openChat(active.id).then(()=>setQuestion(draft));}}>重新读取</button>}</p>}
        {waiting&&<div className="assistant-wait" role="status"><span>{liveText?'正在回复…':active?.turns?.some(turn=>(turn.status==='queued'||turn.status==='running')&&turn.thinking)?'正在深度思考…':'正在思考…'}</span><button type="button" className="text-link" onClick={()=>void cancel()}>停止</button></div>}
        {(useProfile||intent==='plan')&&<p className="assistant-mode-note" role="status">{intent==='plan'?'生成计划模式':''}{useProfile?(intent==='plan'?' · 已结合我的方向':'已结合我的方向'):''}</p>}
        <form className="assistant-composer" onSubmit={submit}>
          <AssistantPictures images={images.map(image=>({name:image.name,src:image.data_url}))} disabled={busy||waiting||readingImages} onRemove={index=>{imageRead.current++;setImages(previous=>previous.filter((_,i)=>i!==index));attempt.current=null;}}/>
          {readingImages&&<p className="assistant-image-hint" role="status">正在读取图片…</p>}
          <input ref={fileInput} className="sr-only" type="file" accept="image/jpeg,image/png,image/webp" multiple tabIndex={-1} aria-label="选择图片" disabled={busy||waiting||readingImages} onChange={e=>{const files=Array.from(e.currentTarget.files??[]);e.currentTarget.value='';void addImages(files);}}/>
          {!!selected.length&&<div className="assistant-material-chips" aria-label="已选通知">{selected.map(notice=><div className="assistant-material-chip" key={notice.key}><Link href={notice.href} title={notice.title}>{notice.title}</Link><button type="button" aria-label={'移除通知：'+notice.title} disabled={busy||waiting} onClick={()=>void choose(notice)}>×</button></div>)}</div>}
          <label htmlFor="assistant-question" className="sr-only">给智能助理发送消息</label>
          <textarea id="assistant-question" placeholder="给智能助理发送消息" maxLength={2000} rows={3} value={question} disabled={busy||waiting} onChange={e=>setQuestion(e.target.value)} onPaste={e=>{const files=Array.from(e.clipboardData.items).filter(item=>item.kind==='file'&&item.type.startsWith('image/')).map(item=>item.getAsFile()).filter((file):file is File=>!!file);if(files.length){e.preventDefault();void addImages(files);}}} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();e.currentTarget.form?.requestSubmit();}}}/>
          <div className="assistant-compose-actions">
            <button type="button" className={'assistant-tool-button'+(images.length?' is-on':'')} disabled={busy||waiting||readingImages||images.length>=3} onClick={()=>fileInput.current?.click()}>添加图片{images.length?' · '+images.length:''}</button>
            <button type="button" className={'assistant-tool-button'+(thinking?' is-on':'')} aria-pressed={thinking} disabled={busy||waiting} onClick={()=>setThinking(value=>!value)}>深度思考</button>
            <button type="button" className={'assistant-tool-button assistant-desktop-tool'+(selected.length?' is-on':'')} disabled={busy||waiting} onClick={()=>setPicker(true)}>添加通知{selected.length?' · '+selected.length:''}</button>
            <button type="button" className={'assistant-tool-button assistant-desktop-tool'+(intent==='plan'?' is-on':'')} aria-pressed={intent==='plan'} disabled={busy||waiting} onClick={()=>setIntent(intent==='plan'?'chat':'plan')}>生成计划</button>
            <button type="button" className={'assistant-tool-button assistant-more-tools'+(useProfile||selected.length||intent==='plan'?' is-on':'')} aria-haspopup="dialog" aria-expanded={settingsOpen} onClick={()=>setSettingsOpen(true)}>更多功能</button>
            <button className="assistant-send" type="submit" aria-label={intent==='plan'?'生成待确认计划':'发送消息'} title="Enter 发送，Shift + Enter 换行" disabled={busy||waiting||readingImages||!question.trim()&&!images.length}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6"/></svg></button>
          </div>
        </form>
        <p className="assistant-mobile-note">{images.length?'图片将交由 DeepSeek 分析。':'AI 生成内容，请核对重要信息。'}<button type="button" className="text-link" onClick={()=>setSettingsOpen(true)}>使用说明</button></p>
        <p className="assistant-image-hint">可上传或粘贴图片 · 最多3张，每张4 MiB · 发送后交由 DeepSeek 分析并保存在本对话。</p>
        <div className="assistant-footnote"><span>{intent==='plan'?'描述目标即可生成待确认计划，通知可选；确认后才创建项目。':'可以直接说“帮我制定计划”；内容由 AI 生成，请核对重要信息。'}</span><details><summary>对话说明</summary><p>发送后由 DeepSeek 处理本问题、发送的图片、有限对话历史及你选择的通知、条件。个人方向仅在你勾选后附带；不具备实时联网搜索能力。生成计划最多使用3次共享模型请求。</p></details></div>
      </div>
    </section>
    {picker&&<dialog ref={pickerDialog} className="assistant-picker" aria-labelledby="assistant-picker-title" onCancel={e=>{e.preventDefault();closePicker();}} onClick={e=>{if(e.target===e.currentTarget){const r=e.currentTarget.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closePicker();}}}><header><div><h2 id="assistant-picker-title">添加通知</h2><p>作为对话参考，也可以不添加，直接聊天。</p></div><button type="button" aria-label="关闭通知选择" onClick={closePicker}>×</button></header><label htmlFor="assistant-search" className="sr-only">搜索站内通知</label><input id="assistant-search" type="search" autoFocus placeholder="搜索通知标题" value={search} maxLength={100} onChange={e=>setSearch(e.target.value)}/><div className="assistant-picker-list">{catalog.map(item=>{const chosen=selected.some(s=>s.key===item.key||Boolean(s.url&&s.url===item.url));return <button key={item.key} type="button" aria-pressed={chosen} disabled={busy||waiting} onClick={()=>void choose(item)}><span>{chosen?'✓':'＋'}</span>{item.title}</button>;})}{!catalog.length&&<p>暂无匹配通知，可以换个关键词。</p>}</div><footer><small>已选 {selected.length}/5 · 找到 {total} 条</small><button type="button" className="button button-primary" onClick={closePicker}>完成</button></footer></dialog>}
  </main>;
}
function TurnView({turn,states,liveText,onRetry}:{turn:Turn;states:Record<string,SourceStatus>;liveText?:string;onRetry:()=>void}){
  const changed=turn.sources.some(source=>states[source.key]?.state==='available'&&states[source.key].fingerprint!==source.fingerprint);
  const missing=turn.sources.some(source=>states[source.key]?.state==='unavailable');
  const temporary=turn.sources.some(source=>states[source.key]?.state==='temporary');
  return <section className="assistant-turn"><div className="assistant-user-message"><AssistantPictures images={turn.images.map(image=>({name:image.name,src:image.href}))}/><p>{turn.text}</p></div><div className="assistant-answer"><div className="assistant-answer-label">✧ CampusPilot{turn.profile_dependent&&<small>结合了个人方向</small>}</div>{changed&&<p className="assistant-version-note">通知已更新，以下回答基于提问时的旧版本，请核对最新原文。</p>}{missing&&<p className="assistant-version-note">部分历史来源已移除或不可再用，以下仅保留当时问答与引文。</p>}{temporary&&<p className="assistant-version-note">部分历史来源状态暂时无法核对，不据此判断已删除或仍是最新版本。</p>}
    {turn.answer?turn.answer.paragraphs.map((paragraph,index)=><div className="assistant-paragraph" key={index}>{paragraph.kind==='unknown'&&turn.sources.length>0&&<span className="assistant-answer-kind kind-unknown">待核实</span>}<ChatText text={paragraph.text}/>{paragraph.citations.length>0&&<details><summary>查看 {paragraph.citations.length} 处原文依据</summary>{paragraph.citations.map((citation,index)=><figure key={index}><blockquote>{citation.excerpt}</blockquote><figcaption><Link href={citation.href}>{citation.title} ↗</Link><small>{citation.source_id==='body'?'网页正文':citation.resource_kind==='image'?'图片文字':'已保存资源文字'} · 提问时版本 {citation.fingerprint.slice(0,8)}</small></figcaption></figure>)}</details>}</div>):liveText?<ChatText text={liveText}/>:<p role="status">{turn.status==='queued'||turn.status==='running'?(turn.thinking?'正在深度思考…':'正在思考…'):assistantMessage(turn.reason??'')}</p>}
    {(turn.status==='failed'||turn.status==='interrupted')&&<button type="button" className="text-link assistant-retry" onClick={onRetry}>重新提问 ↗</button>}
    {turn.answer&&turn.status==='interrupted'&&<p className="assistant-answer-note">{assistantMessage(turn.reason??'')}</p>}
    {turn.answer?.tool_trace&&<details className="assistant-tool-trace"><summary>查看准备步骤</summary><ol>{turn.answer.tool_trace.map((t,i)=><li key={i}>{{read_selected_notices:"读取所选通知",check_conditions:"核对已知条件",propose_plan:"生成待确认计划"}[t.tool]??"准备步骤"}</li>)}</ol></details>}{turn.answer?.pending_action_id&&<ActionDraftCard draftId={turn.answer.pending_action_id}/>}
    {turn.answer&&turn.sources.length>0&&<p className="assistant-answer-note">通知依据为提问时版本，最新安排请核对原文。</p>}</div></section>;
}
