import assert from 'node:assert/strict';
import test from 'node:test';
import {registerHooks,createRequire} from 'node:module';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {parseDirectionRating,defaultEvaluation,basicRating} from '../lib/direction-scoring.ts';
import {emptyProfile,type ProfileSnapshot} from '../lib/profile-client.ts';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({resolve(specifier,context,nextResolve){if(specifier==='next/link')specifier='next/link.js';if(specifier==='next/navigation')specifier='next/navigation.js';const base=specifier.startsWith('@/')?new URL(`../${specifier.slice(2)}`,import.meta.url):specifier.startsWith('.')&&context.parentURL?.endsWith('.tsx')?new URL(specifier,context.parentURL):null;if(base)for(const ext of ['.ts','.tsx']){const candidate=new URL(`${base.href}${ext}`);if(existsSync(candidate))return nextResolve(candidate.href,context);}return nextResolve(specifier,context);},load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});
const partial={version:'direction-score-v1',method:'ai',status:'partial',dimensions:['goal','growth','output','recognition','efficiency','interest'].map((id,i)=>({id,score:i===0?5:null,reason:'需要核对投入成本',evidence:i===0?[{location:'body',excerpt:'<script>原文</script>'}]:[]})),total:null,range:{min:25,max:100},coverage:25,eligibility:{status:'unknown',reason:'缺少年级条件',evidence:[]},advancement:{status:'pending',reason:'暂无适用官方政策',source_url:null,policy_id:null},warnings:['参与资格待核对'],evaluated_at:null};
test('compact ratings display only a five-point score or pending, without explanations or charts',async()=>{
  const {DirectionRatingView}=await import('../components/direction-rating.tsx');
  const html=renderToStaticMarkup(createElement(DirectionRatingView,{rating:parseDirectionRating(partial),compact:true}));
  assert.equal(html.replace(/<[^>]+>/g,''),'推荐评分 5.0 / 5置信度低');
  assert.doesNotMatch(html,/<svg|<details|<p>|覆盖率|区间|资格|依据/);
  const weights={goal:0,growth:0,output:0,recognition:0,efficiency:0,interest:100};
  const pending=renderToStaticMarkup(createElement(DirectionRatingView,{rating:parseDirectionRating(partial),compact:true,weights}));
  assert.equal(pending.replace(/<[^>]+>/g,''),'暂未评分置信度低');
});
test('manual radar shows all six hollow nodes, dashed edges and a faint estimate polygon',async()=>{
  const {DirectionRatingView}=await import('../components/direction-rating.tsx');
  const html=renderToStaticMarkup(createElement(DirectionRatingView,{rating:basicRating(null,{title:'Python工作坊'})}));
  assert.equal((html.match(/class="direction-radar-node is-estimate"/g)||[]).length,6);
  assert.equal((html.match(/class="direction-radar-segment is-estimate"/g)||[]).length,6);
  assert.match(html,/class="direction-radar-area is-estimate"/);assert.match(html,/空心虚线/);assert.match(html,/类型初评/);
  assert.doesNotMatch(html,/评价已完成|评价由 AI|<details[^>]*open/);
  const mixed=renderToStaticMarkup(createElement(DirectionRatingView,{rating:basicRating(null,{title:'讲座'},parseDirectionRating(partial))}));
  assert.equal((mixed.match(/class="direction-radar-node"/g)||[]).length,1);
  assert.equal((mixed.match(/class="direction-radar-node is-estimate"/g)||[]).length,5);
  assert.equal((mixed.match(/class="direction-radar-segment is-estimate"/g)||[]).length,6);
});
test('public cards and details without a provider use the same title-only generic initial rating',async()=>{
  const {BatchedStudentArticles,withPersonalRatings}=await import('../components/batched-student-articles.tsx');
  const {PersonalMatch}=await import('../components/personal-match.tsx');
  const title='Python工作坊',item={key:'a',title,href:'/updates/a',primary_category:'科研升学' as const};
  const cards=renderToStaticMarkup(createElement(BatchedStudentArticles,{items:[item]}));
  const detail=renderToStaticMarkup(createElement(PersonalMatch,{articleKey:'a',sourceUrl:'https://example.edu.cn/a',title,category:item.primary_category,sourceText:'连续三个月全职'}));
  assert.match(cards,/推荐评分 3.1 \/ 5/);assert.match(cards,/初评/);
  assert.match(detail,/参考评分 3.1 \/ 5/);assert.match(detail,/类型初评/);
  const fallback=withPersonalRatings([item],null)[0].rating!;
  assert.deepEqual(fallback.dimensions.map(d=>d.score),[3,4,3,1,3,3]);
});
test('detail renders five hexagonal rings, six accessible axes, known nodes and closed evidence after the chart',async()=>{
  const {DirectionRatingView}=await import('../components/direction-rating.tsx');
  const html=renderToStaticMarkup(createElement(DirectionRatingView,{rating:parseDirectionRating(partial)}));
  assert.match(html,/参考评分 5.0 \/ 5/);assert.match(html,/已评分 1 \/ 6/);
  assert.equal((html.match(/class="direction-radar-ring"/g)||[]).length,5);
  assert.equal((html.match(/class="direction-radar-axis(?: is-unknown)?"/g)||[]).length,6);
  assert.equal((html.match(/class="direction-radar-node"/g)||[]).length,1);
  assert.doesNotMatch(html,/direction-radar-area|direction-radar-segment|<details[^>]*open/);
  assert.match(html,/<svg[^>]*role="img"[^>]*aria-labelledby/);assert.match(html,/<title[^>]*>六维推荐雷达图/);assert.match(html,/<desc[^>]*>[\s\S]*能力成长：未知/);
  assert.ok(html.indexOf('</svg>')<html.indexOf('<details'));
  assert.match(html,/&lt;script&gt;原文&lt;\/script&gt;/);assert.match(html,/暂无适用官方政策/);
  assert.doesNotMatch(html,/<script>|覆盖率|分数区间/);
});
test('radar leaves unknown gaps, connects adjacent known nodes only and closes a complete polygon',async()=>{
  const {DirectionRatingView}=await import('../components/direction-rating.tsx');
  function render(scores:(number|null)[]){return renderToStaticMarkup(createElement(DirectionRatingView,{rating:parseDirectionRating({...partial,dimensions:partial.dimensions.map((d,i)=>({...d,score:scores[i],evidence:scores[i]===null?[]:[{location:'body',excerpt:'原文'}]}))})}));}
  const none=render([null,null,null,null,null,null]);
  assert.match(none,/等待评分/);assert.equal((none.match(/class="direction-radar-ring"/g)||[]).length,5);assert.doesNotMatch(none,/direction-radar-node|direction-radar-area|direction-radar-segment/);
  const mixed=render([5,3,null,2,null,0]);
  assert.equal((mixed.match(/class="direction-radar-node"/g)||[]).length,4);assert.equal((mixed.match(/class="direction-radar-segment"/g)||[]).length,2);assert.doesNotMatch(mixed,/direction-radar-area/);assert.match(mixed,/兴趣契合：1 \/ 5/);
  const complete=render([5,4,3,2,1,5]);assert.equal((complete.match(/class="direction-radar-area"/g)||[]).length,1);
});
test('personal match presentation puts rating first, collapses lexical reasons and keeps cards score-only',async()=>{
  const mod=await import('../components/personal-match.tsx');assert.equal(typeof mod.PersonalMatchContent,'function');
  const reason={field:'focus' as const,label:'关注点',profile_excerpt:'科研',word:'科研',location:'body' as const,excerpt:'科研活动原文'};
  const match={key:'a',title:'科研活动',primary_category:'科研升学' as const,url:'https://example.edu.cn/a',href:'/updates/a',fingerprint:'f',status:'related' as const,reasons:[reason],excluded:[],unrecognized:[],rating:parseDirectionRating(partial)};
  const compact=renderToStaticMarkup(createElement(mod.PersonalMatchContent,{match,compact:true,evaluation:defaultEvaluation()}));
  assert.equal(compact.replace(/<[^>]+>/g,''),'推荐评分 5.0 / 5置信度低');
  const pending=renderToStaticMarkup(createElement(mod.PersonalMatchContent,{match:{...match,rating:undefined},compact:true}));assert.equal(pending.replace(/<[^>]+>/g,''),'暂未评分');
  const detail=renderToStaticMarkup(createElement(mod.PersonalMatchContent,{match}));assert.ok(detail.indexOf('<svg')<detail.indexOf('科研活动原文'));assert.doesNotMatch(detail,/<details[^>]*open/);assert.match(detail,/关联依据/);
});
test('student cards preserve article navigation and category and show pending when profile weights exclude known scores',async()=>{
  const {StudentArticles}=await import('../components/student-articles.tsx');
  const base={key:'a',title:'活动标题',href:'/updates/a',primary_category:'科研升学' as const};
  const weights={goal:0,growth:0,output:0,recognition:0,efficiency:0,interest:100};
  const html=renderToStaticMarkup(createElement(StudentArticles,{items:[base,{...base,key:'b',rating:parseDirectionRating(partial),ratingWeights:weights},{...base,key:'c',rating:parseDirectionRating(partial)}]}));
  assert.equal((html.match(/暂未评分/g)||[]).length,1);assert.equal((html.match(/推荐评分 5.0 \/ 5/g)||[]).length,1);assert.match(html,/初评/);
  assert.match(html,/<a href="\/updates\/a">活动标题<\/a>/);assert.match(html,/科研升学/);assert.doesNotMatch(html,/<svg|<details|需要核对|覆盖率|区间/);
});
test('discovery cards supplement ratings from canonical personal matches while preserving injected home preferences',async()=>{
  const mod=await import('../components/batched-student-articles.tsx');assert.equal(typeof mod.withPersonalRatings,'function');
  const {StudentArticles}=await import('../components/student-articles.tsx');
  const known=parseDirectionRating({...partial,dimensions:partial.dimensions.map((d,i)=>({...d,score:i===0?5:i===1?3:null,evidence:i<2?[{location:'body',excerpt:'活动原文'}]:[]}))});
  const custom={goal:100,growth:0,output:0,recognition:0,efficiency:0,interest:0};
  const base={key:'reference:a',title:'活动标题',href:'/opportunities/a',source_url:'https://example.edu.cn/a#section',primary_category:'科研升学' as const};
  const match={key:'collected:alias',title:'活动标题',primary_category:'科研升学' as const,url:'https://example.edu.cn/a',href:'/updates/'+'a'.repeat(32),fingerprint:'f',status:'related' as const,reasons:[],excluded:[],unrecognized:[],rating:known};
  const snapshot:ProfileSnapshot={profile:{...emptyProfile(),evaluation:{...defaultEvaluation(),priority:'balanced',weights:custom}},version:'v1',matches:[match],last_scan:null,error:null};
  const supplemented=mod.withPersonalRatings([base,{...base,key:'missing',source_url:'https://example.edu.cn/missing'}],snapshot);
  const html=renderToStaticMarkup(createElement(StudentArticles,{items:supplemented}));assert.match(html,/推荐评分 5.0 \/ 5/);assert.equal((html.match(/暂未评分/g)||[]).length,0);assert.match(html,/初评/);
  const home=mod.withPersonalRatings([{...base,rating:known,ratingPriority:'growth' as const,ratingWeights:custom}],snapshot);
  const homeHtml=renderToStaticMarkup(createElement(StudentArticles,{items:home}));assert.match(homeHtml,/推荐评分 2.9 \/ 5/);
  const blocked=mod.withPersonalRatings([{...base,rating:known}],{...snapshot,matches:[match,{...match,key:'blocked-alias',status:'excluded'}]});
  const blockedHtml=renderToStaticMarkup(createElement(StudentArticles,{items:blocked}));assert.match(blockedHtml,/初评/);assert.doesNotMatch(blockedHtml,/推荐评分 5.0/);
  const staticHtml=renderToStaticMarkup(createElement(mod.BatchedStudentArticles,{items:[base]}));assert.match(staticHtml,/初评/);
});
test('optional academic fields and sorting presets edit only explicit values and retain custom weights',async()=>{
  const mod=await import('../components/direction-rating.tsx').catch(()=>null);assert.ok(mod,'preferences view implemented');
  let saved=defaultEvaluation();const evaluation={...defaultEvaluation(),ai_consent:true,weights:{goal:25,growth:25,output:15,recognition:15,efficiency:10,interest:10}};
  const tree=mod.DirectionPreferenceFields({value:evaluation,onChange:value=>{saved=value;}});
  function nodes(tree:unknown):{type:unknown;props:Record<string,unknown>}[]{if(!tree||typeof tree!=='object')return [];if(Array.isArray(tree))return tree.flatMap(nodes);const e=tree as {type:unknown;props:Record<string,unknown>};return [e,...nodes(e.props?.children)];}
  const fields=nodes(tree);assert.equal(fields.filter(n=>n.type==='input'&&n.props.type!=='checkbox').length,6);
  const school=fields.find(n=>n.type==='input'&&n.props.name==='school')!;(school.props.onChange as Function)({target:{value:'某大学'}});assert.equal(saved.school,'某大学');assert.deepEqual(saved.weights,evaluation.weights);
  const preference=fields.find(n=>n.type==='select')!;(preference.props.onChange as Function)({target:{value:'growth'}});assert.equal(saved.priority,'growth');assert.equal(saved.ai_consent,true);assert.deepEqual(saved.weights,evaluation.weights);
  const html=renderToStaticMarkup(tree);assert.match(html,/每周可用时间/);assert.match(html,/学历层次/);assert.match(html,/毕业年份/);assert.doesNotMatch(html,/required=""/);
});

