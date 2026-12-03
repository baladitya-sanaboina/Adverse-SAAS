"use client";

/*
 * Access Control (owner request 2026-12-03; was "Client Access"). Tabs for Managers, Employees and
 * Clients. "Everyone" sets the role's default; picking a person changes only them (a Custom tag
 * shows what differs, Use default undoes it). Every page is Show / Hide, Tasks and Content
 * Calendar have levels, all as one-click segmented buttons. Managers and employees also keep their
 * per-client access (Read / Write / Create) below. The server refuses hidden pages and blocked
 * writes; the switches here only say what it should refuse. New switches come from the server's
 * list, so new client features appear here by themselves.
 *
 * Redesign (owner feedback 2026-12-03, "UI bad, colours odd"): neutral icons, no status colours,
 * segmented buttons instead of dropdowns.
 */
import { useCallback, useEffect, useMemo, useState, type ComponentType, type ReactNode } from "react";
import {
  ArrowLeft,
  Banknote,
  Briefcase,
  ChevronRight,
  CalendarClock,
  CalendarDays,
  CalendarRange,
  ChartNoAxesCombined,
  ClipboardList,
  Contact,
  Gauge,
  HandCoins,
  KeyRound,
  Mail,
  Megaphone,
  MessagesSquare,
  NotebookTabs,
  ReceiptText,
  Wallet,
  RotateCcw,
  Search,
  UserRound,
  UsersRound,
} from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { Panel } from "@/components/production/production-ui";
import { api, errorText } from "@/lib/production/client";
import { OrbitLoader } from "@loopless-shared/branding/orbit-loader";
import { Toast } from "@loopless-shared/feedback/toast";
import "@/styles/organization.css";
import "@/styles/production.css";
import "@/styles/payment-sheets-page.css";
import "@/styles/access-control.css";

type Role = "MANAGER" | "EMPLOYEE" | "CLIENT";
type Choice = { value: string; label: string; detail: string };
type Item = {
  key: string;
  label: string;
  detail: string;
  kind: "PAGE" | "FEATURE";
  group: string;
  default: string;
  choices: Choice[];
};
type Person = { id: string; name: string; code: string; email: string; overrides: Record<string, string> };
type RoleAccess = { role: Role; label: string; items: Item[]; defaults: Record<string, string>; people: Person[] };
type AccessOverview = { roles: RoleAccess[] };

const HIDDEN = new Set(["OFF", "NONE"]);
const GROUPS = ["Work", "Money", "Talk", "People"];
const ICONS: Record<string, ComponentType<{ "aria-hidden"?: boolean }>> = {
  "feature.tasks": ClipboardList,
  "feature.content_calendar": CalendarRange,
  "page.work_calendar": CalendarDays,
  "page.agenda": CalendarClock,
  "page.earnings": HandCoins,
  "page.sheets": NotebookTabs,
  "page.salary": Banknote,
  "page.chat": MessagesSquare,
  "page.mail": Mail,
  "page.team": UsersRound,
  "page.clients": Contact,
  "page.crm": ChartNoAxesCombined,
  "page.billing": ReceiptText,
  "page.campaigns": Megaphone,
};
const GROUP_ICONS: Record<string, ReactNode> = {
  Work: <Briefcase />,
  Money: <Wallet />,
  Talk: <MessagesSquare />,
  People: <UsersRound />,
};
const GROUP_TITLES: Record<string, string> = {
  Work: "Work pages",
  Money: "Money pages",
  Talk: "Chat and mail",
  People: "People pages",
};
const ROLE_WORD: Record<Role, string> = { MANAGER: "managers", EMPLOYEE: "employees", CLIENT: "clients" };
const ONE: Record<Role, string> = { MANAGER: "manager", EMPLOYEE: "employee", CLIENT: "client" };

function initials(name: string): string {
  return (name.trim()[0] ?? "?").toUpperCase();
}

/** One-click choice: Show | Hide, or No access | View | Edit | Create. */
function Segmented({
  value,
  choices,
  onChange,
  disabled,
  label,
}: {
  value: string;
  choices: { value: string; label: string; detail?: string }[];
  onChange: (value: string) => void;
  disabled?: boolean;
  label: string;
}) {
  return (
    <div className="ac-seg" role="radiogroup" aria-label={label}>
      {choices.map((choice) => (
        <button
          key={choice.value}
          type="button"
          role="radio"
          aria-checked={choice.value === value}
          className={choice.value === value ? "on" : undefined}
          title={choice.detail}
          disabled={disabled}
          onClick={() => choice.value !== value && onChange(choice.value)}
        >
          {choice.label}
        </button>
      ))}
    </div>
  );
}

