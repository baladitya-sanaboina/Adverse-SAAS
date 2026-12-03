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
  LockKeyhole,
  Mail,
  Megaphone,
  MessagesSquare,
  NotebookTabs,
  ReceiptText,
  RotateCcw,
  Search,
  UserRound,
  UsersRound,
} from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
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
        description="Choose which pages and features managers, employees and clients get: for everyone in a role, or just one person."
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
                    {item.label}
                    <em>{item.people.length}</em>
                  </button>
                ))}
              </nav>

              <div className="ac-layout">
                <aside className="ac-people" aria-label={`Choose ${ROLE_WORD[role]}`}>
                  <button
                    type="button"
                    className={`ac-person${selected === "" ? " active" : ""}`}
                    onClick={() => setSelected("")}
                  >
                    <b className="everyone">
                      <UsersRound aria-hidden="true" />
                    </b>
                    <span>
                      <strong>Everyone</strong>
                      <small>Default for all {ROLE_WORD[role]}</small>
                    </span>
                  </button>
                  {current.people.length > 0 && <p className="ac-people-label">Or one person</p>}
                  {current.people.length > 6 && (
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
                          <small>
                            {changes > 0
                              ? `${changes} own setting${changes === 1 ? "" : "s"}`
                              : item.code || item.email}
                          </small>
                        </span>
                      </button>
                    );
                  })}
                </aside>

                <div className="ac-main">
                  <header className="ac-head">
                    <div>
                      <h2>{person ? person.name : `All ${ROLE_WORD[role]}`}</h2>
                      <p>
                        {person
                          ? custom
                            ? `Follows the default for all ${ROLE_WORD[role]}, except ${custom} own setting${custom === 1 ? "" : "s"}.`
                            : `Follows the default for all ${ROLE_WORD[role]}.`
                          : `Applies to every ${ONE[role]} without their own setting, and to new ones.`}{" "}
                        <span className="ac-count">
                          {visible.length} of {items.length} on
                        </span>
                      </p>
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
                    </section>
                  ))}

                  {person && role !== "CLIENT" && <StaffClientAccess personId={person.id} personName={person.name} />}
                </div>

                <aside className="ac-preview" aria-label="What their sidebar shows">
                  <h3>
                    <LockKeyhole aria-hidden="true" /> Their sidebar
                  </h3>
                  <ul>
                    <li>
                      <Gauge aria-hidden="true" /> Dashboard
                    </li>
                    {items
                      .filter((item) => !HIDDEN.has(valueOf(item)))
                      .map((item) => {
                        const value = valueOf(item);
                        const Icon = ICONS[item.key] ?? Gauge;
                        const top = item.choices[item.choices.length - 1]?.value;
                        const level =
                          item.kind === "FEATURE" && value !== top
                            ? item.choices.find((entry) => entry.value === value)?.label
                            : null;
                        return (
                          <li key={item.key}>
                            <Icon aria-hidden={true} /> {item.label}
                            {level && <em>{level}</em>}
                          </li>
                        );
                      })}
                    <li>
                      <UserRound aria-hidden="true" /> Profile
                    </li>
                  </ul>
                  {items.some((item) => HIDDEN.has(valueOf(item))) && (
                    <p>
                      Hidden:{" "}
                      {items
                        .filter((item) => HIDDEN.has(valueOf(item)))
                        .map((item) => item.label)
                        .join(", ")}
                    </p>
                  )}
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
    <section className="ac-group ac-clients" aria-label="Client access">
      <Toast message={notice} onClose={() => setNotice("")} />
      <h3>
        <KeyRound aria-hidden="true" /> Clients they work on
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
    </section>
  );
}
