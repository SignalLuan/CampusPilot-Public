import json,queue,threading
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from .service import AssistantError

def live_response(service,owner,conversation_id,turn,request):
    created=bool(turn.get('_direct_created'))
    turn={key:value for key,value in turn.items() if key!='_direct_created'}
    events=queue.Queue(maxsize=256);closed=threading.Event();owns_execution=threading.Event()
    def emit(text):
        if closed.is_set():raise AssistantError('cancelled_may_have_been_sent',409)
        events.put({'type':'delta','text':text},timeout=2)
    def work():
        try:
            if closed.is_set():return
            if not created:
                saved=service.turn(owner,conversation_id,turn['id'])
                event={'type':'error','code':'reply_already_running'} if saved['status'] in ('queued','running') else {'type':'done','turn':saved}
                events.put(event,timeout=2)
                return
            def claim():
                owns_execution.set()
                if closed.is_set():service.interrupt_direct(owner,conversation_id,turn['id'])
            claimed=service.run_direct(owner,conversation_id,turn['id'],emit,on_start=claim)
            saved=service.turn(owner,conversation_id,turn['id'])
            event={'type':'error','code':'reply_already_running'} if not claimed and saved['status']=='running' else {'type':'done','turn':saved}
        except AssistantError as error:event={'type':'error','code':error.code}
        except Exception:event={'type':'error','code':'assistant_unavailable'}
        if not closed.is_set():
            try:events.put(event,timeout=2)
            except queue.Full:pass
    def encode(value):return 'data: '+json.dumps(value,ensure_ascii=False)+'\n\n'
    async def stream():
        complete=False
        try:
            yield encode({'type':'turn','turn':turn})
            threading.Thread(target=work,name='campuspilot-live-chat',daemon=True).start()
            while not closed.is_set():
                if await request.is_disconnected():break
                try:event=await run_in_threadpool(events.get,True,.5)
                except queue.Empty:
                    yield ': heartbeat\n\n';continue
                yield encode(event)
                if event['type'] in ('done','error'):
                    complete=True;break
        finally:
            closed.set()
            if not complete and (created or owns_execution.is_set()):
                try:await run_in_threadpool(service.interrupt_direct,owner,conversation_id,turn['id'])
                except AssistantError:pass
    return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})
