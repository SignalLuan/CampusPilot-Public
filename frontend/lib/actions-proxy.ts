import {resolveApiBaseUrl} from './api-core.ts';
import {boundedJson,failure,reply,trustedOrigin,upstreamOptions,type Fetcher} from './private-proxy.ts';
import {parseDraft,parseDrafts,parseProject,parseProjects,parseTask,parseFacts} from './actions-client.ts';
export function createActionsProxy(configured?:string,fetcher:Fetcher=fetch,siteOrigin?:string){
  return async(request:Request,path:string[]):Promise<Response>=>{
    const origin=trustedOrigin(request,siteOrigin);if(!origin)return failure(403);
    const method=request.method;let action='';
    if(path.length===1&&['drafts','projects'].includes(path[0])&&method==='GET')action=path[0];
    else if(path.length===1&&path[0]==='drafts'&&method==='POST')action='create';
    else if(path.length===2&&/^[a-f0-9]{32}$/.test(path[1])&&path[0]==='drafts'&&['GET','PATCH'].includes(method))action='draft';
    else if(path.length===2&&/^[a-f0-9]{32}$/.test(path[1])&&path[0]==='projects'&&['GET','DELETE'].includes(method))action='project';
    else if(path.length===2&&/^[a-f0-9]{32}$/.test(path[1])&&path[0]==='tasks'&&method==='PATCH')action='task';
    else if(path.length===3&&/^[a-f0-9]{32}$/.test(path[1])&&path[0]==='drafts'&&['confirm','cancel'].includes(path[2])&&method==='POST')action=path[2];
    else return failure(404);
    let body:string|undefined;
    if(['POST','PATCH'].includes(method)){
      if(request.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return failure(415);
      try{
        const v=await boundedJson(request,16384) as Record<string,unknown>;if(!v||typeof v!=='object'||Array.isArray(v))throw new Error();
        const allowed=action==='create'?['title','notice_ids','tasks','facts']:method==='PATCH'?['revision','changes']:['revision'];
        if(Object.keys(v).some(k=>!allowed.includes(k)))throw new Error();
        if(action!=='create'&&(!Number.isSafeInteger(v.revision)||Number(v.revision)<1))throw new Error();
        if(method==='PATCH'){
          const changes=v.changes as Record<string,unknown>;if(!changes||typeof changes!=='object'||Array.isArray(changes)||!Object.keys(changes).length)throw new Error();
          const keys=action==='task'?['title','notes','due_date','done']:['title','tasks','facts'];if(Object.keys(changes).some(k=>!keys.includes(k)))throw new Error();
          if('facts' in changes)parseFacts(changes.facts);
        }
        body=JSON.stringify(v);
      }catch{return failure(422);}
    }
    try{
      const response=await fetcher(new URL('/api/v1/actions/'+path.join('/'),resolveApiBaseUrl(configured)),{...upstreamOptions(request,origin,body),signal:AbortSignal.timeout(25000)});
      if(!response.ok){let code='actions_unavailable';try{const e=await boundedJson(response,8192) as {error?:{code?:string}};if(/^[a-z_]{1,100}$/.test(e.error?.code??''))code=e.error!.code!;}catch{}return reply({error:{code}},[401,403,404,409,413,415,422,429,503].includes(response.status)?response.status:502);}
      const value=await boundedJson(response,4*1024*1024);
      if(method==='DELETE'){if((value as {deleted?:unknown})?.deleted!==true)throw new Error();return reply({deleted:true});}
      const parsed=action==='drafts'?parseDrafts(value):action==='projects'?parseProjects(value):['project','confirm'].includes(action)?parseProject(value):action==='task'?parseTask(value):parseDraft(value);
      return reply(parsed,response.status);
    }catch{return failure(502);}
  };
}
