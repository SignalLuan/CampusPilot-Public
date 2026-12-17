import test from 'node:test';
import assert from 'node:assert/strict';
import * as guide from '../lib/guide-demo.ts';

function media() {
  let plays=0,pauses=0,loads=0;
  const video={currentTime:7,autoplay:false,play:async()=>{plays++;},pause:()=>{pauses++;},load:()=>{loads++;}};
  return {video,get plays(){return plays;},get pauses(){return pauses;},get loads(){return loads;}};
}
const tick=()=>new Promise(resolve=>setImmediate(resolve));

test('guide player replaces iframe sizing with one local video and poster per feature',()=>{
  assert.equal(typeof guide.guideVideoAssets,'function','video assets must replace iframe URLs');
  assert.deepEqual(guide.guideVideoAssets('direction'),{src:'/guide-videos/direction.mp4',poster:'/guide-videos/direction.webp',mobileSrc:'/guide-videos/mobile-v2/direction.mp4',mobilePoster:'/guide-videos/mobile-v2/direction.webp'});
  assert.deepEqual(guide.guideVideoAssets('import'),{src:'/guide-videos/import.mp4',poster:'/guide-videos/import.webp',mobileSrc:'/guide-videos/mobile-v2/import.mp4',mobilePoster:'/guide-videos/mobile-v2/import.webp'});
});

test('only a visible player can autoplay, and hiding or disposal pauses it',async()=>{
  const m=media(),player=guide.createGuideVideoPlayer(m.video,()=>{});
  assert.equal(m.plays,0);
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  await tick();
  assert.equal(m.plays,1);assert.equal(player.snapshot().status,'playing');assert.equal(m.video.autoplay,true);
  player.environment({inView:false,pageVisible:true,reducedMotion:false});
  assert.equal(player.snapshot().status,'paused');assert.equal(m.video.autoplay,false);assert.ok(m.pauses>0);
  player.environment({inView:true,pageVisible:false,reducedMotion:false});
  assert.equal(m.plays,1);
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  await tick();assert.equal(m.plays,2);
  player.dispose();assert.equal(m.video.autoplay,false);const count=m.plays;
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  assert.equal(m.plays,count);
});

test('explicit pause survives visibility changes; reduced motion waits for deliberate play',async()=>{
  const m=media(),player=guide.createGuideVideoPlayer(m.video,()=>{});
  player.environment({inView:true,pageVisible:true,reducedMotion:true});
  assert.equal(m.plays,0);assert.equal(player.snapshot().status,'paused');
  player.play();await tick();assert.equal(m.plays,1);
  player.pause();
  player.environment({inView:false,pageVisible:true,reducedMotion:true});
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  assert.equal(m.plays,1);assert.equal(player.snapshot().status,'paused');
  player.replay();await tick();assert.equal(m.video.currentTime,0);assert.equal(m.plays,2);
  player.dispose();
});

test('autoplay rejection shows a recoverable play state and media failure requires retry',async()=>{
  const m=media();let reject=true;
  m.video.play=async()=>{if(reject)throw new Error('NotAllowedError');};
  const player=guide.createGuideVideoPlayer(m.video,()=>{});
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  await tick();assert.equal(player.snapshot().status,'blocked');assert.equal(m.video.autoplay,false);
  reject=false;player.play();await tick();assert.equal(player.snapshot().status,'playing');
  player.fail();assert.equal(player.snapshot().status,'error');
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  assert.equal(player.snapshot().status,'error');
  player.retry();await tick();assert.equal(m.loads,1);assert.equal(m.video.currentTime,0);assert.equal(player.snapshot().status,'playing');
  player.dispose();
});

test('a late play resolution cannot restart a hidden or disposed video',async()=>{
  const m=media();let finish=()=>{};
  m.video.play=()=>new Promise<void>(resolve=>{finish=resolve;});
  const player=guide.createGuideVideoPlayer(m.video,()=>{});
  player.environment({inView:true,pageVisible:true,reducedMotion:false});
  player.environment({inView:false,pageVisible:true,reducedMotion:false});
  const before=m.pauses;finish();await tick();
  assert.ok(m.pauses>before);assert.equal(player.snapshot().status,'paused');
  player.dispose();
});

// Render the real component with Next's compiler; no substitute player markup.
const {registerHooks,createRequire}=await import('node:module');
const {readFileSync,existsSync}=await import('node:fs');
const {fileURLToPath}=await import('node:url');
const {createElement}=await import('react');
const {renderToStaticMarkup}=await import('react-dom/server');
const {transformSync}=createRequire(import.meta.url)('next/dist/build/swc') as {transformSync:(source:string,options:Record<string,unknown>)=>{code:string}};
registerHooks({
  resolve(specifier,context,nextResolve){
    if(specifier.startsWith('@/')){
      const base=new URL(`../${specifier.slice(2)}`,import.meta.url);
      for(const ext of ['.ts','.tsx']){const candidate=new URL(`${base.href}${ext}`);if(existsSync(candidate))return nextResolve(candidate.href,context);}
    }
    return nextResolve(specifier,context);
  },
  load(url,context,nextLoad){
    if(url.endsWith('.tsx'))return {format:'module',shortCircuit:true,source:transformSync(readFileSync(fileURLToPath(url),'utf8'),{jsc:{parser:{syntax:'typescript',tsx:true},target:'es2022',transform:{react:{runtime:'automatic'}}},module:{type:'es6'}}).code};
    return nextLoad(url,context);
  },
});
const {GuideDemo}=await import('../components/guide-demo.tsx');
test('a welcome step renders one inline silent video and no duplicate feature navigation',()=>{
  const html=renderToStaticMarkup(createElement(GuideDemo,{feature:'assistant',title:'智能助理'}));
  assert.equal((html.match(/<video\b/g)||[]).length,1);
  assert.match(html,/src="\/guide-videos\/assistant.mp4"/);
  assert.match(html,/poster="\/guide-videos\/mobile-v2\/assistant.webp"/);
  assert.equal((html.match(/<source\b/g)||[]).length,2);
  assert.match(html,/<source[^>]*src="\/guide-videos\/mobile-v2\/assistant.mp4"[^>]*media="\(max-width: 800px\)"/);
  assert.doesNotMatch(html.match(/<video[^>]*>/)![0],/ src=/);
  assert.match(html,/muted=""/);assert.match(html,/playsInline=""/);assert.match(html,/loop=""/);assert.match(html,/preload="auto"/);
  assert.doesNotMatch(html,/<iframe|选择功能动画/);
  assert.match(html,/播放动画/);assert.match(html,/重播/);
});
test('help renders the eight feature choices with only the active video loaded',()=>{
  const html=renderToStaticMarkup(createElement(GuideDemo,{}));
  assert.equal((html.match(/aria-pressed=/g)||[]).length,8);
  assert.equal((html.match(/aria-pressed="true"/g)||[]).length,1);
  assert.equal((html.match(/<video\b/g)||[]).length,1);
  assert.match(html,/src="\/guide-videos\/direction.mp4"/);
  assert.doesNotMatch(html,/\/guide-videos\/discover.mp4/);
});
