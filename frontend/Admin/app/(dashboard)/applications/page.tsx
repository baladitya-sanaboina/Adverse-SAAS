import { ApplicationsPage } from "@loopless-shared/applications/applications-page";

export default async function Page({ searchParams }: { searchParams: Promise<{ search?: string | string[] }> }) {
  const { search } = await searchParams;
  const initialSearch = typeof search === "string" ? search.trim().slice(0, 160) : "";
  return <ApplicationsPage key={initialSearch} initialSearch={initialSearch} />;
}
