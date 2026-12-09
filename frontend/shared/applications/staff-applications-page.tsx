"use client";

import { useMyAccess } from "../access/use-my-access";
import { CareersPage } from "./careers-page";
import type { CareersQuery } from "./careers-query";

export function StaffCareersPage({ query }: { query: CareersQuery }) {
  const access = useMyAccess();
  return <CareersPage query={query} staff canDeleteApplications={access["feature.applications"] === "MANAGE"} />;
}
