/* Copy of frontend/shared/access/use-my-access.ts (the Client app cannot import shared/). Keep in sync. */
"use client";

/*
 * The signed-in person's Access Control switches (owner request 2026-12-03), read once per page
 * load from /api/auth/me. Pages use them only to hide buttons the server would refuse anyway.
 */
import { useEffect, useState } from "react";

let pending: Promise<Record<string, string>> | null = null;

function load(): Promise<Record<string, string>> {
  pending ??= fetch("/api/auth/me", { cache: "no-store" })
    .then((response) => (response.ok ? response.json() : null))
    .then((body: { access?: Record<string, string> } | null) => body?.access ?? {})
    .catch(() => ({}));
  return pending;
}

export function useMyAccess(): Record<string, string> {
  const [access, setAccess] = useState<Record<string, string>>({});
  useEffect(() => {
    let live = true;
    void load().then((values) => {
      if (live) setAccess(values);
    });
    return () => {
      live = false;
    };
  }, []);
  return access;
}
