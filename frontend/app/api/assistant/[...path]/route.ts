import 'server-only';
import {createAssistantProxy} from '@/lib/assistant-proxy';
export const dynamic='force-dynamic';
async function proxy(request:Request,context:{params:Promise<{path:string[]}>}){
  const {path}=await context.params;
  return createAssistantProxy(process.env.CAMPUSPILOT_PERSONAL_API_BASE_URL??process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN)(request,path);
}
export const GET=proxy;
export const POST=proxy;
export const PATCH=proxy;
export const DELETE=proxy;
