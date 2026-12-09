import { CareersPage } from "@loopless-shared/applications/careers-page";
import type { CareersQuery } from "@loopless-shared/applications/careers-query";

export default async function Page({ searchParams }: { searchParams: Promise<CareersQuery> }) {
  return <CareersPage query={await searchParams} />;
}
