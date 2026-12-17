import 'server-only';
import {createFollowingProxy} from '@/lib/following-proxy';
export const dynamic='force-dynamic';
async function proxy(request:Request,context:{params:Promise<{action:string}>}){const {action}=await context.params;return createFollowingProxy(process.env.CAMPUSPILOT_PERSONAL_API_BASE_URL??process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN)(request,action);}
export const GET=proxy;
export const POST=proxy;
export const PUT=proxy;
export const DELETE=proxy;
