// Public page reader. Fresh task-owned profile; no user Chrome, cookies or CAPTCHA solving.
import {spawn} from 'node:child_process';
import {mkdir} from 'node:fs/promises';
import path from 'node:path';
import net from 'node:net';
import {fileURLToPath} from 'node:url';
import {allowRequest,sameArticle,successfulDocument} from './wechat-reader-policy.mjs';

const args=process.argv.slice(2),url=args[args.indexOf('--url')+1],exe=args[args.indexOf('--chrome')+1];
const project=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const profile=path.resolve(args[args.indexOf('--profile')+1]??'');
let chrome,ws,closeBrowser,documentResponse,verificationRequired=false,seq=0;const pending=new Map();
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const output=value=>process.stdout.write(JSON.stringify(value));
try{
  const target=new URL(url);
  if(path.dirname(profile)!==path.join(project,'runtime_data/collector/wechat-browser-profiles')||!/^[a-f0-9]{32}$/.test(path.basename(profile)))throw Error('browser_unavailable');
  if(target.protocol!=='https:'||target.hostname!=='mp.weixin.qq.com'||target.username||target.password||target.port)throw Error('browser_unavailable');
  await mkdir(profile,{recursive:true});
  const port=await new Promise((resolve,reject)=>{const server=net.createServer();server.on('error',reject);server.listen(0,'127.0.0.1',()=>{const port=server.address().port;server.close(()=>resolve(port));});});
  chrome=spawn(exe,['--headless=new','--remote-debugging-address=127.0.0.1','--remote-debugging-port='+port,'--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--disable-background-networking','--disable-extensions','about:blank'],{windowsHide:true,stdio:'ignore'});
  chrome.on('error',()=>{});
  let tabs;
  for(let i=0;i<50;i++){try{tabs=await(await fetch(`http://127.0.0.1:${port}/json/list`,{signal:AbortSignal.timeout(1000)})).json();break;}catch{await sleep(100);}}
  if(!tabs)throw Error('browser_unavailable');
  ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject;});
  const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;const timer=setTimeout(()=>{pending.delete(id);reject(Error('browser_unavailable'));},15000);pending.set(id,{resolve,reject,timer});ws.send(JSON.stringify({id,method,params}));});
  ws.onmessage=e=>{
    const event=JSON.parse(e.data);
    if(event.method==='Network.responseReceived'&&event.params.type==='Document'&&sameArticle(event.params.response.url,url))documentResponse=event.params.response;
    if(event.id){const p=pending.get(event.id);if(!p)return;clearTimeout(p.timer);pending.delete(event.id);event.error?p.reject(Error('browser_unavailable')):p.resolve(event.result);}
    if(event.method==='Fetch.requestPaused'){
      const request=event.params;
      if(request.resourceType==='Document'&&request.request.url.includes('appmsgcaptcha'))verificationRequired=true;
      const allowed=allowRequest(request.request.url,request.resourceType,request.request.method,url);
      void send(allowed?'Fetch.continueRequest':'Fetch.failRequest',allowed?{requestId:request.requestId}:{requestId:request.requestId,errorReason:'BlockedByClient'}).catch(()=>{});
    }
  };
  const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error('browser_unavailable');return r.result.value;};
  closeBrowser=()=>send('Browser.close');
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');
  await send('Network.setBlockedURLs',{urls:['http://*','file://*','ws://*','wss://*']});
  await send('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'}]});
  await send('Page.navigate',{url});
  let ready=false;
  for(let i=0;i<120;i++){
    if(verificationRequired)throw Error('wechat_verification_required');
    const state=await evaluate('({ready:document.readyState,url:location.href,body:document.body?.innerText??"",content:document.querySelector("#js_content")?.textContent?.trim()??"",images:document.querySelectorAll("#js_content img[data-src],#js_content img[src]").length,account:document.querySelector("#js_name")?.textContent?.trim()??"",title:document.querySelector("h1")?.textContent?.trim()??""})');
    if(state.url.includes('/captcha')||state.url.includes('appmsgcaptcha'))throw Error('wechat_verification_required');
    if(state.body.includes('请在微信客户端打开链接'))throw Error('wechat_client_required');
    if(state.ready==='complete'&&(state.content||state.images)&&state.account&&state.title){ready=true;break;}
    if(target.pathname==='/mp/profile_ext'&&state.body&&state.url.startsWith('https://mp.weixin.qq.com/mp/profile_ext')){ready=true;break;}
    await sleep(200);
  }
  if(!ready)throw Error('body_unavailable');
  if(!sameArticle(await evaluate('location.href'),url)||!successfulDocument(documentResponse,url))throw Error('body_unavailable');
  // Keep the article and visible provenance, without multi-megabyte WeChat app scripts.
  // This is explicitly a rendered article snapshot, never represented as raw network HTML.
  const html=await evaluate(`(()=>{
    const root=document.createElement('html'),body=document.createElement('body');root.append(body);
    for(const selector of ['h1','#js_name','#publish_time','#js_content']){
      const original=document.querySelector(selector);if(original)body.append(original.cloneNode(true));
    }
    if(!document.querySelector('#js_content'))body.append(document.body.cloneNode(true));
    root.querySelectorAll('script,style,noscript,template').forEach(node=>node.remove());
    root.querySelectorAll('*').forEach(node=>{for(const attribute of [...node.attributes]){
      if(attribute.name==='style'||attribute.name.startsWith('on'))node.removeAttribute(attribute.name);
    }});
    return root.outerHTML;
  })()`);
  if(Buffer.byteLength(html,'utf8')>2_000_000)throw Error('response_too_large');
  output({html});
  await send('Browser.close').catch(()=>{});
}catch(error){
  const allowed=['wechat_verification_required','wechat_client_required','body_unavailable','browser_unavailable','response_too_large'];
  output({error_code:allowed.includes(error.message)?error.message:'browser_unavailable'});process.exitCode=1;
}finally{
  if(closeBrowser&&ws?.readyState===1)await Promise.race([closeBrowser().catch(()=>{}),sleep(1500)]);
  if(ws)ws.close();
  for(const p of pending.values())clearTimeout(p.timer);
  if(chrome){chrome.kill();await Promise.race([new Promise(r=>chrome.once('exit',r)),sleep(1500)]);}
}
