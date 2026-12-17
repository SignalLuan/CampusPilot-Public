import assert from 'node:assert/strict';
import test from 'node:test';
import {parseConversation,parseTurn} from '../lib/assistant-client.ts';
import {createAssistantProxy} from '../lib/assistant-proxy.ts';

const chat='a'.repeat(32),imageId='b'.repeat(32);
const image={id:imageId,name:'图.png',content_type:'image/png',width:2,height:3,byte_size:12,href:`/api/assistant/conversations/${chat}/images/${imageId}`};
const turn={id:'c'.repeat(32),text:'看看图片',status:'finished',reason:null,profile_dependent:false,sources:[],created_at:'today',answer:null,images:[image],thinking:true};
const origin='http://127.0.0.1:3000';
function request(path:string,method='GET',body?:unknown,extra:Record<string,string>={}){return new Request(origin+'/api/assistant/'+path,{method,headers:{host:'127.0.0.1:3000',origin,cookie:'campuspilot_session=synthetic; other=private',...(body===undefined?{}:{'content-type':'application/json'}),...extra},...(body===undefined?{}:{body:JSON.stringify(body)})});}
test('turn parser retains validated private images and thinking with legacy defaults',()=>{
  const parsed=parseTurn(turn) as typeof turn;
  assert.deepEqual(parsed.images,[image]);assert.equal(parsed.thinking,true);
  const legacy=parseTurn({...turn,images:undefined,thinking:undefined}) as typeof turn;
  assert.deepEqual(legacy.images,[]);assert.equal(legacy.thinking,false);
  assert.throws(()=>parseTurn({...turn,thinking:'true'}));
  for(const bad of [{...image,href:'https://evil.test/x'},{...image,href:`/api/assistant/conversations/${chat}/images/${'d'.repeat(32)}`},{...image,content_type:'image/svg+xml'},{...image,byte_size:4*1024*1024+1},{...image,width:0},{...image,width:24000001},{...image,data_url:'data:image/png;base64,AAAA'}])assert.throws(()=>parseTurn({...turn,images:[bad]}));
});
test('conversation parser rejects an image href belonging to another conversation',()=>{
  assert.throws(()=>parseConversation({id:'d'.repeat(32),title:'Chat',notice_ids:[],use_profile:false,revision:1,updated_at:'today',turns:[turn]}));
});
test('message proxy carries image data and thinking only on the enlarged message paths',async()=>{
  let calls=0;const data='data:image/png;base64,'+'AAAA'.repeat(6000);
  const proxy=createAssistantProxy('http://127.0.0.1:8000',async(_url,init)=>{calls++;const body=JSON.parse(String(init?.body));assert.deepEqual(body.images,[{name:'图.png',data_url:data}]);assert.equal(body.thinking,true);return Response.json(turn);},origin);
  const path=`conversations/${chat}/messages`,body={text:'看看',request_id:'e'.repeat(32),expected_revision:1,images:[{name:'图.png',data_url:data}],thinking:true};
  assert.equal((await proxy(request(path,'POST',body),path.split('/'))).status,200);
  for(const invalid of [{...body,thinking:'yes'},{...body,images:[{name:'x.svg',data_url:'data:image/svg+xml;base64,AAAA'}]},{...body,images:[{name:'x.png',data_url:'https://evil.test/x'}]},{...body,images:Array(4).fill(body.images[0])},{...body,intent:'plan'}])assert.equal((await proxy(request(path,'POST',invalid),path.split('/'))).status,422);
  assert.equal((await proxy(request('conversations','POST',{notice_ids:[],padding:data}),['conversations'])).status,413);
  assert.equal(calls,1);
});
test('binary image proxy validates path, origin, cookie and forwards only private bounded raster bytes',async()=>{
  let calls=0;const path=`conversations/${chat}/images/${imageId}`;
  const proxy=createAssistantProxy('http://127.0.0.1:8000',async(url,init)=>{calls++;assert.equal(new URL(String(url)).pathname,'/api/v1/assistant/'+path);assert.equal(new Headers(init?.headers).get('cookie'),'campuspilot_session=synthetic');return new Response(new Uint8Array([1,2,3]),{headers:{'content-type':'image/png','set-cookie':'bad=secret','x-private-upstream':'hidden','content-disposition':'attachment; filename=evil'}});},origin);
  const response=await proxy(request(path),path.split('/'));assert.equal(response.status,200);assert.deepEqual([...new Uint8Array(await response.arrayBuffer())],[1,2,3]);assert.equal(response.headers.get('cache-control'),'no-store');assert.equal(response.headers.get('x-content-type-options'),'nosniff');assert.equal(response.headers.get('content-type'),'image/png');assert.equal(response.headers.get('content-disposition'),'inline');assert.equal(response.headers.get('set-cookie'),null);assert.equal(response.headers.get('x-private-upstream'),null);
  assert.equal((await proxy(request(path,'GET',undefined,{cookie:''}),path.split('/'))).status,401);
  assert.equal((await proxy(request(path,'GET',undefined,{origin:'https://evil.test'}),path.split('/'))).status,403);
  assert.equal((await proxy(request(path+'x'),(path+'x').split('/'))).status,404);assert.equal(calls,1);
});
test('binary image proxy rejects unsafe MIME, excessive declared or streamed sizes and raw upstream failures',async()=>{
  const path=`conversations/${chat}/images/${imageId}`;
  for(const headers of ([{'content-type':'image/svg+xml'},{'content-type':'image/png','content-length':String(4*1024*1024+1)}] as Record<string,string>[])){
    const proxy=createAssistantProxy('http://127.0.0.1:8000',async()=>new Response('private',{headers}),origin);assert.equal((await proxy(request(path),path.split('/'))).status,502);
  }
  const oversized=createAssistantProxy('http://127.0.0.1:8000',async()=>new Response(new Uint8Array(4*1024*1024+1),{headers:{'content-type':'image/webp'}}),origin);assert.equal((await oversized(request(path),path.split('/'))).status,502);
  const failed=createAssistantProxy('http://127.0.0.1:8000',async()=>new Response('upstream-secret',{status:404}),origin);const response=await failed(request(path),path.split('/'));assert.equal(response.status,404);assert.ok(!(await response.text()).includes('upstream-secret'));
});

