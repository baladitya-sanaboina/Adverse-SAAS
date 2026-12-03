import { NextRequest, NextResponse } from "next/server";
import { authenticatedBackend, backendError, setSession } from "@/lib/auth/server";

type Context = { params: Promise<{ id: string }> };

/** The Admin adds or changes a client's profile photo (owner request 2026-12-03). */
export async function POST(request: NextRequest, context: Context) {
  const { id } = await context.params;
  const result = await authenticatedBackend(`/clients/${encodeURIComponent(id)}/photo`, {
    method: "POST",
    body: await request.formData(),
  });
  if (!result.response.ok) return backendError(result.response);
  const response = NextResponse.json(await result.response.json());
  if (result.access && result.refresh) await setSession(response, result.access, result.refresh);
  return response;
}
