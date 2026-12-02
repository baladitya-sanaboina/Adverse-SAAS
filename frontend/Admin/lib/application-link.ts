const applicationsPath = "/applications";
const applicationReference = /^ADV-[A-F0-9]{16}$/i;

export function applicationReturnPath(pathname: string, search: string | null): string | null {
  if (pathname !== applicationsPath) return null;
  return search && applicationReference.test(search)
    ? `${applicationsPath}?search=${search.toUpperCase()}`
    : applicationsPath;
}

export function isApplicationReturnPath(path: string): boolean {
  const [pathname, query] = path.split("?");
  return applicationReturnPath(pathname, new URLSearchParams(query).get("search")) === path;
}
