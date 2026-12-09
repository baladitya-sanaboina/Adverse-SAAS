const interviewReference = /^ADV-[0-9A-F]{16}$/i;

export function agendaInterviewLink(reference: string) {
  return `/agenda?new=1&interview=${encodeURIComponent(reference)}`;
}

export function agendaInterviewReference(search: URLSearchParams) {
  const reference = search.get("interview") ?? "";
  return search.get("new") === "1" && interviewReference.test(reference) ? reference.toUpperCase() : null;
}

export function agendaReturnPath(pathname: string, search: URLSearchParams) {
  const reference = pathname === "/agenda" ? agendaInterviewReference(search) : null;
  return reference ? agendaInterviewLink(reference) : null;
}

export function isAgendaReturnPath(path: string) {
  const [pathname, query] = path.split("?");
  return agendaReturnPath(pathname, new URLSearchParams(query)) === path;
}
