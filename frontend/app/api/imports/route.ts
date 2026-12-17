import "server-only";
import {createImportProxy} from "@/lib/import-proxy";
export const dynamic = "force-dynamic";
export async function GET(request:Request) {
  return createImportProxy(process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN).list(request);
}
export async function POST(request:Request) {
  return createImportProxy(process.env.CAMPUSPILOT_API_BASE_URL,fetch,process.env.CAMPUSPILOT_SITE_ORIGIN).post(request);
}
