import Link from "next/link";
import type {SearchParams} from "@/lib/domain";
import {ImportWorkspace} from "@/components/import-workspace";
import {ImportedArticleReader} from "@/components/imported-article-reader";
import {getApi} from '@/lib/api';
import type {KeySource} from '@/lib/detail-favorites';
export const dynamic="force-dynamic";
export default async function ImportPage({searchParams}:{searchParams:Promise<SearchParams>}) {
  const params=await searchParams;
  const id=Array.isArray(params.id) ? params.id[0] : params.id;
  if(id){
    const [reference,collected]=await Promise.allSettled([getApi().list({q:'',category:''}),getApi().updates()]);
    const favoriteSources:KeySource[]=[...(reference.status==='fulfilled'?reference.value.items.map(item=>({kind:'reference' as const,id:item.id,url:item.source_url})):[]),...(collected.status==='fulfilled'?collected.value.items.map(item=>({kind:'collected' as const,id:item.id,url:item.url})):[])];
    return <main id="main" className="page-shell updates-page"><ImportedArticleReader id={id} favoriteSources={favoriteSources}/></main>;
  }
  return <main id="main" className="page-shell import-page"><Link className="text-link" href="/discover">← 返回公告列表</Link><header className="import-page-heading"><h1>导入公告</h1></header><ImportWorkspace initialId={null}/></main>;
}
