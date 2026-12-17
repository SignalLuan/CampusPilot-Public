import assert from 'node:assert/strict';
import test from 'node:test';
import {registerHooks,createRequire} from 'node:module';
import {readFileSync,existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
import {mainNavigation} from '../lib/navigation.ts';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({resolve(specifier,context,nextResolve){if(specifier==='next/link')specifier='next/link.js';const base=specifier.startsWith('@/')?new URL(`../${specifier.slice(2)}`,import.meta.url):specifier.startsWith('.')&&context.parentURL?.endsWith('.tsx')?new URL(specifier,context.parentURL):null;if(base)for(const ext of ['.ts','.tsx']){const candidate=new URL(`${base.href}${ext}`);if(existsSync(candidate))return nextResolve(candidate.href,context);}return nextResolve(specifier,context);},load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});
const pending={id:'r1',name:'申请中的公众号',url:'',note:'',status:'pending' as const,source_id:null,candidate:null,message:'等待核验',created_at:'2026-11-28T10:00:00Z'};

test('recommendation notice offers more sources while existing public articles still match',async()=>{
  const mod=await import('../components/recommendation-source-notice.tsx').catch(()=>null);
  assert.ok(mod,'source selection notice implemented');
  const html=renderToStaticMarkup(createElement(mod.RecommendationSourceNotice));
  assert.match(html,/现有公开文章会照常匹配/);assert.match(html,/href="\/following"/);
  assert.doesNotMatch(html,/补充更具体的兴趣|暂未找到明确相关/);
});
test('main navigation exposes personal source following',()=>{assert.ok(mainNavigation.some(item=>String(item.href)==='/following'&&String(item.label)==='我的关注'));});
test('pending requests never imply collection and only mapped candidates expose confirmation',async()=>{
  const mod=await import('../components/following-view.tsx').catch(()=>null);assert.ok(mod,'following views implemented');
  const pendingHtml=renderToStaticMarkup(createElement(mod.SourceRequestCard,{item:pending,busy:false,onConfirm:()=>{}}));
  assert.match(pendingHtml,/尚未开始采集/);assert.doesNotMatch(pendingHtml,/确认并关注/);
  const candidate={id:'campus_news',name:'已核验校园公告',url:'https://www.sysu.edu.cn/',kind:'website' as const,status:'available' as const,note:'共享来源'};
  const mapped=renderToStaticMarkup(createElement(mod.SourceRequestCard,{item:{...pending,status:'awaiting_confirmation',candidate,source_id:'campus_news'},busy:false,onConfirm:()=>{}}));
  assert.match(mapped,/已核验校园公告/);assert.match(mapped,/https:\/\/www.sysu.edu.cn\//);assert.match(mapped,/确认并关注/);
});
test('member and anonymous source review boundaries never render administrator content',async()=>{
  const mod=await import('../components/following-view.tsx').catch(()=>null);assert.ok(mod,'following views implemented');
  for(const session of [null,{mode:'accounts' as const,user:null},{mode:'accounts' as const,user:{id:'u1',username:'同学',role:'member' as const}}]){
    const html=renderToStaticMarkup(createElement(mod.FollowingAccess,{session,loading:false,error:null,review:true,children:'PRIVATE_ADMIN_REQUESTS'}));assert.doesNotMatch(html,/PRIVATE_ADMIN_REQUESTS/);
  }
  const html=renderToStaticMarkup(createElement(mod.FollowingAccess,{session:{mode:'accounts',user:{id:'u1',username:'管理员',role:'admin'}},loading:false,error:null,review:true,children:'ADMIN_ALLOWED'}));assert.match(html,/ADMIN_ALLOWED/);
});
test('confirmation click sends the exact source displayed on that request card',async()=>{
  const {SourceRequestCard}=await import('../components/following-view.tsx');
  const candidate={id:'visible_source',name:'用户看到的来源',url:'https://www.sysu.edu.cn/',kind:'website' as const,status:'available' as const,note:''};
  let submitted:unknown[]=[];
  const tree=SourceRequestCard({item:{...pending,status:'awaiting_confirmation',source_id:'visible_source',candidate},busy:false,onConfirm:(...args:unknown[])=>{submitted=args;}});
  function clickConfirmation(node:unknown):boolean{
    if(!node||typeof node!=='object')return false;
    if(Array.isArray(node))return node.some(clickConfirmation);
    const element=node as {type?:unknown;props?:{children?:unknown;onClick?:()=>void}};
    if(element.type==='button'&&element.props?.onClick){element.props.onClick();return true;}
    return clickConfirmation(element.props?.children);
  }
  assert.equal(clickConfirmation(tree),true);assert.deepEqual(submitted,['r1','visible_source']);
});
test('searching directory keeps hidden selections and submits every selected source',async()=>{
  const mod=await import('../components/following-view.tsx');assert.equal(typeof mod.SourceDirectoryFields,'function');
  const sources=[{id:'a',name:'Alpha网站',url:'https://www.sysu.edu.cn/',kind:'website' as const,status:'available' as const,note:''},{id:'b',name:'Beta公众号',url:'https://mp.weixin.qq.com/s/b',kind:'wechat' as const,status:'available' as const,note:''}];
  let selected=['b'],query='',saved:string[]=[];
  const render=()=>mod.SourceDirectoryFields({sources,selected,query,busy:false,onQuery:value=>{query=value;},onSelected:ids=>{selected=ids;},onSave:ids=>{saved=ids;}});
  function nodes(tree:unknown):{type:unknown;props:Record<string,unknown>}[]{if(!tree||typeof tree!=='object')return [];if(Array.isArray(tree))return tree.flatMap(nodes);const element=tree as {type:unknown;props:Record<string,unknown>};return [element,...nodes(element.props?.children)];}
  const search=nodes(render()).find(n=>n.type==='input'&&n.props.type==='search')!;(search.props.onChange as Function)({target:{value:'alpha'}});
  const filtered=render();assert.equal(nodes(filtered).filter(n=>n.type==='input'&&n.props.type==='checkbox').length,1);
  const checkbox=nodes(filtered).find(n=>n.type==='input'&&n.props.type==='checkbox')!;(checkbox.props.onChange as Function)({target:{checked:true}});
  const form=nodes(render()).find(n=>n.type==='form')!;(form.props.onSubmit as Function)({preventDefault(){}});assert.deepEqual(saved,['b','a']);
  query='missing';const html=renderToStaticMarkup(render());assert.match(html,/没有匹配的来源/);assert.match(html,/清除搜索/);
});
test('verification progress and terminal recheck remain separate from collection state',async()=>{
  const {SourceRequestCard}=await import('../components/following-view.tsx');
  const queued=renderToStaticMarkup(createElement(SourceRequestCard,{item:{...pending,verification:{state:'queued',checked_at:null,message:'即将检查公开链接',evidence:[],attempts:0},collection_state:'not_started'},busy:false,onConfirm:()=>{}}));
  assert.match(queued,/等待开始核验/);assert.match(queued,/尚未开始采集/);assert.doesNotMatch(queued,/重新核验/);
  const terminal=renderToStaticMarkup(createElement(SourceRequestCard,{item:{...pending,verification:{state:'needs_review',checked_at:'2026-11-28',message:'请人工核对',evidence:[{url:'https://www.sysu.edu.cn/',title:'公开页面'}],attempts:1},collection_state:'shared'},busy:false,onConfirm:()=>{},onRecheck:()=>{}}));
  assert.match(terminal,/复用共享采集/);assert.match(terminal,/href="https:\/\/www.sysu.edu.cn\/"/);assert.match(terminal,/重新核验/);assert.doesNotMatch(terminal,/尚未开始采集/);
});

test('administrator can approve a readable new source directly on its request card',async()=>{
  const {SourceRequestCard}=await import('../components/following-view.tsx');
  const item={...pending,registration_ready:true};let approved='';
  const props={item,busy:false,onConfirm:()=>{}};
  assert.doesNotMatch(renderToStaticMarkup(createElement(SourceRequestCard,props)),/同意接入/);
  const tree=SourceRequestCard({...props,onApprove:(id:string)=>{approved=id;}});
  assert.match(renderToStaticMarkup(tree),/同意接入/);
  function click(node:unknown):boolean{if(!node||typeof node!=='object')return false;if(Array.isArray(node))return node.some(click);const e=node as {type?:unknown;props?:{children?:unknown;onClick?:()=>void}};if(e.type==='button'&&e.props?.children==='同意接入'){e.props.onClick?.();return true;}return click(e.props?.children);}
  assert.ok(click(tree));assert.equal(approved,'r1');
  const collected=renderToStaticMarkup(createElement(SourceRequestCard,{...props,item:{...item,collection_state:'collected'}}));
  assert.match(collected,/已采集文章/);assert.doesNotMatch(collected,/尚未开始采集/);
});

test('following has two named sub-blocks and a single required article link field',async()=>{
  const mod=await import('../components/following-view.tsx');
  assert.equal(typeof mod.FollowingSections,'function');assert.equal(typeof mod.SourceApplicationForm,'function');
  const nav=renderToStaticMarkup(createElement(mod.FollowingSections,{section:'requests',onChange:()=>{}}));
  assert.match(nav,/可关注来源/);assert.match(nav,/添加公众号/);
  const html=renderToStaticMarkup(createElement(mod.SourceApplicationForm,{busy:false,onSubmit:()=>{}}));
  assert.match(html,/公众号文章链接/);assert.doesNotMatch(html,/公众号名称/);assert.equal((html.match(/required=""/g)||[]).length,1);
  assert.doesNotMatch(html,/name="name"|name="url"/);
});

test('matching evidence shared by focus and interests is shown once with both labels',async()=>{
  const {MatchExplanation}=await import('../components/personal-match.tsx');
  const reason={field:'focus' as const,label:'关注点',profile_excerpt:'志愿服务',word:'志愿服务',location:'title' as const,excerpt:'志愿者招募 | 图书馆志愿服务'};
  const match={key:'collected:'+ 'a'.repeat(32),title:'志愿者招募',primary_category:'志愿服务' as const,url:'https://mp.weixin.qq.com/s/synthetic',href:'/updates/'+'a'.repeat(32),fingerprint:'b'.repeat(64),status:'related' as const,reasons:[reason,{...reason,field:'interests' as const,label:'兴趣爱好'}],excluded:[],unrecognized:[]};
  const html=renderToStaticMarkup(createElement(MatchExplanation,{match}));
  assert.equal((html.match(/<blockquote>/g)||[]).length,1);
  assert.match(html,/关注点/);assert.match(html,/兴趣爱好/);
});
