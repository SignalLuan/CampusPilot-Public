import {articleIdentity,favoriteKeyOf,type DiscoveryItem} from './discovery.ts';
import {safeSourceUrl,FILTER_CATEGORIES,type PrimaryCategory} from './domain.ts';
import {selectMatch,type ProfileSnapshot} from './profile-client.ts';

export type ImportedOpportunity={id:string;key:string;title:string;source_url:string;href:string;primary_category:PrimaryCategory;status:'queued'|'running'|'finished'|'failed'|'interrupted';activity_status:'ready'|'pending'|'failed'|'unavailable'|null};
export function parseImportedOpportunities(value:unknown):ImportedOpportunity[]{
  if(!Array.isArray(value)||value.length>2000)throw Error('导入公告响应无效');
  return value.map(input=>{
    if(!input||typeof input!=='object')throw Error('导入公告响应无效');
    const v=input as ImportedOpportunity;
    if(typeof v.id!=='string'||!/^[a-f0-9]{32}$/.test(v.id)||v.key!=='imported:'+v.id||v.href!=='/import?id='+v.id||typeof v.title!=='string'||v.title.length>500||typeof v.source_url!=='string'||!safeSourceUrl(v.source_url)||!FILTER_CATEGORIES.includes(v.primary_category)||!['queued','running','finished','failed','interrupted'].includes(v.status)||!['ready','pending','failed','unavailable',null].includes(v.activity_status))throw Error('导入公告响应无效');
    return {id:v.id,key:v.key,title:v.title,source_url:v.source_url,href:v.href,primary_category:v.primary_category,status:v.status,activity_status:v.activity_status};
  });
}
export function mergeOwnedOpportunities(publicItems:DiscoveryItem[],owned:ImportedOpportunity[]):DiscoveryItem[]{
  const seen=new Set<string>(),cards:DiscoveryItem[]=[];
  for(const item of owned){
    const identity=articleIdentity(item.source_url)??item.key;
    if(seen.has(identity))continue;seen.add(identity);
    const pending=item.status==='queued'||item.status==='running';
    const aliases=publicItems.filter(card=>articleIdentity(card.source_url)===identity).flatMap(card=>card.favorite_keys);
    cards.push({key:item.key,id:item.id,kind:'imported',title:item.title,source_url:item.source_url,href:item.href,primary_category:item.primary_category,publisher:null,published_date:null,status_label:pending?'我的导入 · 整理中':'我的导入 · 仅本人可见',tone:pending?'pending':item.activity_status==='ready'?'ready':'failed',certainty:pending?'pending':item.activity_status==='ready'?'confirmed':'failed',category_conflict:false,deadline:null,schedule:null,location:null,unread:0,favorite_keys:[...new Set([favoriteKeyOf({kind:'imported',id:item.id}),...aliases])],also_collected:null});
  }
  return [...cards,...publicItems.filter(item=>!seen.has(articleIdentity(item.source_url)??item.key))];
}
export function ownedArticleFavoriteKeys(keys:string[],sourceUrl:string|undefined,owned:readonly ImportedOpportunity[]):string[]{
  const identity=sourceUrl?articleIdentity(sourceUrl):null;
  if(!identity)return [...keys];
  return [...new Set([...keys,...owned.filter(item=>articleIdentity(item.source_url)===identity).map(item=>favoriteKeyOf({kind:'imported',id:item.id}))])];
}
export function directionCandidates(items:DiscoveryItem[],snapshot:ProfileSnapshot|null,_expiredUrls:string[]=[]):DiscoveryItem[]{
  if(!snapshot)return [];
  return items.filter(item=>{
    const match=selectMatch(snapshot,item.key,item.source_url);
    if(match?.status==='excluded'||match?.rating?.eligibility.status==='ineligible')return false;
    if(item.kind==='imported')return true;
    if(!snapshot.profile)return false;
    return match?.status==='related';
  });
}
