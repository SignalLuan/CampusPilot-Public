import "server-only";
import { createApiClient } from "./api-core";

// Only this explicitly named, server-only setting is used. Root .env is never loaded here.
export function getApi() {
  return createApiClient(process.env.CAMPUSPILOT_API_BASE_URL);
}