export function ClientAccessPage() {
  const [data, setData] = useState<AccessOverview | null>(null);
  const [error, setError] = useState("");
  const [role, setRole] = useState<Role>("MANAGER");
  // null = the list; "" = everyone in the role (their default); an id = one person.
  const [opened, setOpened] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState<string | null>(null);
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      setData(await api<AccessOverview>("/api/company/access-control"));
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load Access Control."));
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const current = data?.roles.find((item) => item.role === role) ?? null;
  const person = opened ? (current?.people.find((item) => item.id === opened) ?? null) : null;

  const term = search.trim().toLowerCase();
  const people = (current?.people ?? []).filter(
    (item) => !term || `${item.name} ${item.code} ${item.email}`.toLowerCase().includes(term),
  );

  function valueFor(item: Item, who: Person | null): string {
    if (!current) return item.default;
    return who?.overrides[item.key] ?? current.defaults[item.key] ?? item.default;
  }

  function valueOf(item: Item): string {
    return valueFor(item, person);
  }

  function onCount(who: Person | null): number {
    return (current?.items ?? []).filter((item) => !HIDDEN.has(valueFor(item, who))).length;
  }

  function pickRole(next: Role) {
    setRole(next);
    setOpened(null);
    setSearch("");
  }

  async function save(item: Item, value: string | null) {
    if (!current) return;
    setSaving(item.key);
    try {
      const next = await api<AccessOverview>("/api/company/access-control", {
        method: "PUT",
        json: { role, user_id: person?.id ?? null, key: item.key, value },
      });
      setData(next);
      const shown = value ?? (person ? (current.defaults[item.key] ?? item.default) : item.default);
      const choice = item.choices.find((entry) => entry.value === shown)?.label ?? shown;
      const own = current.people.filter((entry) => entry.id !== person?.id && item.key in entry.overrides).length;
      setNotice(
        person
          ? value === null
            ? `${person.name} is back on the default for ${item.label} (${choice}).`
            : `${item.label} for ${person.name}: ${choice}.`
          : `${item.label} for all ${ROLE_WORD[role]}: ${choice}.${
              own ? ` ${own} ${own === 1 ? "person keeps their" : "people keep their"} own setting.` : ""
            }`,
      );
    } catch (requestError) {
      setNotice(errorText(requestError, "Could not change the access."));
    } finally {
      setSaving(null);
    }
  }

  async function resetPerson() {
    if (!person) return;
    setSaving("reset");
    try {
      setData(
        await api<AccessOverview>("/api/company/access-control/reset", {
          method: "POST",
          json: { role, user_id: person.id },
        }),
      );
      setNotice(`${person.name} now follows the default for all ${ROLE_WORD[role]}.`);
    } catch (requestError) {
      setNotice(errorText(requestError, "Could not reset the access."));
    } finally {
      setSaving(null);
    }
  }

  const items = current?.items ?? [];
  const custom = person ? Object.keys(person.overrides).length : 0;
  const tabs: { id: Role; label: string; icon: ReactNode }[] = [
    { id: "MANAGER", label: "Managers", icon: <UsersRound /> },
    { id: "EMPLOYEE", label: "Employees", icon: <UserRound /> },
    { id: "CLIENT", label: "Clients", icon: <Contact /> },
  ];

  return (
    <>
      <DashboardHero
        title=""
        highlight="Access Control"
        description="Choose which pages and features managers, employees and clients get: for everyone in a role, or just one person."
        compact
      />
      <div className="dash-content">
        <section className="organization-workspace production-workspace access-control" aria-live="polite">
          {opened === null && (
            <nav className="production-tabs" aria-label="Who to set access for">
              {tabs.map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className={role === item.id ? "active" : ""}
                  aria-pressed={role === item.id}
                  onClick={() => pickRole(item.id)}
                >
                  {item.icon}
                  {item.label}
                </button>
              ))}
            </nav>
          )}

          <Toast message={notice} onClose={() => setNotice("")} />
          {error ? (
            <div className="organization-state">
              <h3>{error}</h3>
              <button type="button" onClick={() => void load()}>
                Retry
              </button>
            </div>
          ) : !data || !current ? (
            <div className="sheets-page-state">
              <OrbitLoader size={56} label="Loading Access Control" />
            </div>
          ) : opened !== null ? (
            <section className="ac-detail" aria-label={person ? person.name : `All ${ROLE_WORD[role]}`}>
              <header className="management-toolbar">
                <button type="button" className="management-back" onClick={() => setOpened(null)}>
                  <ArrowLeft /> Back to {ROLE_WORD[role]}
                </button>
                <div className="sheets-detail-title">
                  <span>
                    {person
                      ? `${ONE[role][0].toUpperCase()}${ONE[role].slice(1)}${person.code ? ` · ${person.code}` : ""}`
                      : "Default"}{" "}
                    · {onCount(person)} of {items.length} on
                  </span>
                  <strong>{person ? person.name : `All ${ROLE_WORD[role]}`}</strong>
                </div>
                {person && custom > 0 && (
                  <button
                    type="button"
                    className="management-secondary-action"
                    disabled={saving === "reset"}
                    onClick={() => void resetPerson()}
                  >
                    <RotateCcw /> Use default for all
                  </button>
                )}
              </header>
              <p className="sheets-detail-line">
                {person
                  ? custom
                    ? `Follows the default for all ${ROLE_WORD[role]}, except ${custom} own setting${custom === 1 ? "" : "s"} (marked Custom).`
                    : `Follows the default for all ${ROLE_WORD[role]}. Any change here is only for ${person.name}.`
                  : `Applies to every ${ONE[role]} without their own setting, and to new ones.`}
              </p>

              {GROUPS.filter((group) => items.some((item) => item.group === group)).map((group) => (
                <Panel key={group} icon={GROUP_ICONS[group]} eyebrow={group.toUpperCase()} title={GROUP_TITLES[group]}>
                  <div className="production-panel-body ac-rows">
                    {items
                      .filter((item) => item.group === group)
                      .map((item) => {
                        const value = valueOf(item);
                        const choice = item.choices.find((entry) => entry.value === value);
                        const own = Boolean(person && item.key in person.overrides);
                        const base = current.defaults[item.key] ?? item.default;
                        const baseLabel = item.choices.find((entry) => entry.value === base)?.label ?? base;
                        const builtIn = item.choices.find((entry) => entry.value === item.default)?.label;
                        const Icon = ICONS[item.key] ?? Gauge;
                        return (
                          <article key={item.key} className={`ac-row${HIDDEN.has(value) ? " off" : ""}`}>
                            <span className="ac-icon">
                              <Icon aria-hidden={true} />
                            </span>
                            <div className="ac-text">
                              <strong>
                                {item.label}
                                {own && <em className="ac-own">Custom</em>}
                              </strong>
                              <small>{saving === item.key ? "Saving…" : (choice?.detail ?? item.detail)}</small>
                              {own ? (
                                <button
                                  type="button"
                                  className="ac-undo"
                                  disabled={saving !== null}
                                  onClick={() => void save(item, null)}
                                >
                                  Use default ({baseLabel})
                                </button>
                              ) : !person && value !== item.default ? (
                                <button
                                  type="button"
                                  className="ac-undo"
                                  disabled={saving !== null}
                                  onClick={() => void save(item, null)}
                                >
                                  Back to {builtIn}
                                </button>
                              ) : null}
                            </div>
                            <Segmented
                              value={value}
                              choices={item.choices}
                              disabled={saving !== null}
                              onChange={(next) => void save(item, next)}
                              label={`${item.label} for ${person?.name ?? `all ${ROLE_WORD[role]}`}`}
                            />
                          </article>
                        );
                      })}
                  </div>
                </Panel>
              ))}

              {person && role !== "CLIENT" && <StaffClientAccess personId={person.id} personName={person.name} />}
            </section>
          ) : (
            <>
              <div className="organization-tools ac-tools">
                <label>
                  <Search />
                  <input
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder={`Search ${ROLE_WORD[role]} by name or code`}
                    aria-label={`Search ${ROLE_WORD[role]}`}
                  />
                </label>
              </div>
              <div className="organization-table ac-table" role="table" aria-label={current.label}>
                <div className="organization-table-head" role="row">
                  <span>{ONE[role][0].toUpperCase() + ONE[role].slice(1)}</span>
                  <span>Pages and features</span>
                  <span>Settings</span>
                  <span aria-hidden="true" />
                </div>
                <button type="button" role="row" className="ac-everyone" onClick={() => setOpened("")}>
                  <div className="production-cell">
                    <strong>Everyone</strong>
                    <small>Default for all {ROLE_WORD[role]}</small>
                  </div>
                  <div className="production-cell">
                    <strong>
                      {onCount(null)} of {items.length} on
                    </strong>
                    <small>New {ROLE_WORD[role]} start with this</small>
                  </div>
                  <span>
                    <em className="ac-tag">Default</em>
                  </span>
                  <ChevronRight className="sheets-row-open" aria-hidden="true" />
                </button>
                {people.length === 0 && (
                  <p className="sheets-no-match">
                    {current.people.length === 0
                      ? `No ${ROLE_WORD[role]} yet.`
                      : `No ${ROLE_WORD[role]} match this search.`}
                  </p>
                )}
                {people.map((item) => {
                  const changes = Object.keys(item.overrides).length;
                  return (
                    <button
                      type="button"
                      role="row"
                      key={item.id}
                      onClick={() => setOpened(item.id)}
                      aria-label={`Open ${item.name}`}
                    >
                      <div className="production-cell">
                        <strong>{item.name}</strong>
                        <small>{item.code || item.email}</small>
                      </div>
                      <div className="production-cell">
                        <strong>
                          {onCount(item)} of {items.length} on
                        </strong>
                        <small>{changes ? "Differs from the default" : "Same as the default"}</small>
                      </div>
                      <span>
                        {changes > 0 ? (
                          <em className="ac-tag own">
                            {changes} own setting{changes === 1 ? "" : "s"}
                          </em>
                        ) : (
                          <em className="ac-tag">Default</em>
                        )}
                      </span>
                      <ChevronRight className="sheets-row-open" aria-hidden="true" />
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </section>
      </div>
    </>
  );
}

/* Per-client access for one manager or employee (owner request 2026-11-26), now inside Access Control. */

type Level = "READ" | "WRITE" | "CREATE";
type ClientOverview = {
  people: { id: string; name: string }[];
  clients: { id: string; name: string; code: string }[];
  grants: { user_id: string; client_id: string; level: Level }[];
};

const LEVELS: { value: "" | Level; label: string; detail: string }[] = [
  { value: "", label: "None", detail: "Sees only tasks assigned to them." },
  { value: "READ", label: "Read", detail: "Sees this client's tickets and content calendar." },
  { value: "WRITE", label: "Write", detail: "Also changes status (up to Review), comments and uploads files." },
  { value: "CREATE", label: "Create", detail: "Also adds videos to the client's calendar; the ticket is theirs." },
];

function StaffClientAccess({ personId, personName }: { personId: string; personName: string }) {
  const [data, setData] = useState<ClientOverview | null>(null);
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState<string | null>(null);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    let live = true;
    api<ClientOverview>("/api/company/client-access")
      .then((overview) => {
        if (live) setData(overview);
      })
      .catch((requestError: unknown) => {
        if (live) setNotice(errorText(requestError, "Could not load client access."));
      });
    return () => {
      live = false;
    };
  }, []);

  const levels = useMemo(() => {
    const map = new Map<string, Level>();
    data?.grants
      .filter((grant) => grant.user_id === personId)
      .forEach((grant) => map.set(grant.client_id, grant.level));
    return map;
  }, [data, personId]);

  const clients = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (data?.clients ?? []).filter(
      (client) => !term || `${client.name} ${client.code}`.toLowerCase().includes(term),
    );
  }, [data, search]);

  async function change(clientId: string, clientName: string, level: string) {
    setSaving(clientId);
    try {
      setData(
        await api<ClientOverview>("/api/company/client-access", {
          method: "PUT",
          json: { user_id: personId, client_id: clientId, level: level || null },
        }),
      );
      const label = LEVELS.find((item) => item.value === level)?.label ?? "None";
      setNotice(
        level
          ? `${personName} now has ${label} access to ${clientName} and is in ${clientName}'s team chat.`
          : `${personName} no longer has access to ${clientName}.`,
      );
    } catch (requestError) {
      setNotice(errorText(requestError, "Could not change the access."));
    } finally {
      setSaving(null);
    }
  }

  return (
    <Panel
      icon={<KeyRound />}
      eyebrow="CLIENTS"
      title="Clients they work on"
      description={`Which clients' work ${personName} can see, work on or add videos for.${
        data ? ` ${levels.size} of ${data.clients.length} clients.` : ""
      }`}
    >
      <Toast message={notice} onClose={() => setNotice("")} />
      <div className="production-panel-body ac-rows">
        {!data ? (
          <OrbitLoader size={40} label="Loading client access" />
        ) : data.clients.length === 0 ? (
          <p className="ac-empty">No active clients yet.</p>
        ) : (
          <>
            {data.clients.length > 6 && (
              <label className="ac-search">
                <Search aria-hidden="true" />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder="Search clients by name or code"
                  aria-label="Search clients"
                />
              </label>
            )}
            {clients.map((client) => {
              const level = levels.get(client.id) ?? "";
              const info = LEVELS.find((item) => item.value === level) ?? LEVELS[0];
              return (
                <article key={client.id} className={`ac-row${level ? "" : " off"}`}>
                  <span className="ac-icon letter">{initials(client.name)}</span>
                  <div className="ac-text">
                    <strong>{client.name}</strong>
                    <small>{saving === client.id ? "Saving…" : `${client.code} · ${info.detail}`}</small>
                  </div>
                  <Segmented
                    value={level}
                    choices={LEVELS}
                    disabled={saving === client.id}
                    onChange={(value) => void change(client.id, client.name, value)}
                    label={`${personName}'s access to ${client.name}`}
                  />
                </article>
              );
            })}
            {clients.length === 0 && <p className="ac-empty">No clients match this search.</p>}
          </>
        )}
      </div>
    </Panel>
  );
}
