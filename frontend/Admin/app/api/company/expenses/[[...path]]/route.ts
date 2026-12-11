import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backend-proxy";

type Context = { params: Promise<{ path?: string[] }> };

// The Admin's own expense notebook (owner request 2026-12-11): not part of payments or earnings.
async function forward(request: NextRequest, context: Context) {
  return proxyToBackend(request, "/company/expenses", (await context.params).path);
}

export const GET = forward;
export const POST = forward;
export const PATCH = forward;
export const DELETE = forward;
