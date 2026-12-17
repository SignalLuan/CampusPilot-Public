import {createActionsProxy} from '@/lib/actions-proxy';
export const dynamic='force-dynamic';
const proxy=createActionsProxy(process.env.CAMPUSPILOT_PERSONAL_API_BASE_URL??process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN);
type Context={params:Promise<{path:string[]}>};
async function handle(request:Request,context:Context){return proxy(request,(await context.params).path);}
export const GET=handle,POST=handle,PATCH=handle,DELETE=handle;
