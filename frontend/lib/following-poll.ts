import type {SourceRequest} from './following-client.ts';
type PollOptions={initial:SourceRequest[];read:()=>Promise<SourceRequest[]>;onUpdate:(requests:SourceRequest[])=>void;onError:(error:unknown)=>void;schedule?:(run:()=>Promise<void>,delay:number)=>unknown;cancel?:(timer:unknown)=>void};
export function startSourceRequestPolling({initial,read,onUpdate,onError,schedule=(run,delay)=>setTimeout(()=>void run(),delay),cancel=timer=>clearTimeout(timer as ReturnType<typeof setTimeout>)}:PollOptions):()=>void{
  let stopped=false,timer:unknown;
  const active=(items:SourceRequest[])=>items.some(item=>item.verification?.state==='queued'||item.verification?.state==='checking'||item.collection_state==='queued');
  const delay=(items:SourceRequest[])=>active(items)?3000:items.some(item=>item.status==='connected'&&item.monitoring)?30000:0;
  async function tick(){
    try{const result=await read();if(stopped)return;onUpdate(result);const next=delay(result);if(!stopped&&next)timer=schedule(tick,next);}
    catch(error){if(!stopped)onError(error);}
  }
  const initialDelay=delay(initial);if(initialDelay)timer=schedule(tick,initialDelay);
  return()=>{stopped=true;if(timer!==undefined)cancel(timer);};
}
