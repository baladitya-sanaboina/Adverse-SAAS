import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backend-proxy";

function forward(request: NextRequest) {
  return proxyToBackend(request, "/company/careers/openings", undefined);
}

export const GET = forward;
export const POST = forward;
