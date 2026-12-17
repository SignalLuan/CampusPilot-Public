import 'server-only';
import {createProfileProxy} from '@/lib/profile-proxy';
export const dynamic='force-dynamic';
function proxy(request:Request){
  return createProfileProxy(process.env.CAMPUSPILOT_PERSONAL_API_BASE_URL??process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN)(request);
}
export const GET=proxy;
export const PUT=proxy;
export const DELETE=proxy;
