"use client";

/*
 * Access Control (owner request 2026-12-03; was "Client Access"). Tabs for Managers, Employees and
 * Clients. "Everyone" sets the role's default; picking a person changes only them (a Custom badge
 * shows what differs, Use default undoes it). Every page is Show / Hide, Tasks and Content
 * Calendar have levels. Managers and employees also keep their per-client access (Read / Write /
 * Create) below. The server refuses hidden pages and blocked writes; the switches here only say
 * what it should refuse. New switches come from the server's list, so new client features appear
 * here by themselves.
 */
import { useCallback, useEffect, useMemo, useState, type ComponentType } from "react";
import {
  Banknote,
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
  MessagesSquare,
  NotebookTabs,
  ReceiptText,
  RotateCcw,
  Search,
  ShieldCheck,
  UserRound,
  UsersRound,
} from "lucide-react";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { api, errorText } from "@/lib/production/client";
import { OrbitLoader } from "@loopless-shared/branding/orbit-loader";
import { Toast } from "@loopless-shared/feedback/toast";
import "@/styles/organization.css";
import "@/styles/production.css";
import "@/styles/payment-sheets-page.css";
import "@/styles/client-access.css";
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
};
const ROLE_WORD: Record<Role, string> = { MANAGER: "managers", EMPLOYEE: "employees", CLIENT: "clients" };
const ONE: Record<Role, string> = { MANAGER: "manager", EMPLOYEE: "employee", CLIENT: "client" };

function initials(name: string): string {
  return (name.trim()[0] ?? "?").toUpperCase();
}

/** Green at the highest level, red when hidden, amber for anything in between. */
function tone(item: Item, value: string): string {
  if (HIDDEN.has(value)) return "off";
  if (item.kind === "PAGE") return "on";
  return value === item.choices[item.choices.length - 1]?.value ? "on" : "view";
}

