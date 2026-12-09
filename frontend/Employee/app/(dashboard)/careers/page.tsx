import { StaffCareersPage } from "@loopless-shared/applications/staff-applications-page";
import type { CareersQuery } from "@loopless-shared/applications/careers-query";

export default async function Page({ searchParams }: { searchParams: Promise<CareersQuery> }) {
  return <StaffCareersPage query={await searchParams} />;
}
