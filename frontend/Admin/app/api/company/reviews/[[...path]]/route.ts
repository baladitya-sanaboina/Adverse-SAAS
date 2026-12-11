import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backend-proxy";

type Context = { params: Promise<{ path?: string[] }> };

// The team's Reviews page (owner request 2026-12-11): every video in review.
async function forward(request: NextRequest, context: Context) {
  return proxyToBackend(request, "/company/reviews", (await context.params).path);
}

export const GET = forward;
