import type {guideSteps} from './user-journey';
export type GuideFeature=typeof guideSteps[number]['id'];

export function guideVideoAssets(feature:GuideFeature){
  return {src:`/guide-videos/${feature}.mp4`,poster:`/guide-videos/${feature}.webp`,mobileSrc:`/guide-videos/mobile-v2/${feature}.mp4`,mobilePoster:`/guide-videos/mobile-v2/${feature}.webp`};
}

type VideoPort={currentTime:number;autoplay:boolean;play:()=>Promise<void>;pause:()=>void;load:()=>void};
type Environment={inView:boolean;pageVisible:boolean;reducedMotion:boolean};
export type GuideVideoState={status:'paused'|'loading'|'playing'|'blocked'|'error'};

// Own playback intent separately from visibility, so leaving the viewport never
// clears an explicit pause. The media port also makes browser races testable.
export function createGuideVideoPlayer(video:VideoPort,onChange:(state:GuideVideoState)=>void){
  let env:Environment={inView:false,pageVisible:false,reducedMotion:true};
  let status:GuideVideoState['status']='paused';
  let userPaused=false,deliberatePlay=false,disposed=false,version=0;
  const snapshot=():GuideVideoState=>({status});
  const publish=(next:GuideVideoState['status'])=>{if(!disposed&&status!==next){status=next;onChange(snapshot());}};
  const allowed=()=>!disposed&&env.inView&&env.pageVisible&&!userPaused&&(!env.reducedMotion||deliberatePlay)&&status!=='error'&&status!=='blocked';
  function reconcile(){
    video.autoplay=allowed();
    if(!allowed()){
      version++;video.pause();
      if(status!=='error'&&status!=='blocked')publish('paused');
      return;
    }
    if(status==='playing'||status==='loading')return;
    const attempt=++version;
    publish('loading');
    try{
      Promise.resolve(video.play()).then(()=>{
        if(!allowed()){video.pause();return;}
        if(attempt===version)publish('playing');
      }).catch(()=>{
        if(disposed||attempt!==version)return;
        video.autoplay=false;video.pause();publish('blocked');
      });
    }catch{
      video.autoplay=false;video.pause();publish('blocked');
    }
  }
  function play(){
    if(disposed||status==='error')return;
    userPaused=false;deliberatePlay=true;
    if(status==='blocked')publish('paused');
    reconcile();
  }
  return {
    snapshot,
    environment(next:Environment){
      if(disposed)return;
      if(next.reducedMotion&&!env.reducedMotion)deliberatePlay=false;
      env=next;reconcile();
    },
    play,
    pause(){if(disposed)return;userPaused=true;reconcile();},
    replay(){
      if(disposed||status==='error')return;
      try{video.currentTime=0;}catch{/* Metadata may still be loading. */}
      play();
    },
    fail(){if(disposed)return;version++;video.autoplay=false;video.pause();publish('error');},
    retry(){
      if(disposed)return;
      version++;publish('paused');
      try{video.currentTime=0;}catch{/* Reload starts at the beginning. */}
      video.load();play();
    },
    dispose(){disposed=true;version++;video.autoplay=false;video.pause();},
  };
}
