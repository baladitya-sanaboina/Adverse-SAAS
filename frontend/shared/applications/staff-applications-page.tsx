"use client";

/*
 * Applications for a manager or employee (owner request 2026-12-08): only when the Admin turns
 * Applications on for them in Access Control. View reads; Manage also deletes. The server checks.
 */
import { useMyAccess } from "../access/use-my-access";
import { ApplicationsPage } from "./applications-page";

export function StaffApplicationsPage({ initialSearch = "" }: { initialSearch?: string }) {
  const access = useMyAccess();
  return (
    <ApplicationsPage
      initialSearch={initialSearch}
      apiBase="/api/workspace/applications"
      canDelete={access["feature.applications"] === "MANAGE"}
    />
  );
}
