import { CrmPipelinePage } from "@/components/crm/crm-pipeline-page";

export default async function OpportunityPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ view?: string | string[] }>;
}) {
  const [{ id }, { view }] = await Promise.all([params, searchParams]);
  return <CrmPipelinePage initialEntity={{ type: "opportunity", id }} showFollowUps={view === "follow-ups"} />;
}
