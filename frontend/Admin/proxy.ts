import { NextRequest, NextResponse } from "next/server";
import { applicationReturnPath } from "@/lib/application-link";

export function proxy(request: NextRequest) {
  if (!request.cookies.get("loopless_admin_access")?.value) {
    const login = new URL("/login", request.url);
    const { pathname, searchParams } = request.nextUrl;
    login.searchParams.set("next", applicationReturnPath(pathname, searchParams.get("search")) ?? pathname);
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  // Every signed-in page (security checklist, 2026-11-15). Left open: the sign-in pages,
  // invitations, meet links (/call shows its own sign-in), the API, Next's files and static files.
  matcher: [
    "/((?!$|login|register|forgot-password|reset-password|verify-email|invitations|call|onboarding|api|_next|.*\\.[A-Za-z0-9]+$).*)",
  ],
};
