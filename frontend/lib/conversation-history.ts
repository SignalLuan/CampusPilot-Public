type DatedConversation={updated_at:string;pinned?:boolean};
export type ConversationHistoryGroup<T>={label:string;items:T[]};
const calendar=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'});
function day(value:Date):number{
  const parts=calendar.formatToParts(value),part=(name:string)=>Number(parts.find(p=>p.type===name)?.value);
  return Date.UTC(part('year'),part('month')-1,part('day'))/86400000;
}
export function groupConversationHistory<T extends DatedConversation>(items:readonly T[],now=new Date()):ConversationHistoryGroup<T>[] {
  const labels=['置顶','今天','昨天','7天内','30天内','更早','时间未注明'];
  const groups=new Map(labels.map(label=>[label,[] as T[]]));
  const today=day(now);
  for(const item of items){
    const date=new Date(item.updated_at);let label:string;
    if(item.pinned)label='置顶';
    else if(!Number.isFinite(date.getTime()))label='时间未注明';
    else{const age=Math.max(0,today-day(date));label=age===0?'今天':age===1?'昨天':age<7?'7天内':age<30?'30天内':'更早';}
    groups.get(label)!.push(item);
  }
  const time=(item:T)=>{const value=Date.parse(item.updated_at);return Number.isFinite(value)?value:-Infinity;};
  return labels.flatMap(label=>{const rows=groups.get(label)!;return rows.length?[{label,items:rows.sort((a,b)=>time(b)-time(a))}]:[];});
}
