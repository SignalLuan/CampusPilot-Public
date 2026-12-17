import {selectMatch,type ProfileSnapshot,type DirectionProfile} from './profile-client.ts';
import {safeSourceUrl} from './domain.ts';
import estimationRules from '../../contracts/direction-estimation.json' with {type:'json'};
import scoringRules from '../../contracts/direction-rules.json' with {type:'json'};
export {scoringRules};

export const DIMENSION_IDS=['goal','growth','output','recognition','efficiency','interest'] as const;
export type DimensionId=typeof DIMENSION_IDS[number];
export type DirectionPriority='balanced'|'growth'|'advancement'|'efficiency';
export type DirectionWeights=Record<DimensionId,number>;
export type EvaluationProfile={education?:string;skill_level:string;weekly_hours:string;school:string;college:string;graduation_year:string;priority:DirectionPriority;weights?:DirectionWeights;ai_consent?:boolean};
export const PRIORITY_LABELS:Record<DirectionPriority,string>={balanced:'综合推荐',growth:'能力成长优先',advancement:'奖项升学优先',efficiency:'时间效率优先'};
export const DIMENSION_LABELS:Record<DimensionId,string>={goal:'目标契合',growth:'能力成长',output:'成果产出',recognition:'认可与实用价值',efficiency:'时间效率',interest:'兴趣契合'};
export const PRIORITY_WEIGHTS:Record<DirectionPriority,DirectionWeights>=scoringRules.weights;
export type DirectionMode=DirectionPriority|'custom';
export function directionMode(value:EvaluationProfile):DirectionMode{return value.priority==='balanced'&&value.weights?'custom':value.priority;}
export function selectDirectionMode(value:EvaluationProfile,mode:DirectionMode):EvaluationProfile{
  if(mode==='custom')return {...value,priority:'balanced',weights:{...(value.weights??PRIORITY_WEIGHTS[value.priority])}};
  const {weights,...rest}=value;
  return {...rest,priority:mode,...(mode!=='balanced'&&weights?{weights}:{})};
}
export function adjustDirectionWeight(weights:DirectionWeights,id:DimensionId,percentage:number):DirectionWeights{
  const selected=Math.max(0,Math.min(100,Math.round(percentage)));
  if(!Number.isFinite(selected))return {...weights};
  const others=DIMENSION_IDS.filter(key=>key!==id),remaining=100-selected;
  const denominator=others.reduce((sum,key)=>sum+weights[key],0);
  const parts=others.map(key=>{const exact=denominator?weights[key]*remaining/denominator:remaining/others.length;return {key,whole:Math.floor(exact),fraction:exact-Math.floor(exact)};});
  const remainder=remaining-parts.reduce((sum,p)=>sum+p.whole,0);
  [...parts].sort((a,b)=>b.fraction-a.fraction).slice(0,remainder).forEach(part=>part.whole++);
  return {...Object.fromEntries(parts.map(p=>[p.key,p.whole])),[id]:selected} as DirectionWeights;
}
export type ScoreEvidence={location:'title'|'body';excerpt:string};
type Confidence='high'|'medium'|'low';
export type RatingStatus='complete'|'partial'|'pending'|'unavailable'|'failed'|'budget';
export type DirectionDimension={id:DimensionId;score:number|null;reason:string;evidence:ScoreEvidence[];basis?:'estimate'|'evidence';assessment?:'scored'|'unknown'|'not_applicable';confidence?:'high'|'medium'|'low';missing?:string[]};
export type RatingFact={kind:string;value:string;evidence:ScoreEvidence[]};
export type AwardFact={id:string;issuer:string;level:string;grade:string;stage:string;source_url:string;source_title:string;status:'verified';reason:string};
export type DirectionRating={version:'direction-score-v1';rules_version?:'direction-rules-v2';facts?:RatingFact[];award?:AwardFact;method:'ai'|'estimate'|'hybrid';status:RatingStatus;ai_status?:RatingStatus;dimensions:DirectionDimension[];total:number|null;range:{min:number;max:number};coverage:number;eligibility:{status:'eligible'|'ineligible'|'unknown';reason:string;evidence:ScoreEvidence[]};advancement:{status:'conditional'|'experience'|'not_counted'|'pending'|'not_applicable';reason:string;source_url:string|null;policy_id:string|null};warnings:string[];evaluated_at:string|null};
export function defaultEvaluation():EvaluationProfile{return {skill_level:'',weekly_hours:'',school:'',college:'',graduation_year:'',priority:'balanced',ai_consent:false};}
function invalid():never{throw new Error('方向评分响应无效');}
function obj(value:unknown):Record<string,unknown>{return value!==null&&typeof value==='object'&&!Array.isArray(value)?value as Record<string,unknown>:invalid();}
function text(value:unknown,max=2000):string{return typeof value==='string'&&value.length<=max?value:invalid();}
function number(value:unknown,min=0,max=100,integer=false):number{return typeof value==='number'&&Number.isFinite(value)&&value>=min&&value<=max&&(!integer||Number.isInteger(value))?value:invalid();}
function list(value:unknown,max:number):unknown[]{return Array.isArray(value)&&value.length<=max?value:invalid();}
function choice<T extends string>(value:unknown,choices:readonly T[]):T{return choices.includes(value as T)?value as T:invalid();}
function only(value:Record<string,unknown>,keys:readonly string[]){if(Object.keys(value).some(k=>!keys.includes(k)))invalid();}
export function parseEvaluation(value:unknown):EvaluationProfile{
  const v=obj(value);only(v,['skill_level','weekly_hours','school','college','graduation_year','education','priority','weights','ai_consent']);const result=defaultEvaluation();
  for(const key of ['skill_level','weekly_hours','school','college','graduation_year','education'] as const)if(v[key]!==undefined)result[key]=text(v[key]);
  if(v.priority!==undefined)result.priority=choice(v.priority,['balanced','growth','advancement','efficiency']);
  if(v.ai_consent!==undefined){if(typeof v.ai_consent!=='boolean')invalid();result.ai_consent=v.ai_consent;}
  if(v.weights!==undefined){const weights=obj(v.weights);only(weights,DIMENSION_IDS);const normalized={} as DirectionWeights;for(const id of DIMENSION_IDS)normalized[id]=number(weights[id],0,100,true);if(Object.values(normalized).reduce((a,b)=>a+b,0)!==100)invalid();result.weights=normalized;}
  return result;
}
function evidence(value:unknown):ScoreEvidence[]{return list(value,8).map(item=>{const v=obj(item);only(v,['location','excerpt']);const excerpt=text(v.excerpt);if(!excerpt.trim())invalid();return {location:choice(v.location,['title','body']),excerpt};});}
export function dimensionBasis(d:DirectionDimension):'estimate'|'evidence'|null{return d.basis??(d.score!==null&&d.evidence.length>0?'evidence':null);}
export function parseDirectionRating(value:unknown):DirectionRating{
  const v=obj(value);only(v,['version','rules_version','facts','award','method','status','ai_status','dimensions','total','range','coverage','eligibility','advancement','warnings','evaluated_at']);
  const method=choice(v.method,['ai','estimate','hybrid']);
  const dimensions:DirectionDimension[]=list(v.dimensions,6).map(item=>{const d=obj(item);only(d,['id','score','reason','evidence','basis','assessment','confidence','missing']);const basis=d.basis===undefined?undefined:choice(d.basis,['estimate','evidence']);const assessment=d.assessment===undefined?undefined:choice(d.assessment,['scored','unknown','not_applicable']);if(assessment==='scored'&&d.score===null||assessment&&assessment!=='scored'&&d.score!==null)invalid();return {id:choice(d.id,DIMENSION_IDS),score:d.score===null?null:number(d.score,basis==='estimate'?1:0,5,true),reason:text(d.reason),evidence:evidence(d.evidence),...(basis?{basis}:{}),...(assessment?{assessment}:{}),...(d.confidence===undefined?{}:{confidence:choice<Confidence>(d.confidence,['high','medium','low'])}),...(d.missing===undefined?{}:{missing:list(d.missing,8).map(x=>text(x,200))})};});
  if(dimensions.length!==6||new Set(dimensions.map(d=>d.id)).size!==6)invalid();
  if(dimensions.some(d=>(d.basis==='evidence'||d.score!==null&&d.basis!=='estimate'||d.assessment==='not_applicable')&&d.evidence.length===0))invalid();
  if(method==='ai'&&dimensions.some(d=>d.basis==='estimate'))invalid();
  if(method==='estimate'&&dimensions.some(d=>d.score!==null&&dimensionBasis(d)!=='estimate'))invalid();
  const r=obj(v.range),e=obj(v.eligibility),a=obj(v.advancement);only(r,['min','max']);only(e,['status','reason','evidence']);only(a,['status','reason','source_url','policy_id']);
  const range={min:number(r.min),max:number(r.max)};if(range.min>range.max)invalid();
  const eligibility={status:choice(e.status,['eligible','ineligible','unknown']),reason:text(e.reason),evidence:evidence(e.evidence)};
  const source_url=a.source_url===null?null:text(a.source_url);if(source_url!==null&&(!safeSourceUrl(source_url)||!source_url.startsWith('https://')))invalid();
  const advancement={status:choice(a.status,['conditional','experience','not_counted','pending','not_applicable']),reason:text(a.reason),source_url,policy_id:a.policy_id===null?null:text(a.policy_id,200)};
  const status=choice(v.status,['complete','partial','pending','unavailable','failed','budget']);const total=v.total===null?null:number(v.total);
  if(method!=='ai'&&(status!=='partial'||total!==null))invalid();
  if(total!==null&&(status!=='complete'||eligibility.status!=='eligible'||dimensions.some(d=>d.score===null&&d.assessment!=='not_applicable')))invalid();
  if(status==='complete'&&total===null)invalid();
  const coverage=number(v.coverage);if(status==='complete'&&(coverage!==100||range.min!==total||range.max!==total))invalid();
  const evaluated_at=v.evaluated_at===null?null:text(v.evaluated_at,100);if(evaluated_at!==null&&(!/^\d{4}-\d{2}-\d{2}T/.test(evaluated_at)||!Number.isFinite(Date.parse(evaluated_at))))invalid();
  const facts=v.facts===undefined?undefined:list(v.facts,16).map(raw=>{const f=obj(raw);only(f,['kind','value','evidence']);return {kind:choice(f.kind,['name','type','organizers','eligibility','dates','schedule','time','location','tasks','guidance','outputs','awards','costs']),value:text(f.value,300),evidence:evidence(f.evidence)};});
  let award:AwardFact|undefined;if(v.award!==undefined){const a=obj(v.award);only(a,['id','issuer','level','grade','stage','source_url','source_title','status','reason']);const source_url=text(a.source_url,2048);if(!safeSourceUrl(source_url)||!source_url.startsWith('https://'))invalid();award={id:text(a.id,100),issuer:text(a.issuer,300),level:choice(a.level,['college','university','provincial','national','international']),grade:text(a.grade,300),stage:text(a.stage,300),source_url,source_title:text(a.source_title,300),status:choice(a.status,['verified']),reason:text(a.reason)};}
  return {version:choice(v.version,['direction-score-v1']),...(v.rules_version===undefined?{}:{rules_version:choice<'direction-rules-v2'>(v.rules_version,['direction-rules-v2'])}),...(facts?{facts}:{}),...(award?{award}:{}),method,status,...(v.ai_status===undefined?{}:{ai_status:choice<RatingStatus>(v.ai_status,['complete','partial','pending','unavailable','failed','budget'])}),dimensions,total,range,coverage,eligibility,advancement,warnings:list(v.warnings,20).map(s=>text(s)),evaluated_at};
}
function applicableWeights(rating:DirectionRating,priority:DirectionPriority,custom?:DirectionWeights){
  const weights=priority==='balanced'&&custom?custom:PRIORITY_WEIGHTS[priority];
  const excluded=new Set(rating.dimensions.filter(d=>d.assessment==='not_applicable').map(d=>d.id));
  const denominator=DIMENSION_IDS.reduce((n,key)=>n+(excluded.has(key)?0:weights[key]),0);
  return Object.fromEntries(DIMENSION_IDS.map(key=>[key,excluded.has(key)||!denominator?0:weights[key]*100/denominator])) as DirectionWeights;
}
export function weightedDirectionScore(rating:DirectionRating,priority:DirectionPriority='balanced',custom?:DirectionWeights){
  const weights=applicableWeights(rating,priority,custom);let min=0,missing=0;
  if(!Object.values(weights).some(w=>w>0))return {total:null,range:{min:0,max:0},coverage:0};
  for(const d of rating.dimensions){if(d.score===null)missing+=weights[d.id];else min+=d.score/5*weights[d.id];}
  const round=(value:number)=>Math.round(value*100)/100;
  return {total:rating.method==='ai'&&rating.status==='complete'&&rating.eligibility.status==='eligible'&&rating.dimensions.every(d=>d.score!==null||d.assessment==='not_applicable')?round(min):null,range:{min:round(min),max:round(min+missing)},coverage:round(100-missing)};
}
// Keep v1 percentage fields compatible; recommendation display and ranking use this 1–5 estimate.
export function recommendationScore(rating:DirectionRating,priority:DirectionPriority='balanced',custom?:DirectionWeights):number|null{
  if(rating.rules_version==='direction-rules-v2'&&rating.dimensions.some(d=>d.score===null))rating=basicRating(null,{title:''},rating);
  const weights=applicableWeights(rating,priority,custom);
  let sum=0,knownWeight=0;
  for(const dimension of rating.dimensions){
    const weight=weights[dimension.id],score=dimension.score;

    if(score===null||!Number.isFinite(score)||score<0||score>5||!Number.isFinite(weight)||weight<=0)continue;
    sum+=Math.max(1,score)*weight;knownWeight+=weight;
  }
  return knownWeight>0?Math.round(sum/knownWeight*10)/10:null;
}
export function ratingQuality(rating:DirectionRating|undefined):number{if(!rating)return 0;const verified=rating.dimensions.filter(d=>d.score!==null&&dimensionBasis(d)==='evidence').length;return (rating.eligibility.status==='ineligible'?10000:0)+verified*1000+(rating.status==='complete'?200:rating.status==='partial'?100:1)+rating.coverage/100;}

