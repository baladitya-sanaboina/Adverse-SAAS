import type { NextRequest } from "next/server";
import { proxyToBackend } from "@loopless-shared/production/backend-proxy";

export async function POST(request: NextRequest) {
  return proxyToBackend(request, "/users/me/first-tour", undefined);
}
