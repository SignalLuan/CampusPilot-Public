'use client';
import {usePersonal} from './personal-match';
import {useAuth} from './auth';
import {BatchedStudentArticles} from './batched-student-articles';
import {EmptyPanel,ErrorPanel} from './ui';
import {mergeOwnedOpportunities} from '@/lib/imported-opportunities';
import {matchesFilters,type DiscoveryItem} from '@/lib/discovery';
import {assessStudentVisibility} from '@/lib/student-visibility';
import {listHref,type Filters} from '@/lib/domain';

export function DiscoverResults({items,filters,bothFailed}:{items:DiscoveryItem[];filters:Filters;bothFailed:boolean}){
  const {snapshot,loading,error}=usePersonal();
  const {loading:authLoading,error:authError}=useAuth();
  const pending=authLoading||loading, failed=!!error||!!authError;
  const owned=snapshot?.imported_opportunities??[];
  const merged=mergeOwnedOpportunities(items,owned);
  const visible=merged.filter(item=>{
    if(filters.scope!=='all'&&item.kind!=='imported'&&assessStudentVisibility({title:item.title}).visibility==='archive')return false;
    return matchesFilters(item,filters);
  });
  return <><div className="results-heading"><h2 id="results-heading">公告列表 <span className="result-count">{pending&&!visible.length?'读取中':failed&&!visible.length?'暂不可用':`${visible.length} 条`}</span></h2></div>
    {owned.length>0&&<p className="direction-notice">已加入 {owned.length} 篇你导入的公告，仅本人可见；卡片按你的方向显示评分，点击可回到已保存的报告。</p>}
    {pending&&<p className="secondary-text" role="status">正在读取你导入的公告…</p>}
    {error&&<p className="collection-warning" role="status">你导入的公告暂时无法读取，已保存的文章仍保留，请稍后重试。</p>}
    {visible.length?<BatchedStudentArticles key={listHref(filters)} items={visible} filters={filters} size={5}/>:pending?null:(bothFailed||failed)?<ErrorPanel retryHref={listHref(filters)}/>:<EmptyPanel/>}
  </>;
}