export type RatingDocument={title:string;text?:string;category?:string;primary_category?:string};
const NEGATION=/不喜欢|不想|不关注|不考虑|不需要|不感兴趣|暂不|不要|排除|不参加|不安排|不提供|不涉及|不要求|无需|没有|取消|不会|不含|并非/;
function positive(source:string,word:string):boolean{
  const haystack=source.toLowerCase(),needle=word.toLowerCase();let offset=0;
  while(offset<=haystack.length){const start=haystack.indexOf(needle,offset);if(start<0)return false;const end=start+needle.length;offset=end||start+1;
    if(/^[\x00-\x7f]+$/.test(word)&&(/[A-Za-z0-9]/.test(source[start-1]??'')||/[A-Za-z0-9]/.test(source[end]??'')))continue;
    const prefix=Array.from(source.slice(0,start)).slice(-20).join('').split(/[。！？；;，,\n]|但是|不过|然而|但/).at(-1)??'';
    if(NEGATION.test(prefix)||/^[ \t:：（(]*(?:我)?(?:均|都|皆)?(?:不感兴趣|不喜欢|不想参加|暂不考虑|暂不关注|不考虑|不提供|不安排|不要求|不涉及|不参加|不需要|不含|未提供|未安排|未要求|未涉及|已取消)/.test(source.slice(end)))continue;
    return true;
  }return false;
}
function hasSignal(sources:string[],words:readonly string[]):boolean{return sources.some(source=>words.some(word=>positive(source,word)));}
export function basicRating(profile:DirectionProfile|null,document:RatingDocument,aiRating?:DirectionRating|null):DirectionRating{
  if(aiRating?.rules_version==='direction-rules-v2'){
    const local=basicRating(profile,document),certificate=estimationRules.types[0].keywords.some(k=>positive(document.title,k))&&!estimationRules.qualification_exclusions.some(w=>document.title.includes(w));
    const floors:Partial<Record<DimensionId,number>>={goal:4,growth:3,output:4,recognition:5,efficiency:3};
    const dimensions=local.dimensions.map(base=>{const old=aiRating.dimensions.find(d=>d.id===base.id)!;
      if(old.score!==null&&(!certificate||old.score>=(floors[base.id]??1)))return {...old,basis:dimensionBasis(old)??'estimate'} as DirectionDimension;
      return {...base,score:certificate?Math.max(base.score!,floors[base.id]??1):base.score,assessment:'scored' as const,confidence:'low' as const,missing:old.missing??[],reason:'预估：'+(certificate?'考试与证书的通用实用价值，未确认本人是否需要或已通过。':'依事项类型给出参考分，个人适用性待确认。')+' '+old.reason};});
    const estimated=dimensions.some(d=>d.basis==='estimate');return {...aiRating,dimensions,method:estimated?'hybrid':'ai',status:estimated?'partial':aiRating.status,total:estimated?null:aiRating.total,coverage:100,range:estimated?{min:0,max:100}:aiRating.range};
  }
  if(aiRating&&aiRating.method!=='ai'&&aiRating.dimensions.every(d=>d.score!==null))return aiRating;
  const sources=[Array.from(document.title).slice(0,500).join(''),Array.from(document.text??'').slice(0,6000).join('')];
  const type=sources.flatMap(source=>estimationRules.types.filter(type=>(type.id!=='qualification'||!estimationRules.qualification_exclusions.some(w=>document.title.includes(w)))&&hasSignal([source],type.keywords)))[0];
  const baseline=type?.scores??estimationRules.generic,scores=[...baseline];
  const goals=[profile?.goals,profile?.ideas,profile?.needs].filter((v):v is string=>!!v?.trim());
  const interests=[profile?.interests,profile?.focus].filter((v):v is string=>!!v?.trim());
  const matches=(fields:string[])=>estimationRules.concepts.some(concept=>hasSignal(fields,concept)&&hasSignal(sources,concept));
  if(goals.length)scores[0]=matches(goals)?4:2;
  if(interests.length)scores[5]=matches(interests)?4:2;
  const f=estimationRules.features;
  if(hasSignal(sources,f.practice)||hasSignal(sources,f.feedback))scores[1]=4;
  if(hasSignal(sources,f.outputs))scores[2]=4;
  if(hasSignal(sources,f.long_commitment))scores[4]=Math.min(scores[4],2);else if(hasSignal(sources,f.short_commitment))scores[4]=4;
  if(type?.id!=='qualification')scores[3]=Math.min(scores[3],3);
  const localDimensions:DirectionDimension[]=DIMENSION_IDS.map((id,index)=>({id,score:scores[index],basis:'estimate',reason:`人工${type?.label??'通用'}类型基准初评；${id==='goal'&&goals.length||id==='interest'&&interests.length?'结合所填方向与文字信号进行关联估计':'未核实具体收益与个人适用情况'}，仅供安排优先级参考。`,evidence:[]}));
  const aiDimensions=aiRating?.dimensions.filter(d=>d.score!==null&&dimensionBasis(d)==='evidence'&&d.evidence.some(e=>!!e.excerpt.trim()))??[];
  if(aiRating?.method==='ai'&&aiDimensions.length===6)return aiRating;
  const dimensions=localDimensions.map(d=>{const ai=aiDimensions.find(item=>item.id===d.id);return ai?{...ai,basis:'evidence' as const}:d;});
  const hasAdvancement=hasSignal([...goals,...interests],['升学','保研','推免','研究生招生','夏令营','留学','海外交流','交换生']);
  const result:DirectionRating={version:'direction-score-v1',method:aiDimensions.length?'hybrid':'estimate',status:'partial',dimensions,total:null,range:{min:0,max:0},coverage:100,eligibility:aiRating?.eligibility??{status:'unknown',reason:'初评不核实报名资格，请按原公告核对。',evidence:[]},advancement:aiRating?.advancement??{status:hasAdvancement?'pending':'not_applicable',reason:'人工类型基准不代表官方认可或升学加分。',source_url:null,policy_id:null},warnings:[...new Set([...(aiRating?.warnings??[]),'人工起始基准，非真实历史均值；文字信号仅作预估，不代表已核实事实。'])],evaluated_at:aiRating?.evaluated_at??null,...(aiRating?{ai_status:aiRating.ai_status??aiRating.status}:{})};
  result.range=weightedDirectionScore(result,profile?.evaluation?.priority,profile?.evaluation?.weights).range;
  return result;
}
export function groupDirectionItems<T extends {key:string;source_url:string}>(items:T[],snapshot:ProfileSnapshot,priority:DirectionPriority='balanced',custom:DirectionWeights|undefined=snapshot.profile?.evaluation?.weights):{complete:T[];pending:T[]}{
  const complete:{item:T;score:number;index:number}[]=[],pending:T[]=[];
  items.forEach((item,index)=>{const m=selectMatch(snapshot,item.key,item.source_url),owned=item.key.startsWith('imported:');if((!owned&&m?.status!=='related')||m?.status==='excluded'||m?.rating?.eligibility.status==='ineligible')return;const rating=m?.rating||owned?basicRating(snapshot.profile,{title:(item as {title?:string}).title??m?.title??''},m?.rating):undefined;const score=rating?recommendationScore(rating,priority,custom):null;if(score===null)pending.push(item);else complete.push({item,score,index});});
  complete.sort((a,b)=>b.score-a.score||a.index-b.index);return {complete:complete.map(v=>v.item),pending};
}
