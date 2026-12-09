import { CrmPipelinePage } from "@/components/crm/crm-pipeline-page";

export default async function LeadPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ view?: string | string[] }>;
}) {
  const [{ id }, { view }] = await Promise.all([params, searchParams]);
  return <CrmPipelinePage initialEntity={{ type: "lead", id }} showFollowUps={view === "follow-ups"} />;
}
