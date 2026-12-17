import {articleIdentity} from './discovery.ts';
import {safeSourceUrl,FILTER_CATEGORIES,type PrimaryCategory} from './domain.ts';
import {parseEvaluation,parseDirectionRating,ratingQuality,type EvaluationProfile,type DirectionRating} from './direction-scoring.ts';
import {parseImportedOpportunities,type ImportedOpportunity} from './imported-opportunities.ts';

export const PROFILE_FIELDS = ['goals','ideas','strengths','focus','interests','needs','avoid'] as const;
export type ProfileField = typeof PROFILE_FIELDS[number];
export type DirectionProfile = Record<ProfileField,string>&{evaluation?:EvaluationProfile};
export type MatchReason = {field:ProfileField;label:string;profile_excerpt:string;word:string;location:'title'|'body';excerpt:string};
export type MatchReasonGroup=Pick<MatchReason,'profile_excerpt'|'word'|'location'|'excerpt'>&{labels:string[]};
export function groupMatchReasons(reasons:readonly MatchReason[]):MatchReasonGroup[]{
  const groups=new Map<string,MatchReasonGroup>();
  for(const reason of reasons){const key=JSON.stringify([reason.profile_excerpt,reason.word,reason.location,reason.excerpt]),previous=groups.get(key);if(previous){if(!previous.labels.includes(reason.label))previous.labels.push(reason.label);}else groups.set(key,{profile_excerpt:reason.profile_excerpt,word:reason.word,location:reason.location,excerpt:reason.excerpt,labels:[reason.label]});}
  return [...groups.values()];
}
export type ArticleMatch = {key:string;title:string;primary_category:PrimaryCategory;url:string;href:string;fingerprint:string;status:'related'|'excluded'|'undetermined';reasons:MatchReason[];excluded:MatchReason[];unrecognized:ProfileField[];rating?:DirectionRating};
export type ProfileSnapshot = {profile:DirectionProfile|null;version:string|null;matches:ArticleMatch[];last_scan:string|null;error:string|null;followed_sources_count?:number;imported_opportunities?:ImportedOpportunity[]};
export function emptyProfile():DirectionProfile {return {goals:'',ideas:'',strengths:'',focus:'',interests:'',needs:'',avoid:''};}
function invalid():never {throw new Error('个人信息响应无效');}
function obj(v:unknown):Record<string,unknown> {return v && typeof v==='object' && !Array.isArray(v)? v as Record<string,unknown>:invalid();}
function str(v:unknown):string {return typeof v==='string'?v:invalid();}
function arr(v:unknown):unknown[] {return Array.isArray(v)?v:invalid();}
function field(v:unknown):ProfileField {return PROFILE_FIELDS.includes(v as ProfileField)?v as ProfileField:invalid();}
export function parseProfile(v:unknown):DirectionProfile {
  const value=obj(v);if(Object.keys(value).some(k=>!(PROFILE_FIELDS as readonly string[]).includes(k)&&k!=='evaluation'))invalid();
  const result=emptyProfile();
  for(const k of PROFILE_FIELDS){result[k]=str(value[k]);if(result[k].length>2000)invalid();}
  if(value.evaluation!==undefined)result.evaluation=parseEvaluation(value.evaluation);
  return result;
}
function reason(v:unknown):MatchReason {
  const r=obj(v),location=r.location;
  if(location!=='title'&&location!=='body')invalid();
  return {field:field(r.field),label:str(r.label),profile_excerpt:str(r.profile_excerpt),word:str(r.word),location,excerpt:str(r.excerpt)};
}
export function parseSnapshot(v:unknown):ProfileSnapshot {
  const s=obj(v);
  if(s.followed_sources_count!==undefined&&(typeof s.followed_sources_count!=='number'||!Number.isInteger(s.followed_sources_count)||s.followed_sources_count<0||s.followed_sources_count>1000))invalid();
  return {profile:s.profile===null?null:parseProfile(s.profile),version:s.version===null?null:str(s.version),
    ...(s.imported_opportunities===undefined?{}:{imported_opportunities:parseImportedOpportunities(s.imported_opportunities)}),
    ...(s.followed_sources_count===undefined?{}:{followed_sources_count:s.followed_sources_count as number}),
    last_scan:s.last_scan===null?null:str(s.last_scan),error:s.error===null?null:str(s.error),
    matches:arr(s.matches).map(v=>{
      const m=obj(v),url=str(m.url),href=str(m.href),status=m.status;
      if(!safeSourceUrl(url)||!/^\/(?:updates\/[a-f0-9]{32}|opportunities\/[A-Za-z0-9_-]{1,100}|import\?id=[a-f0-9]{32})$/.test(href))invalid();
      if(status!=='related'&&status!=='excluded'&&status!=='undetermined')invalid();
      const category=m.primary_category??'unknown';if(!FILTER_CATEGORIES.includes(category as PrimaryCategory))invalid();
      return {key:str(m.key),title:str(m.title),primary_category:category as PrimaryCategory,url,href,fingerprint:str(m.fingerprint),status,
        reasons:arr(m.reasons).map(reason),excluded:arr(m.excluded).map(reason),unrecognized:arr(m.unrecognized).map(field),...(m.rating===undefined?{}:{rating:parseDirectionRating(m.rating)})};
    })};
}
export function uniqueMatches(matches:ArticleMatch[]):ArticleMatch[] {
  const byUrl=new Map<string,ArticleMatch>();
  const priority={undetermined:0,related:1,excluded:2};
  for(const match of matches){
    const key=articleIdentity(match.url)??match.key,old=byUrl.get(key);
    if(!old||priority[match.status]>priority[old.status]||(match.status===old.status&&ratingQuality(match.rating)>ratingQuality(old.rating)))byUrl.set(key,match);
  }
  return [...byUrl.values()];
}
export function selectMatch(snapshot:ProfileSnapshot,key:string,url:string):ArticleMatch|undefined {
  // Apply an exclusion seen in any saved alias to the same article everywhere.
  return uniqueMatches(snapshot.matches).find(m=>articleIdentity(m.url)===articleIdentity(url))??snapshot.matches.find(m=>m.key===key);
}