test('AI consent remains unchecked until explicitly edited and does not save on render',async()=>{
  const {DirectionPreferenceFields}=await import('../components/direction-rating.tsx');let changed=0,consent:unknown;
  const tree=DirectionPreferenceFields({value:defaultEvaluation(),onChange:value=>{changed++;consent=value.ai_consent;}});
  const html=renderToStaticMarkup(tree);
  assert.match(html,/同意将我的方向、可选参考资料和公开公告发送到 DeepSeek API，用于六维推荐评分/);
  assert.match(html,/未同意时仅进行本地关联/);assert.doesNotMatch(html,/checked=""/);assert.equal(changed,0);
  function find(node:unknown):{onChange:(event:unknown)=>void}|undefined{if(!node||typeof node!=='object')return;if(Array.isArray(node)){for(const n of node){const result=find(n);if(result)return result;}return;}const e=node as {type:unknown;props:Record<string,unknown>};if(e.type==='input'&&e.props.type==='checkbox')return e.props as {onChange:(event:unknown)=>void};return find(e.props?.children);}
  const checkbox=find(tree);assert.ok(checkbox);checkbox.onChange({target:{checked:true}});assert.equal(consent,true);assert.equal(changed,1);
});

test('profile exposes collapsible scoring criteria with default weights and concrete one three five anchors',async()=>{
  const mod=await import('../components/direction-rating.tsx');
  const html=renderToStaticMarkup(createElement(mod.DirectionPreferenceFields,{value:defaultEvaluation(),onChange:()=>{}}));
  assert.match(html,/<details[^>]*>[\s\S]*<summary>评分标准与权重<\/summary>/);
  assert.match(html,/目标契合[\s\S]*20%[\s\S]*直接服务/);
  assert.match(html,/能力成长[\s\S]*25%[\s\S]*实际任务[\s\S]*反馈/);
  assert.match(html,/成果产出[\s\S]*15%[\s\S]*展示[\s\S]*复用/);
  assert.match(html,/(?:奖项认可|认可与实用价值)[\s\S]*10%[\s\S]*院级[\s\S]*校级[\s\S]*省级[\s\S]*国家级/);
  assert.match(html,/时间效率[\s\S]*20%[\s\S]*全成本/);
  assert.match(html,/兴趣契合[\s\S]*10%[\s\S]*明确兴趣/);
  assert.equal((html.match(/<th scope="col">[12345] 分<\/th>/g)||[]).length,5);
  assert.match(html,/四种推荐模式/);assert.match(html,/置信度/);assert.match(html,/关键词仅定位/);
  assert.match(html,/信息不足时提供明确标注的预估分/);
  assert.match(html,/学校升学加分/);assert.match(html,/经校准的准确率/);
});

