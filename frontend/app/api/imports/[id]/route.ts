import "server-only";
import {createImportProxy} from "@/lib/import-proxy";
export const dynamic = "force-dynamic";
export async function GET(request:Request,{params}:{params:Promise<{id:string}>}) {
  return createImportProxy(process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN).get((await params).id,request);
}
