import { agendaReturnPath } from "@loopless-shared/agenda/interview-link";

const applicationsPath = "/applications";
const applicationReference = /^ADV-[A-F0-9]{16}$/i;
const uuid = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}";
const recordId = new RegExp(`^${uuid}$`, "i");
const crmPath = new RegExp(`^/crm(?:/(?:leads|opportunities)/${uuid})?$`, "i");

export function applicationReturnPath(pathname: string, search: string | null): string | null {
  if (pathname !== applicationsPath) return null;
  return search && applicationReference.test(search)
    ? `${applicationsPath}?search=${search.toUpperCase()}`
    : applicationsPath;
}

export function adminWorkflowReturnPath(pathname: string, search: URLSearchParams): string | null {
  const candidate = search.get("candidate") ?? "";
  if (pathname === "/company/invitations" && recordId.test(candidate)) return `${pathname}?candidate=${candidate}`;
  const client = search.get("client") ?? "";
  if (pathname === "/documents" && recordId.test(client)) return `${pathname}?client=${client}`;
  if (crmPath.test(pathname) && search.get("view") === "follow-ups") return `${pathname}?view=follow-ups`;
  return agendaReturnPath(pathname, search) ?? applicationReturnPath(pathname, search.get("search"));
}

export function isAdminWorkflowReturnPath(path: string): boolean {
  const [pathname, query] = path.split("?");
  return adminWorkflowReturnPath(pathname, new URLSearchParams(query)) === path;
}