test('new scoring keeps unknown gaps and exposes confidence, missing data and facts',async()=>{
  const {DirectionRatingView}=await import('../components/direction-rating.tsx');
  const raw={...partial,rules_version:'direction-rules-v2',evaluated_at:'2026-12-02T00:00:00Z',facts:[{kind:'tasks',value:'完成练习',evidence:[{location:'body',excerpt:'<script>原文</script>'}]}],dimensions:partial.dimensions.map((d,i)=>({...d,assessment:i===0?'scored':'unknown',confidence:i===0?'medium':'low',missing:i===0?[]:['通勤或个人资料待补充']}))};
  const html=renderToStaticMarkup(createElement(DirectionRatingView,{rating:parseDirectionRating(raw)}));
  assert.match(html,/推荐评分/);assert.doesNotMatch(html,/参考区间/);assert.match(html,/置信度：低/);assert.match(html,/待补充：通勤/);
  assert.match(html,/提取的活动事实与来源/);assert.match(html,/完成练习/);assert.match(html,/&lt;script&gt;原文&lt;\/script&gt;/);
  assert.equal((html.match(/class="direction-radar-node(?: is-estimate)?"/g)||[]).length,6);assert.match(html,/is-estimate/);
});

test('explicitly inapplicable awards do not turn a complete recommendation into unknown',async()=>{
  const {DirectionRatingView}=await import('../components/direction-rating.tsx');
  const value={...partial,rules_version:'direction-rules-v2',status:'complete',total:80,range:{min:80,max:80},coverage:100,eligibility:{...partial.eligibility,status:'eligible'},dimensions:partial.dimensions.map(d=>({...d,score:d.id==='recognition'?null:4,assessment:d.id==='recognition'?'not_applicable':'scored',confidence:'medium',missing:[],evidence:[{location:'body',excerpt:'本活动不设奖项。'}]}))};
  const html=renderToStaticMarkup(createElement(DirectionRatingView,{rating:parseDirectionRating(value)}));
  assert.match(html,/推荐评分 3.7 \/ 5/);assert.match(html,/预估/);assert.doesNotMatch(html,/参考区间/);
});

test('highest score moves to first page before pagination',async()=>{
  const {BatchedStudentArticles}=await import('../components/batched-student-articles.tsx');
  const items=Array.from({length:6},(_,i)=>({key:String(i),title:i===5?'大学英语四、六级报名通知':'音乐讲座 '+i,href:'/opportunities/test_'+i,primary_category:'科研升学' as const}));
  const html=renderToStaticMarkup(createElement(BatchedStudentArticles,{items,size:5}));
  assert.match(html,/大学英语四、六级报名通知/);
  assert.ok(html.indexOf('大学英语四、六级报名通知')<html.indexOf('音乐讲座 0'));
  assert.equal((html.match(/class="student-article"/g)||[]).length,5);
});
