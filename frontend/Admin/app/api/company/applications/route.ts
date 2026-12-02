import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backend-proxy";

export async function GET(request: NextRequest) {
  const response = await proxyToBackend(request, "/company/applications", undefined);
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}
