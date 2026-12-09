export type CareersQuery = { tab?: string | string[]; search?: string | string[]; opening?: string | string[] };

export function careersHref(search: CareersQuery["search"]): string {
  const query = new URLSearchParams({ tab: "applications" });
  if (typeof search === "string" && search.trim()) query.set("search", search.trim().slice(0, 160));
  return `/careers?${query}`;
}
