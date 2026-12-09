import { redirect } from "next/navigation";
import { careersHref } from "@loopless-shared/applications/careers-query";

export default async function Page({ searchParams }: { searchParams: Promise<{ search?: string | string[] }> }) {
  const { search } = await searchParams;
  redirect(careersHref(search));
}
