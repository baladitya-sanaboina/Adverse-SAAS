import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backend-proxy";

async function forward(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const response = await proxyToBackend(request, "/company/applications", [id]);
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

export const GET = forward;
export const PATCH = forward;
export const DELETE = forward;
