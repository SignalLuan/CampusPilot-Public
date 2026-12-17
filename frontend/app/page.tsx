import {redirect} from 'next/navigation';
import {getApi} from '@/lib/api';
import {listHref,normalizeFilters,type SearchParams} from '@/lib/domain';
import {mergeDiscovery,sortByPublishedDate} from '@/lib/discovery';
import {HomeDashboard} from '@/components/home-dashboard';
export const metadata={title:'我的方向'};
export const dynamic='force-dynamic';
export default async function Home({searchParams}:{searchParams:Promise<SearchParams>}){
  const params=await searchParams;
  if(['q','category','temporal_status','scope'].some(key=>key in params))redirect(listHref(normalizeFilters(params)));
  const [reference,collected]=await Promise.allSettled([getApi().list({q:'',category:''}),getApi().updates()]);
  const samples=reference.status==='fulfilled'?reference.value.items:[];
  const notices=collected.status==='fulfilled'?collected.value.items:[];
  const unavailable=reference.status==='rejected'&&collected.status==='rejected';
  const problem=unavailable?'公开列表暂时读取失败，请稍后重新加载。':reference.status==='rejected'?'参考样本暂时读取失败，以下只使用已读取的采集文章。':collected.status==='rejected'?'采集列表暂时读取失败，以下只使用已读取的参考样本。':null;
  return <HomeDashboard items={sortByPublishedDate(mergeDiscovery(samples,notices))} problem={problem} unavailable={unavailable}/>;
}
