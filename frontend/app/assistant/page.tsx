import {AssistantPage} from '@/components/assistant';
import {validNoticeKey} from '@/lib/assistant-selection';
export const dynamic='force-dynamic';
export const metadata={title:'智能助理'};
export default async function Page({searchParams}:{searchParams:Promise<Record<string,string|string[]|undefined>>}){
  const params=await searchParams;
  const selected=(Array.isArray(params.notice)?params.notice:params.notice?[params.notice]:[]).filter(validNoticeKey).slice(0,5);
  const conversation=typeof params.conversation==='string'&&/^[a-f0-9]{32}$/.test(params.conversation)?params.conversation:undefined;
  return <AssistantPage initialIds={selected} initialConversation={conversation} initialIntent={params.plan==='1'?'plan':'chat'}/>;
}