test('picture draft reader validates type/count/size, preserves failed drafts and discards stale completions',async()=>{
  const helper=await import('../lib/assistant-images.ts').catch(()=>null);assert.ok(helper,'picture draft helper must exist');
  const file=new File(['synthetic'],'sample.png',{type:'image/png'}),data='data:image/png;base64,c3ludGhldGlj';
  assert.deepEqual(await helper.readImageFiles([file],[],()=>true,async()=>data),[{name:'sample.png',data_url:data}]);
  for(const files of [[new File(['x'],'x.svg',{type:'image/svg+xml'})],[new File([new Uint8Array(4*1024*1024+1)],'large.png',{type:'image/png'})],Array(4).fill(file)])await assert.rejects(()=>helper.readImageFiles(files,[],()=>true,async()=>data));
  let current=true,finish!:(value:string)=>void;const delayed=helper.readImageFiles([file],[],()=>current,()=>new Promise<string>(resolve=>{finish=resolve;}));current=false;finish(data);assert.equal(await delayed,null);
  const draft=[{name:'prior.png',data_url:data}];await assert.rejects(()=>helper.readImageFiles([file],draft,()=>true,async()=>{throw new Error('read failed');}));assert.equal(draft.length,1);
});
test('message payload supports image-only chat, plan guard and full retry identity',async()=>{
  const helper=await import('../lib/assistant-images.ts').catch(()=>null);assert.ok(helper,'picture payload helper must exist');
  const base={text:'',images:[{name:'picture.png',data_url:'data:image/png;base64,AAAA'}],thinking:true,intent:'chat' as const};
  const payload=helper.pictureMessage(base);assert.ok(payload.text.trim());assert.deepEqual(payload.images,base.images);assert.equal(payload.thinking,true);assert.throws(()=>helper.pictureMessage({...base,intent:'plan'}));
  assert.notEqual(helper.messageIdentity(base),helper.messageIdentity({...base,thinking:false}));assert.notEqual(helper.messageIdentity(base),helper.messageIdentity({...base,images:[{...base.images[0],data_url:'data:image/png;base64,AQAA'}]}));assert.notEqual(helper.messageIdentity(base),helper.messageIdentity({...base,images:[{...base.images[0],name:'other.png'}]}));
});
import {registerHooks,createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {createElement} from 'react';
import {renderToStaticMarkup} from 'react-dom/server';
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({load(url,context,nextLoad){if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};return nextLoad(url,context);}});
test('picture strip renders ordinary private images and accessible removable local previews',async()=>{
  const mod=await import('../components/assistant-pictures.tsx').catch(()=>null);assert.ok(mod,'picture component exists');
  const history=renderToStaticMarkup(createElement(mod.AssistantPictures,{images:[{name:image.name,src:image.href}]}));assert.match(history,/<img/);assert.match(history,/src="\/api\/assistant\/conversations\//);assert.ok(!history.includes('/_next/image'));assert.ok(!history.includes('移除图片'));
  let removed=-1;const draft=mod.AssistantPictures({images:[{name:'draft.png',src:'data:image/png;base64,AAAA'}],onRemove:(index:number)=>{removed=index;}});
  const html=renderToStaticMarkup(draft);assert.match(html,/aria-label="移除图片：draft.png"/);
  function click(node:unknown):boolean{if(!node||typeof node!=='object')return false;if(Array.isArray(node))return node.some(click);const item=node as {type?:unknown;props?:{children?:unknown;onClick?:()=>void}};if(item.type==='button'){item.props?.onClick?.();return true;}return click(item.props?.children);}assert.ok(click(draft));assert.equal(removed,0);
});

test('picture wire names reject control characters and metadata never silently accepts null images',async()=>{
  const {imageInputs}=await import('../lib/assistant-images.ts');
  assert.throws(()=>imageInputs([{name:'bad\n.png',data_url:'data:image/png;base64,AAAA'}]));
  assert.throws(()=>parseTurn({...turn,images:null}));
});
