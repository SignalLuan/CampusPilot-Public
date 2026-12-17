export type SelectedNotice={key:string;title:string;href:string;url?:string};
export function validNoticeKey(value:unknown):value is string{return typeof value==='string'&&/^(?:reference:[A-Za-z0-9_-]{1,80}|(?:collected|imported):[a-f0-9]{32})$/.test(value);}
export function noticeFromHref(href:string,title:string,url?:string):SelectedNotice{
  const imported=/^\/import\?id=([a-f0-9]{32})$/.exec(href);
  if(imported)return {key:'imported:'+imported[1],title,href,...(url?{url}:{})};
  const found=/^\/(opportunities|updates)\/([A-Za-z0-9_-]+)(?:\?[^#]*)?$/.exec(href);
  if(!found)throw new Error('invalid_notice');
  const key=(found[1]==='updates'?'collected:':'reference:')+found[2];
  if(!validNoticeKey(key))throw new Error('invalid_notice');
  return {key,title,href:`/${found[1]}/${found[2]}`,...(url?{url}:{})};
}
export function toggleNotice(current:SelectedNotice[],item:SelectedNotice):SelectedNotice[]{
  const same=(existing:SelectedNotice)=>existing.key===item.key||Boolean(item.url&&existing.url===item.url);
  if(current.some(same))return current.filter(n=>!same(n));
  if(current.length>=5)throw new Error('最多选择5条通知');
  return [...current,item];
}
export function assistantHref(items:SelectedNotice[]):string{
  const query=new URLSearchParams();
  for(const item of items.slice(0,5)){if(!validNoticeKey(item.key))throw new Error('invalid_notice');query.append('notice',item.key);}
  return '/assistant'+(query.size?'?'+query.toString():'');
}