export function ClientAccessPage() {
  const [data, setData] = useState<AccessOverview | null>(null);
  const [error, setError] = useState("");
  const [role, setRole] = useState<Role>("MANAGER");
  const [selected, setSelected] = useState("");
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
  const person = current?.people.find((item) => item.id === selected) ?? null;

  const term = search.trim().toLowerCase();
  const people = (current?.people ?? []).filter(
    (item) => !term || `${item.name} ${item.code} ${item.email}`.toLowerCase().includes(term),
  );

  function valueOf(item: Item): string {
    if (!current) return item.default;
    return person?.overrides[item.key] ?? current.defaults[item.key] ?? item.default;
  }

  function pickRole(next: Role) {
    setRole(next);
    setSelected("");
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
  const visible = items.filter((item) => !HIDDEN.has(valueOf(item)));
  const custom = person ? Object.keys(person.overrides).length : 0;

  return (
    <>
      <DashboardHero
        title=""
        highlight="Access Control"
        description="Choose which pages and features managers, employees and clients get: for everyone in a role, or just one person. The server enforces every switch."
        compact
      />
      <div className="dash-content">
        <section className="organization-workspace production-workspace access-control" aria-live="polite">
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
          ) : (
            <>
              <nav className="ac-tabs" aria-label="Who to set access for">
                {data.roles.map((item) => (
                  <button
                    key={item.role}
                    type="button"
                    className={item.role === role ? "active" : undefined}
                    aria-pressed={item.role === role}
                    onClick={() => pickRole(item.role)}
                  >
                    {item.role === "CLIENT" ? <Contact /> : item.role === "MANAGER" ? <UsersRound /> : <UserRound />}
                    {item.label}
                    <em>{item.people.length}</em>
                  </button>
                ))}
              </nav>

              <div className="ac-layout">
                <aside className="ac-people" aria-label={`Choose ${ROLE_WORD[role]}`}>
                  <button
                    type="button"
                    className={`ac-person everyone${selected === "" ? " active" : ""}`}
                    onClick={() => setSelected("")}
                  >
                    <b>
                      <ShieldCheck aria-hidden="true" />
                    </b>
                    <span>
                      <strong>Everyone</strong>
                      <small>Default for all {ROLE_WORD[role]}</small>
                    </span>
                  </button>
                  {current.people.length > 4 && (
                    <label className="ac-search">
                      <Search aria-hidden="true" />
                      <input
                        value={search}
                        onChange={(event) => setSearch(event.target.value)}
                        placeholder={`Search ${ROLE_WORD[role]}`}
                        aria-label={`Search ${ROLE_WORD[role]}`}
                      />
                    </label>
                  )}
                  {current.people.length === 0 && <p className="ac-empty">No {ROLE_WORD[role]} yet.</p>}
                  {people.map((item) => {
                    const changes = Object.keys(item.overrides).length;
                    return (
                      <button
                        key={item.id}
                        type="button"
                        className={`ac-person${selected === item.id ? " active" : ""}`}
                        onClick={() => setSelected(item.id)}
                      >
                        <b>{initials(item.name)}</b>
                        <span>
                          <strong>{item.name}</strong>
                          <small>{item.code || item.email}</small>
                        </span>
                        {changes > 0 && <i title={`${changes} own setting${changes === 1 ? "" : "s"}`}>Custom</i>}
                      </button>
                    );
                  })}
                </aside>

                <div className="ac-main">
                  <header className="ac-head">
                    <b className={person ? undefined : "everyone"}>
                      {person ? initials(person.name) : <ShieldCheck aria-hidden="true" />}
                    </b>
                    <div>
                      <h2>{person ? person.name : `All ${ROLE_WORD[role]}`}</h2>
                      <p>
                        {person
                          ? custom
                            ? `Follows the default except ${custom} own setting${custom === 1 ? "" : "s"}.`
                            : `Follows the default for all ${ROLE_WORD[role]}.`
                          : `Applies to every ${ONE[role]} without their own setting, and to new ones.`}
                      </p>
                    </div>
                    <div className="ac-meter" aria-label={`${visible.length} of ${items.length} on`}>
                      <strong>
                        {visible.length}
                        <small>/{items.length}</small>
                      </strong>
                      <span>turned on</span>
                      <i style={{ width: `${items.length ? (visible.length / items.length) * 100 : 0}%` }} />
                    </div>
                    {person && custom > 0 && (
                      <button
                        type="button"
                        className="management-secondary-action ac-reset"
                        disabled={saving === "reset"}
                        onClick={() => void resetPerson()}
                      >
                        <RotateCcw aria-hidden="true" /> Use default for all
                      </button>
                    )}
                  </header>

                  {GROUPS.filter((group) => items.some((item) => item.group === group)).map((group) => (
                    <section key={group} className="ac-group" aria-label={group}>
                      <h3>{group}</h3>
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
                            <article key={item.key} className={`ac-row ${tone(item, value)}${own ? " own" : ""}`}>
                              <span className="ac-icon">
                                <Icon aria-hidden={true} />
                              </span>
                              <div className="ac-text">
                                <strong>
                                  {item.label}
                                  {item.kind === "FEATURE" && <em className="ac-kind">Levels</em>}
                                  {own && <em className="ac-own">Custom</em>}
                                </strong>
                                <small>{item.detail}</small>
                                <span className="ac-effect">{saving === item.key ? "Saving…" : choice?.detail}</span>
                              </div>
                              <div className="ac-control">
                                <LooplessSelect
                                  value={value}
                                  disabled={saving !== null}
                                  onValueChange={(next) => void save(item, next)}
                                  ariaLabel={`${item.label} for ${person?.name ?? `all ${ROLE_WORD[role]}`}`}
                                  options={item.choices.map((entry) => ({ value: entry.value, label: entry.label }))}
                                />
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
                            </article>
                          );
                        })}
                    </section>
                  ))}

                  {person && role !== "CLIENT" && <StaffClientAccess personId={person.id} personName={person.name} />}
                </div>

                <aside className="ac-preview" aria-label="What their sidebar shows">
                  <h3>Their sidebar</h3>
                  <p>{person ? person.name : `Every ${ONE[role]}`} sees:</p>
                  <ul>
                    <li>
                      <Gauge aria-hidden="true" /> Dashboard
                    </li>
                    {items.map((item) => {
                      const value = valueOf(item);
                      const Icon = ICONS[item.key] ?? Gauge;
                      const level =
                        tone(item, value) === "view"
                          ? item.choices.find((entry) => entry.value === value)?.label
                          : null;
                      return (
                        <li key={item.key} className={HIDDEN.has(value) ? "off" : undefined}>
                          <Icon aria-hidden={true} /> {item.label}
                          {level && <em>{level}</em>}
                        </li>
                      );
                    })}
                    <li>
                      <UserRound aria-hidden="true" /> Profile
                    </li>
                  </ul>
                </aside>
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
  { value: "", label: "No access", detail: "Sees only tasks assigned to them." },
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
      const label = LEVELS.find((item) => item.value === level)?.label ?? "No access";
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
    <section className="ac-group ac-clients" aria-label="Client access">
      <Toast message={notice} onClose={() => setNotice("")} />
      <h3>
        <KeyRound aria-hidden="true" /> Clients
      </h3>
      <p className="ac-clients-intro">
        Which clients&apos; work {personName} can see, work on or add videos for.
        {data && ` ${levels.size} of ${data.clients.length} clients.`}
      </p>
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
              <article key={client.id} className={`ac-row ${level ? "on" : "off"}`}>
                <span className="ac-icon letter">{initials(client.name)}</span>
                <div className="ac-text">
                  <strong>
                    {client.name}
                    {level && <em className={`client-access-level ${level.toLowerCase()}`}>{info.label}</em>}
                  </strong>
                  <small>{client.code}</small>
                  <span className="ac-effect">{saving === client.id ? "Saving…" : info.detail}</span>
                </div>
                <div className="ac-control">
                  <LooplessSelect
                    value={level}
                    disabled={saving === client.id}
                    onValueChange={(value) => void change(client.id, client.name, value)}
                    ariaLabel={`${personName}'s access to ${client.name}`}
                    options={LEVELS.map((item) => ({ value: item.value, label: item.label }))}
                  />
                </div>
              </article>
            );
          })}
          {clients.length === 0 && <p className="ac-empty">No clients match this search.</p>}
        </>
      )}
    </section>
  );
}
