import type {MouseEvent} from 'react';
import {historyStatus,type ImportHistoryItem,type ImportHistoryPage} from '@/lib/import-history';

export function ImportHistory({page,loading,error,offset,activeId,onSelect,onPage,onRefresh}:{page:ImportHistoryPage|null;loading:boolean;error:string|null;offset:number;activeId:string|null;onSelect:(item:ImportHistoryItem)=>void;onPage:(offset:number)=>void;onRefresh:()=>void}){
  function open(event:MouseEvent<HTMLAnchorElement>,item:ImportHistoryItem){
    if(event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    event.preventDefault();onSelect(item);
  }
  return <section className="import-history" aria-labelledby="import-history-title">
    <div className="import-history-heading"><div><h2 id="import-history-title">我的导入记录</h2><p className="secondary-text">已保存的文章和报告可随时重新打开，仅本人可见。</p></div><button type="button" className="text-link" disabled={loading} onClick={onRefresh}>{loading?'读取中…':'刷新记录'}</button></div>
    {error&&<p role="alert">{error} <button type="button" className="text-link" onClick={onRefresh}>重试</button></p>}
    {!page&&!error&&<p role="status">正在读取已保存的导入记录…</p>}
    {page&&<>{page.items.length===0?<p className="secondary-text">{page.total===0?'还没有导入记录，提交公告后会自动保存在这里。':'这一页暂时没有记录，可返回上一页。'}</p>:<ol className="import-history-list">{page.items.map(item=><li key={item.id} className={item.id===activeId?'is-current':undefined}><a className="import-history-link" href={`/import?id=${encodeURIComponent(item.id)}`} onClick={event=>open(event,item)} aria-current={item.id===activeId?'true':undefined}><span className="import-history-title">{item.title||'导入的公告'}</span><span className="status-badge status-unknown">{historyStatus(item)}</span><span className="secondary-text import-history-source">{item.source_url}</span></a><span className="secondary-text import-history-date">最后保存：{new Date(item.updated_at).toLocaleString('zh-CN',{hour12:false})}</span></li>)}</ol>}
      <div className="import-history-pagination"><span className="secondary-text">共 {page.total} 篇{page.total>0?` · 第 ${Math.floor(offset/page.limit)+1} 页`:''}</span><button type="button" className="text-link" disabled={loading||offset===0} onClick={()=>onPage(Math.max(0,offset-page.limit))}>上一页</button><button type="button" className="text-link" disabled={loading||offset+page.items.length>=page.total} onClick={()=>onPage(offset+page.limit)}>下一页</button></div>
    </>}
  </section>;
}
