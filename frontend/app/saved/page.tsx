import {getApi} from "@/lib/api";
import {FavoritesList} from "@/components/favorites";
import {mergeDiscovery,sortByPublishedDate} from "@/lib/discovery";
export const dynamic="force-dynamic";
export default async function SavedPage(){
  const [reference,collected]=await Promise.allSettled([getApi().list({q:"",category:""}),getApi().updates()]);
  const items=sortByPublishedDate(mergeDiscovery(
    reference.status==="fulfilled"?reference.value.items:[],
    collected.status==="fulfilled"?collected.value.items:[],
  ));
  const partial=reference.status==="rejected"?"参考样本暂时读取失败，标注为参考样本的收藏会先显示在“暂不在当前列表”里。":collected.status==="rejected"?"自动采集列表暂时读取失败，标注为自动采集的收藏会先显示在“暂不在当前列表”里。":null;
  return <main id="main" className="page-shell saved-page"><div className="page-intro"><h1>我的收藏</h1></div>{partial&&<p className="collection-warning" role="status">{partial}收藏记录不会被删除。</p>}<FavoritesList items={items}/></main>;
}
