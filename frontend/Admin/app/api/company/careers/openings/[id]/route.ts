import { NextRequest } from "next/server";
import { proxyToBackend } from "@/lib/backend-proxy";

async function forward(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  return proxyToBackend(request, "/company/careers/openings", [(await params).id]);
}

export const PUT = forward;
export const DELETE = forward;
