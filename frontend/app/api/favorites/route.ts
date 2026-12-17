import 'server-only';
import {createFavoritesProxy} from '@/lib/favorites-proxy';
export const dynamic='force-dynamic';
function proxy(request:Request){return createFavoritesProxy(process.env.CAMPUSPILOT_PERSONAL_API_BASE_URL??process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN)(request);}
export const GET=proxy;
export const POST=proxy;
