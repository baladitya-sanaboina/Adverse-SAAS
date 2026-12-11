// Copy of frontend/shared/calendar/content-calendar.tsx (the Client app has no shared alias). Keep in sync.
"use client";

/*
 * Content calendar (Phase 13, owner decision 2026-11-14). The client plans what to shoot and post
 * on which day and ticks Recorded, Script, Instagram and YouTube; "Edited" ticks itself when the
 * linked task is approved. The Admin sees every client's entries, can change anything and creates
 * the task for an entry. Used by the Admin and Client apps (the Client app has a copy).
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  ClipboardPlus,
  ExternalLink,
  FileText,
  Maximize2,
  Minimize2,
  Table2,
  Paperclip,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Video,
  X,
} from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { useLiveRefresh } from "@/lib/realtime";
import { CalendarSheet, RECORDING_OPTIONS } from "./calendar-sheet";
import { CalendarPlanDialog } from "@loopless-shared/calendar/calendar-plan-dialog";
import { MeetingCard, localDay, meetingTime, useMeetings } from "./meetings";
import { useMyAccess } from "@/lib/use-my-access";
import "@/styles/content-calendar.css";
import { OrbitLoader } from "@/components/loader/orbit-loader";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { Toast } from "@/components/feedback/toast";

// STAFF: a manager or employee with access to some clients (owner request 2026-11-26). They see
// those clients' calendars and, with Create access, add videos whose tickets are theirs.
type Role = "ADMIN" | "CLIENT" | "STAFF";
type TaskStatus =
  | "PENDING"
  | "ASSIGNED"
  | "IN_PROGRESS"
  | "SUBMITTED"
  | "REVIEW"
  | "APPROVED"
  | "COMPLETED"
  | "CANCELLED";

export type CalendarEntry = {
  id: string;
  client: { id: string; name: string; code: string };
  service?: { id: string; name: string } | null;
  entry_date: string;
  title: string;
  reference_url: string;
  script_url: string;
  video_url?: string;
  pdf_url: string;
  notes: string;
  no_post: boolean;
  recorded: boolean;
  script_ready: boolean;
  posted_instagram: boolean;
  posted_youtube: boolean;
  caption?: string;
  thumbnail_url?: string;
  instagram_post_url?: string;
  youtube_post_url?: string;
  edited: boolean;
  edited_manual: boolean;
  script: { file_name: string; size_bytes: number } | null;
  /** delivered_url: the finished video's link, or "N/A", given at submission (2026-12-02). */
  task: { id: string; code: string; title: string; status: TaskStatus; delivered_url?: string | null } | null;
  // Added by a manager or employee: shown in the team colour (owner request 2026-11-26).
  added_by_team?: boolean;
  created_by_name: string;
  created_at: string;
  updated_at: string;
};

type Tick = "recorded" | "script_ready" | "edited" | "posted_instagram" | "posted_youtube";

const TICKS: { key: Tick; label: string; short: string }[] = [
  { key: "recorded", label: "Recorded", short: "R" },
  { key: "script_ready", label: "Script", short: "S" },
  { key: "edited", label: "Edited", short: "E" },
  { key: "posted_instagram", label: "Instagram", short: "I" },
  { key: "posted_youtube", label: "YouTube", short: "Y" },
];

const STATUS_TEXT: Record<TaskStatus, string> = {
  PENDING: "Pending",
  ASSIGNED: "Assigned",
  IN_PROGRESS: "In progress",
  SUBMITTED: "Submitted",
  REVIEW: "In review",
  APPROVED: "Approved",
  COMPLETED: "Completed",
  CANCELLED: "Cancelled",
};

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/* ------------------------------------------------------------------ dates (local, YYYY-MM-DD) */

function iso(day: Date): string {
  return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
}

function parse(value: string): Date {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year, month - 1, day);
}

function addDays(day: Date, count: number): Date {
  const next = new Date(day);
  next.setDate(next.getDate() + count);
  return next;
}

/** Monday-first grid covering the whole month. */
function monthGrid(month: Date): Date[] {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const start = addDays(first, -((first.getDay() + 6) % 7));
  const last = new Date(month.getFullYear(), month.getMonth() + 1, 0);
  const end = addDays(last, 6 - ((last.getDay() + 6) % 7));
  const days: Date[] = [];
  for (let day = start; day <= end; day = addDays(day, 1)) days.push(day);
  return days;
}

function longDate(value: string): string {
  return parse(value).toLocaleDateString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/* ------------------------------------------------------------------ requests */

export type ServiceOption = { id: string; name: string; code: string };

/** Services to pick for a video (owner request 2026-11-20), the client's most used first. */
export function useCalendarServices(base: string, role: Role, clientId: string): ServiceOption[] {
  const [services, setServices] = useState<{ key: string; items: ServiceOption[] }>({ key: "", items: [] });
  const key = role === "CLIENT" ? "mine" : clientId;
  useEffect(() => {
    if (!key) return;
    let live = true;
    const url = role === "CLIENT" ? `${base}/services` : `${base}/services?client_id=${encodeURIComponent(key)}`;
    fetch(url, { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : []))
      .then((items: ServiceOption[]) => live && setServices({ key, items: Array.isArray(items) ? items : [] }))
      .catch(() => live && setServices({ key, items: [] }));
    return () => {
      live = false;
    };
  }, [base, key, role]);
  return services.key === key ? services.items : [];
}

async function send<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { cache: "no-store", ...init });
  if (response.status === 204) return undefined as T;
  const body = (await response.json().catch(() => ({}))) as { detail?: unknown };
  if (!response.ok) {
    const detail = body.detail;
    const text =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail) && detail[0] && typeof detail[0] === "object" && "msg" in detail[0]
          ? String((detail[0] as { msg: string }).msg).replace(/^Value error, /, "")
          : response.status >= 502 && response.status <= 504
            ? "Adverse is updating. Please try again in a minute."
            : "Something went wrong. Please try again.";
    throw new Error(text);
  }
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

/* ------------------------------------------------------------------ page */

export function ContentCalendarPage({ role }: { role: Role }) {
  const base =
    role === "ADMIN"
      ? "/api/company/calendar"
      : role === "STAFF"
        ? "/api/workspace/content-calendar"
        : "/api/client-portal/calendar";
  const staff = role === "STAFF";
  const today = iso(new Date());
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [view, setView] = useState<"sheet" | "month">("sheet");
  // Full screen (owner request 2026-12-08): the calendar covers the whole app; Escape leaves.
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !document.querySelector(".cal-dialog, .confirm-dialog")) setFull(false);
    };
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
    };
  }, [full]);
  const [selectedDay, setSelectedDay] = useState(today);
  const [clientFilter, setClientFilter] = useState("");
  const sheetServices = useCalendarServices(base, role, clientFilter);
  // Access Control (owner request 2026-12-03): View sees only, Edit changes but adds nothing,
  // Create does everything. The server refuses the rest; this only hides the buttons.
  const access = useMyAccess();
  const level = role === "ADMIN" ? "CREATE" : (access["feature.content_calendar"] ?? "CREATE");
  const mayAdd = level === "CREATE";
  const mayEdit = level !== "VIEW";
  // Filters (owner request 2026-11-15).
  const [search, setSearch] = useState("");
  const [progress, setProgress] = useState("");
  const [videoState, setVideoState] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [clients, setClients] = useState<{ id: string; name: string }[]>([]);
  // STAFF: the clients they may add videos for (Create access).
  const [createClients, setCreateClients] = useState<Set<string>>(() => new Set());
  const [noAccess, setNoAccess] = useState(false);
  const [entries, setEntries] = useState<CalendarEntry[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const recordingWrites = useRef(Promise.resolve());
  const recordingNeedsRefresh = useRef(false);
  const [editor, setEditor] = useState<{ entry: CalendarEntry | null; date: string } | null>(null);
  const [showPlan, setShowPlan] = useState(false);

  const grid = useMemo(() => monthGrid(month), [month]);
  const start = iso(grid[0]);
  const end = iso(grid[grid.length - 1]);
  // Meetings from chats show on the calendar too (owner request 2026-11-14).
  const meetings = useMeetings(start, end);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const clock = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(clock);
  }, []);
  const meetingsByDay = useMemo(() => {
    const map = new Map<string, typeof meetings>();
    meetings.forEach((meeting) =>
      map.set(localDay(meeting.starts_at), [...(map.get(localDay(meeting.starts_at)) ?? []), meeting]),
    );
    return map;
  }, [meetings]);

  const load = useCallback(async () => {
    setError("");
    try {
      // The sheet shows every row like the owner's Google Sheet; the month view only its weeks.
      const params = new URLSearchParams(view === "month" ? { start, end } : {});
      if (role !== "CLIENT" && clientFilter) params.set("client_id", clientFilter);
      const result = await send<{ items: CalendarEntry[] }>(`${base}?${params}`);
      setEntries(result.items);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to load the calendar.");
    }
  }, [base, start, end, clientFilter, role, view]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  useLiveRefresh(["calendar.", "task."], () => void load());

  // Refresh button (owner request 2026-12-02): reload rows and ticks on demand.
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  useEffect(() => {
    if (role === "STAFF") {
      void send<{ items: { client: { id: string; name: string }; level: string }[] }>("/api/workspace/client-access")
        .then((result) => {
          setClients(result.items.map((item) => item.client));
          setCreateClients(
            new Set(result.items.filter((item) => item.level === "CREATE").map((item) => item.client.id)),
          );
          setNoAccess(result.items.length === 0);
        })
        .catch(() => setClients([]));
      return;
    }
    if (role !== "ADMIN") return;
    void send<{ items: { id: string; name: string; status: string }[] }>("/api/company/clients?page_size=100")
      .then((result) => setClients(result.items.map((item) => ({ id: item.id, name: item.name }))))
      .catch(() => setClients([]));
  }, [role]);

  // ?entry=<id> (from a notification) opens that entry once it is loaded.
  useEffect(() => {
    if (!entries || !mayEdit || role === "STAFF") return;
    const wanted = new URLSearchParams(window.location.search).get("entry");
    if (!wanted) return;
    const found = entries.find((item) => item.id === wanted);
    if (found) {
      const timer = window.setTimeout(() => {
        setEditor({ entry: found, date: found.entry_date });
        window.history.replaceState(null, "", window.location.pathname);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [entries, mayEdit, role]);

  const shown = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (entries ?? []).filter((entry) => {
      if (!entry.title && !entry.notes) return true; // a row just added stays visible
      if (term && ![entry.title, entry.notes, entry.client.name].some((text) => text.toLowerCase().includes(term)))
        return false;
      if (from && entry.entry_date < from) return false;
      if (to && entry.entry_date > to) return false;
      const posted = entry.posted_instagram || entry.posted_youtube;
      if (progress === "not-recorded" && (entry.no_post || entry.recorded)) return false;
      if (progress === "recorded" && !entry.recorded) return false;
      if (progress === "script" && !entry.script_ready) return false;
      if (progress === "edited" && !entry.edited) return false;
      if (progress === "posted" && !posted) return false;
      if (progress === "not-posted" && (entry.no_post || posted)) return false;
      if (progress === "no-post" && !entry.no_post) return false;
      const status = entry.task?.status;
      if (videoState === "none" && entry.task) return false;
      if (videoState === "working" && !(status && !["APPROVED", "COMPLETED", "CANCELLED"].includes(status)))
        return false;
      if (videoState === "approved" && !(status === "APPROVED" || status === "COMPLETED")) return false;
      return true;
    });
  }, [entries, search, from, to, progress, videoState]);
  const filtering = Boolean(search || from || to || progress || videoState);
  const clearFilters = () => {
    setSearch("");
    setProgress("");
    setVideoState("");
    setFrom("");
    setTo("");
  };

  const byDay = useMemo(() => {
    const map = new Map<string, CalendarEntry[]>();
    for (const entry of shown) map.set(entry.entry_date, [...(map.get(entry.entry_date) ?? []), entry]);
    return map;
  }, [shown]);

  const monthKey = iso(month).slice(0, 7);
  const inMonth = shown.filter(
    (entry) => !entry.no_post && (view === "sheet" || entry.entry_date.startsWith(monthKey)),
  );
  const totals = {
    planned: inMonth.length,
    recorded: inMonth.filter((entry) => entry.recorded).length,
    edited: inMonth.filter((entry) => entry.edited).length,
    posted: inMonth.filter((entry) => entry.posted_instagram || entry.posted_youtube).length,
  };

  function setRecording(selection: CalendarEntry[], recorded: boolean, singleEntry = false) {
    if (staff || !mayEdit) return;
    const ids = new Set(selection.map((entry) => entry.id));
    setEntries((current) => current?.map((entry) => (ids.has(entry.id) ? { ...entry, recorded } : entry)) ?? null);
    // Keep the first click and any following fill in the order the user made them.
    const done: Promise<void> = recordingWrites.current.then(async () => {
      try {
        if (singleEntry) {
          const saved = await send<CalendarEntry>(`${base}/${selection[0].id}`, json("PATCH", { recorded }));
          setEntries(
            (current) =>
              current?.map((item) => (item.id === saved.id ? { ...saved, recorded: item.recorded } : item)) ?? null,
          );
        } else {
          await send<void>(`${base}/recording`, json("PATCH", { entry_ids: [...ids], recorded }));
        }
      } catch (reason) {
        recordingNeedsRefresh.current = true;
        setNotice(reason instanceof Error ? reason.message : "Could not save the recording status.");
      }
      if (recordingWrites.current === done && recordingNeedsRefresh.current) {
        recordingNeedsRefresh.current = false;
        void load();
      }
    });
    recordingWrites.current = done;
  }

  async function toggle(entry: CalendarEntry, key: Tick) {
    if (key === "recorded") {
      setRecording([entry], !entry.recorded, true);
      return;
    }
    const field = key === "edited" ? "edited_manual" : key;
    const value = key === "edited" ? !entry.edited_manual : !entry[key];
    // Optimistic: flip it now, put the saved version back when the server answers.
    setEntries((current) =>
      (current ?? []).map((item) =>
        item.id === entry.id
          ? {
              ...item,
              [field]: value,
              ...(key === "edited"
                ? { edited: value || item.task?.status === "APPROVED" || item.task?.status === "COMPLETED" }
                : {}),
            }
          : item,
      ),
    );
    try {
      const saved = await send<CalendarEntry>(`${base}/${entry.id}`, json("PATCH", { [field]: value }));
      setEntries(
        (current) =>
          current?.map((item) => (item.id === saved.id ? { ...saved, recorded: item.recorded } : item)) ?? null,
      );
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : "Could not save that tick.");
      void load();
    }
  }

  function saved(entry: CalendarEntry, message: string) {
    setEntries((current) => {
      const list = (current ?? []).filter((item) => item.id !== entry.id);
      return [...list, entry].sort((a, b) => a.entry_date.localeCompare(b.entry_date));
    });
    setNotice(message);
  }

  function removed(id: string) {
    setEntries((current) => (current ?? []).filter((item) => item.id !== id));
    setEditor(null);
    setNotice("Entry deleted.");
  }

  const dayEntries = byDay.get(selectedDay) ?? [];
  const clientName =
    role !== "CLIENT"
      ? (clients.find((item) => item.id === clientFilter)?.name ?? "All clients")
      : (entries?.[0]?.client.name ?? "My");
  const canCreate = mayAdd && (!staff || createClients.size > 0);
  const openEntry = (entry: CalendarEntry) => {
    if (!staff && mayEdit) setEditor({ entry, date: entry.entry_date });
  };

  async function editField(
    entry: CalendarEntry,
    field: "title" | "reference_url" | "script_url" | "pdf_url" | "notes" | "entry_date",
    value: string,
  ) {
    try {
      const saved = await send<CalendarEntry>(`${base}/${entry.id}`, json("PATCH", { [field]: value }));
      setEntries(
        (current) =>
          current?.map((item) => (item.id === saved.id ? { ...saved, recorded: item.recorded } : item)) ?? null,
      );
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : "Could not save that cell.");
    }
  }

  async function addRow(values: {
    entry_date: string;
    title: string;
    no_post: boolean;
    service_id: string;
    recorded?: boolean;
  }): Promise<boolean> {
    try {
      const { service_id, ...rest } = values;
      const fields = { ...rest, ...(service_id && !values.no_post ? { service_id } : {}) };
      const body = role !== "CLIENT" ? { ...fields, client_id: clientFilter } : fields;
      const created = await send<CalendarEntry>(base, json("POST", body));
      saved(
        created,
        created.task
          ? `Row added. Ticket ${role !== "CLIENT" ? created.task.code + " " : ""}created${staff ? " and assigned to you" : ""}.`
          : "Row added.",
      );
      return true;
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : "Could not add the row.");
      return false;
    }
  }

  const monthLabel = month.toLocaleDateString("en-IN", { month: "long", year: "numeric" });

  return (
    <>
      <DashboardHero
        title=""
        highlight="Content Calendar"
        description={
          role === "ADMIN"
            ? "Every client's plan by date. Turn an idea into a task in one step; Edited ticks itself when you approve the video."
            : staff
              ? "The plans of the clients you work on. With Create access, add a video: it goes into the client's calendar and the ticket is yours."
              : "Plan what to shoot and post on which day. Tick each step as it happens; Edited ticks itself when your video is approved."
        }
        compact
      />
      <div className="dash-content">
        <section className={`cal-page${full ? " fullscreen" : ""}`} aria-live="polite">
          <div className="cal-toolbar">
            {view === "sheet" ? (
              <div className="cal-month-nav">
                <h2 className="cal-sheet-heading">{clientName} Content Calendar</h2>
              </div>
            ) : (
              <div className="cal-month-nav">
                <button
                  type="button"
                  className="cal-icon-button"
                  aria-label="Previous month"
                  onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}
                >
                  <ChevronLeft />
                </button>
                <h2>{monthLabel}</h2>
                <button
                  type="button"
                  className="cal-icon-button"
                  aria-label="Next month"
                  onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}
                >
                  <ChevronRight />
                </button>
                <button
                  type="button"
                  className="cal-btn"
                  onClick={() => {
                    const now = new Date();
                    setMonth(new Date(now.getFullYear(), now.getMonth(), 1));
                    setSelectedDay(today);
                  }}
                >
                  Today
                </button>
              </div>
            )}
            <div className="cal-toolbar-actions">
              {role !== "CLIENT" && (
                <div className="cal-client-filter">
                  <LooplessSelect
                    value={clientFilter}
                    onValueChange={setClientFilter}
                    ariaLabel="Filter by client"
                    options={[
                      { value: "", label: "All clients" },
                      ...clients.map((item) => ({ value: item.id, label: item.name })),
                    ]}
                  />
                </div>
              )}
              <button
                type="button"
                className="cal-btn"
                onClick={() => void refresh()}
                disabled={refreshing}
                aria-label="Refresh the calendar"
                title="Refresh"
              >
                <RefreshCw className={refreshing ? "spin" : undefined} /> Refresh
              </button>
              <button
                type="button"
                className="cal-btn"
                aria-pressed={full}
                onClick={() => setFull((value) => !value)}
                title={full ? "Exit full screen (Esc)" : "Full screen"}
              >
                {full ? <Minimize2 /> : <Maximize2 />} {full ? "Exit full screen" : "Full screen"}
              </button>
              <div className="cal-view-toggle" role="group" aria-label="View">
                <button
                  type="button"
                  className={view === "sheet" ? "active" : undefined}
                  aria-pressed={view === "sheet"}
                  onClick={() => setView("sheet")}
                >
                  <Table2 /> Sheet
                </button>
                <button
                  type="button"
                  className={view === "month" ? "active" : undefined}
                  aria-pressed={view === "month"}
                  onClick={() => setView("month")}
                >
                  <CalendarDays /> Month
                </button>
              </div>
              {canCreate && view === "sheet" && (
                <button type="button" className="cal-btn" onClick={() => setShowPlan(true)}>
                  <ClipboardPlus /> Bulk plan
                </button>
              )}
              {canCreate && (
                <button
                  type="button"
                  className="cal-btn primary"
                  onClick={() =>
                    setEditor({ entry: null, date: selectedDay.startsWith(monthKey) ? selectedDay : iso(month) })
                  }
                >
                  <Plus /> {staff ? "Add video" : "Add entry"}
                </button>
              )}
            </div>
          </div>

          <div className="cal-filters" role="search" aria-label="Filter the calendar">
            <label className="cal-filter-search">
              <Search aria-hidden="true" />
              <input
                type="search"
                value={search}
                placeholder={role !== "CLIENT" ? "Search title, notes or client" : "Search title or notes"}
                aria-label="Search the calendar"
                onChange={(event) => setSearch(event.target.value)}
              />
            </label>
            <LooplessSelect
              value={progress}
              onValueChange={setProgress}
              ariaLabel="Filter by progress"
              options={[
                { value: "", label: "Any progress" },
                { value: "not-recorded", label: "Not recorded yet" },
                { value: "recorded", label: "Recorded" },
                { value: "script", label: "Script ready" },
                { value: "edited", label: "Edited" },
                { value: "posted", label: "Posted" },
                { value: "not-posted", label: "Not posted yet" },
                { value: "no-post", label: "No-post days" },
              ]}
            />
            <LooplessSelect
              value={videoState}
              onValueChange={setVideoState}
              ariaLabel="Filter by video"
              options={[
                { value: "", label: "Any video status" },
                { value: "none", label: "No video yet" },
                { value: "working", label: "Video in production" },
                { value: "approved", label: "Video approved" },
              ]}
            />
            <label className="cal-filter-date">
              <span>From</span>
              <LooplessDate value={from} onValueChange={setFrom} ariaLabel="From" max={to || undefined} />
            </label>
            <label className="cal-filter-date">
              <span>To</span>
              <LooplessDate value={to} onValueChange={setTo} ariaLabel="To" min={from || undefined} />
            </label>
            {filtering && (
              <button type="button" className="cal-btn" onClick={clearFilters}>
                <X /> Clear · {shown.length} of {entries?.length ?? 0}
              </button>
            )}
          </div>

          <dl className="cal-totals" aria-label={view === "sheet" ? "Summary" : `${monthLabel} summary`}>
            <div>
              <dt>Planned</dt>
              <dd>{totals.planned}</dd>
            </div>
            <div>
              <dt>Recorded</dt>
              <dd>{totals.recorded}</dd>
            </div>
            <div>
              <dt>Edited</dt>
              <dd>{totals.edited}</dd>
            </div>
            <div>
              <dt>Posted</dt>
              <dd>{totals.posted}</dd>
            </div>
          </dl>
          {shown.some((entry) => entry.added_by_team) && (
            <p className="cal-team-legend">
              <i aria-hidden="true" /> Added by the {role === "CLIENT" ? "agency" : "team"} (a manager or employee)
            </p>
          )}

          <Toast message={notice} onClose={() => setNotice("")} />

          {noAccess ? (
            <div className="cal-state">
              <strong>No client calendars yet</strong>
              <span>The admin has not given you access to any client. Ask them in Chat.</span>
            </div>
          ) : error ? (
            <div className="cal-state" role="alert">
              <strong>{error}</strong>
              <button type="button" className="cal-btn" onClick={() => void load()}>
                <RefreshCw /> Retry
              </button>
            </div>
          ) : entries === null ? (
            <div className="cal-state">
              <OrbitLoader size={56} label="Loading the calendar" />
            </div>
          ) : view === "sheet" ? (
            <CalendarSheet
              role={role}
              title={`${clientName} Content Calendar`}
              entries={shown}
              showClient={role !== "CLIENT" && !clientFilter}
              canAdd={
                mayAdd && (role === "CLIENT" || (staff ? createClients.has(clientFilter) : Boolean(clientFilter)))
              }
              onToggle={(entry, key) =>
                mayEdit ? void toggle(entry, key) : setNotice("Your Content Calendar access is view only.")
              }
              onRecordingFill={!staff && mayEdit ? setRecording : undefined}
              onEdit={(entry, field, value) =>
                mayEdit ? void editField(entry, field, value) : setNotice("Your Content Calendar access is view only.")
              }
              onAdd={addRow}
              services={sheetServices}
              onOpen={openEntry}
            />
          ) : (
            <div className="cal-month-layout">
              <div className="cal-grid" role="grid" aria-label={monthLabel}>
                {WEEKDAYS.map((name) => (
                  <span key={name} className="cal-weekday" role="columnheader">
                    {name}
                  </span>
                ))}
                {grid.map((day) => {
                  const key = iso(day);
                  const items = byDay.get(key) ?? [];
                  const outside = day.getMonth() !== month.getMonth();
                  return (
                    <div
                      key={key}
                      role="gridcell"
                      className={`cal-day${outside ? " outside" : ""}${key === today ? " today" : ""}${key === selectedDay ? " selected" : ""}`}
                    >
                      <button
                        type="button"
                        className="cal-day-number"
                        aria-label={`${longDate(key)}, ${items.length} entries`}
                        onClick={() => setSelectedDay(key)}
                      >
                        {day.getDate()}
                        {(items.length > 0 || meetingsByDay.has(key)) && (
                          <i aria-hidden="true" className="cal-day-dot" />
                        )}
                      </button>
                      <div className="cal-day-items">
                        {(meetingsByDay.get(key) ?? []).slice(0, 1).map((meeting) => (
                          <button
                            key={meeting.id}
                            type="button"
                            className="cal-chip meeting"
                            onClick={() => setSelectedDay(key)}
                            title={meeting.title}
                          >
                            <strong>
                              {meetingTime(meeting)} {meeting.title}
                            </strong>
                          </button>
                        ))}
                        {items.slice(0, 3).map((entry) => (
                          <button
                            key={entry.id}
                            type="button"
                            className={`cal-chip${entry.no_post ? " no-post" : ""}${entry.edited ? " edited" : ""}${entry.added_by_team ? " team" : ""}`}
                            onClick={() => {
                              setSelectedDay(key);
                              openEntry(entry);
                            }}
                            title={
                              entry.added_by_team ? `${entry.title} · added by ${entry.created_by_name}` : entry.title
                            }
                          >
                            <strong>{entry.no_post ? "No post" : entry.title}</strong>
                            {role !== "CLIENT" && <small>{entry.client.name}</small>}
                            {!entry.no_post && (
                              <span className="cal-chip-ticks" aria-hidden="true">
                                {TICKS.map((tick) => (
                                  <i key={tick.key} className={entry[tick.key] ? "on" : undefined} />
                                ))}
                              </span>
                            )}
                          </button>
                        ))}
                        {items.length > 3 && (
                          <button type="button" className="cal-more" onClick={() => setSelectedDay(key)}>
                            +{items.length - 3} more
                          </button>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              <aside className="cal-agenda" aria-label={`Entries on ${longDate(selectedDay)}`}>
                <header>
                  <div>
                    <span>SELECTED DAY</span>
                    <h3>{longDate(selectedDay)}</h3>
                  </div>
                  {canCreate && (
                    <button
                      type="button"
                      className="cal-icon-button"
                      aria-label="Add an entry on this day"
                      onClick={() => setEditor({ entry: null, date: selectedDay })}
                    >
                      <Plus />
                    </button>
                  )}
                </header>
                {(meetingsByDay.get(selectedDay) ?? []).length > 0 && (
                  <ul>
                    {(meetingsByDay.get(selectedDay) ?? []).map((meeting) => (
                      <li key={meeting.id}>
                        <MeetingCard meeting={meeting} now={now} />
                      </li>
                    ))}
                  </ul>
                )}
                {dayEntries.length === 0 ? (
                  <p className="cal-empty">
                    {canCreate ? "Nothing planned. Add an idea for this day." : "Nothing planned."}
                  </p>
                ) : (
                  <ul>
                    {dayEntries.map((entry) => (
                      <li key={entry.id}>
                        <EntryCard
                          entry={entry}
                          role={role}
                          onOpen={() => openEntry(entry)}
                          onToggle={(key) => void toggle(entry, key)}
                        />
                      </li>
                    ))}
                  </ul>
                )}
              </aside>
            </div>
          )}
        </section>
      </div>

      {showPlan && (
        <CalendarPlanDialog
          role={role}
          base={base}
          clients={staff ? clients.filter((item) => createClients.has(item.id)) : clients}
          defaultClient={!staff || createClients.has(clientFilter) ? clientFilter : ""}
          initialDate={selectedDay}
          send={send}
          onClose={() => setShowPlan(false)}
          onSaved={(count) => {
            setShowPlan(false);
            setNotice(`${count} ${count === 1 ? "video" : "videos"} added to the calendar with linked tasks.`);
            void load();
          }}
        />
      )}
      {editor && (
        <EntryDialog
          role={role}
          base={base}
          entry={editor.entry}
          date={editor.date}
          clients={staff ? clients.filter((item) => createClients.has(item.id)) : clients}
          defaultClient={!staff || createClients.has(clientFilter) ? clientFilter : ""}
          allowDelete={mayAdd}
          onClose={() => setEditor(null)}
          onSaved={(entry, message) => {
            // Saved: say so and close the box (owner request 2026-12-02).
            saved(entry, `✓ ${message}`);
            setEditor(null);
          }}
          onCreated={(entry) => {
            saved(entry, "Entry added.");
            setSelectedDay(entry.entry_date);
            setEditor(null);
          }}
          onDeleted={removed}
        />
      )}
    </>
  );
}

/* ------------------------------------------------------------------ pieces */

function TickBox({
  entry,
  tick,
  label,
  role,
  onToggle,
}: {
  entry: CalendarEntry;
  tick: Tick;
  label: string;
  role: Role;
  onToggle: () => void;
}) {
  const automatic = tick === "edited" && role === "CLIENT";
  const viewOnly = role === "STAFF";
  const checked = entry[tick];
  return (
    <button
      type="button"
      role="checkbox"
      aria-checked={checked}
      aria-label={`${label}: ${entry.title}`}
      title={automatic ? "Ticks itself when your video is approved" : viewOnly ? `${label} (view only)` : label}
      className={`cal-tick${checked ? " on" : ""}${automatic ? " auto" : ""}`}
      disabled={automatic || viewOnly}
      onClick={onToggle}
    >
      <svg viewBox="0 0 16 16" aria-hidden="true">
        <path d="M3.5 8.5l3 3 6-7" />
      </svg>
    </button>
  );
}

function TaskBadge({ task, role }: { task: NonNullable<CalendarEntry["task"]>; role: Role }) {
  const done = task.status === "APPROVED" || task.status === "COMPLETED";
  const body = (
    <>
      {role !== "CLIENT" ? `${task.code} · ` : ""}
      {done ? "Edited" : STATUS_TEXT[task.status]}
    </>
  );
  const className = `cal-task-badge${done ? " done" : task.status === "CANCELLED" ? " cancelled" : ""}`;
  return role !== "CLIENT" ? (
    <Link href={`/tasks?task=${task.id}`} className={className}>
      {body}
    </Link>
  ) : (
    <span className={className}>
      {task.status === "PENDING" ? "Ticket raised" : task.status === "ASSIGNED" ? "In production" : body}
    </span>
  );
}

function createTaskHref(entry: CalendarEntry): string {
  const notes = [entry.notes, entry.reference_url ? `Reference: ${entry.reference_url}` : ""]
    .filter(Boolean)
    .join("\n\n");
  const params = new URLSearchParams({
    mode: "create",
    client: entry.client.id,
    title: entry.title,
    description: notes,
    due: entry.entry_date,
    calendar: entry.id,
    recorded: String(entry.recorded),
  });
  return `/tasks?${params}`;
}

function CreateTaskLink({ entry }: { entry: CalendarEntry }) {
  return (
    <Link href={createTaskHref(entry)} className="cal-create-task">
      <ClipboardPlus /> Create task
    </Link>
  );
}

function EntryCard({
  entry,
  role,
  onOpen,
  onToggle,
}: {
  entry: CalendarEntry;
  role: Role;
  onOpen: () => void;
  onToggle: (key: Tick) => void;
}) {
  return (
    <article
      className={`cal-card${entry.no_post ? " no-post" : ""}${entry.added_by_team ? " team" : ""}`}
      title={entry.added_by_team ? `Added by ${entry.created_by_name} (team)` : undefined}
    >
      <button type="button" className="cal-card-title" onClick={onOpen}>
        {role !== "CLIENT" && <small>{entry.client.name}</small>}
        <strong>{entry.no_post ? "No post day" : entry.title}</strong>
      </button>
      {!entry.no_post && (
        <div className="cal-card-ticks">
          {TICKS.map((tick) => (
            <label key={tick.key} className="cal-card-tick">
              <TickBox
                entry={entry}
                tick={tick.key}
                label={tick.label}
                role={role}
                onToggle={() => onToggle(tick.key)}
              />
              <span>{tick.label}</span>
            </label>
          ))}
        </div>
      )}
      <div className="cal-card-foot">
        {entry.reference_url && (
          <a href={entry.reference_url} target="_blank" rel="noreferrer noopener">
            <ExternalLink /> Reference
          </a>
        )}
        {entry.script_url && (
          <a href={entry.script_url} target="_blank" rel="noreferrer noopener">
            <Paperclip /> Script
          </a>
        )}
        {entry.video_url && (
          <a href={entry.video_url} target="_blank" rel="noreferrer noopener">
            <Video /> Video
          </a>
        )}
        {entry.pdf_url && (
          <a href={entry.pdf_url} target="_blank" rel="noreferrer noopener">
            <FileText /> PDF
          </a>
        )}
        {entry.instagram_post_url && (
          <a href={entry.instagram_post_url} target="_blank" rel="noreferrer">
            <ExternalLink /> Instagram post
          </a>
        )}
        {entry.youtube_post_url && (
          <a href={entry.youtube_post_url} target="_blank" rel="noreferrer">
            <ExternalLink /> YouTube post
          </a>
        )}
        {entry.task ? (
          <TaskBadge task={entry.task} role={role} />
        ) : role === "ADMIN" && !entry.no_post ? (
          <CreateTaskLink entry={entry} />
        ) : null}
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ add / edit dialog */

function EntryDialog({
  role,
  base,
  entry,
  date,
  clients,
  defaultClient,
  allowDelete = true,
  onClose,
  onSaved,
  onCreated,
  onDeleted,
}: {
  role: Role;
  base: string;
  entry: CalendarEntry | null;
  date: string;
  clients: { id: string; name: string }[];
  defaultClient: string;
  allowDelete?: boolean;
  onClose: () => void;
  onSaved: (entry: CalendarEntry, message: string) => void;
  onCreated: (entry: CalendarEntry) => void;
  onDeleted: (id: string) => void;
}) {
  const [form, setForm] = useState({
    client_id: entry?.client.id ?? defaultClient,
    entry_date: entry?.entry_date ?? date,
    title: entry?.title ?? "",
    reference_url: entry?.reference_url ?? "",
    video_url: entry?.video_url ?? "",
    pdf_url: entry?.pdf_url ?? "",
    notes: entry?.notes ?? "",
    caption: entry?.caption ?? "",
    thumbnail_url: entry?.thumbnail_url ?? "",
    instagram_post_url: entry?.instagram_post_url ?? "",
    youtube_post_url: entry?.youtube_post_url ?? "",
    no_post: entry?.no_post ?? false,
    recordingStatus: "",
    priority: "",
    service_id: entry?.service?.id ?? "",
  });
  const listed = useCalendarServices(base, role, form.client_id);
  const services =
    entry?.service && !listed.some((item) => item.id === entry.service?.id) ? [entry.service, ...listed] : listed;
  // Owner decision 2026-11-26: changing the service of an assigned video cancels its ticket and
  // opens a new one in To assign. Never after approval; the client only until work starts.
  const taskStatus = entry?.task?.status;
  const serviceLocked =
    taskStatus === "APPROVED" ||
    taskStatus === "COMPLETED" ||
    (role === "CLIENT" && (taskStatus === "IN_PROGRESS" || taskStatus === "SUBMITTED" || taskStatus === "REVIEW"));
  const replacesTicket =
    entry?.task != null &&
    !["PENDING", "CANCELLED"].includes(entry.task.status) &&
    !serviceLocked &&
    form.service_id !== (entry.service?.id ?? "");
  const needsService = !form.no_post && !form.service_id && (!entry || entry.no_post);
  const chooseRecording = !form.no_post && (!entry || entry.no_post);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [recordingError, setRecordingError] = useState(false);
  const recordingField = useRef<HTMLDivElement>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);
  // Once the agency starts the video, the client can no longer move or rename it (links,
  // notes and ticks stay editable). Before that, a change also updates the ticket.
  const locked =
    role === "CLIENT" && entry?.task != null && !["PENDING", "ASSIGNED", "CANCELLED"].includes(entry.task.status);
  // A client can remove a video until it is delivered (owner rule 2026-11-28); its task is
  // cancelled with it.
  const delivered = entry?.task != null && ["APPROVED", "COMPLETED"].includes(entry.task.status);
  const approvedUrl = delivered ? entry.task?.delivered_url : null;
  const canDelete = allowDelete && (role === "CLIENT" ? !delivered : !locked);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setMessage("");
    if (role !== "CLIENT" && !entry && !form.client_id) return setMessage("Choose the client.");
    if (!form.no_post && !form.title.trim()) return setMessage("Give the video a title.");
    if (needsService) return setMessage("Choose the service: Reel, Carousel…");
    if (chooseRecording && !form.recordingStatus) {
      setRecordingError(true);
      recordingField.current?.scrollIntoView({ block: "nearest" });
      return;
    }
    setBusy(true);
    try {
      const payload = {
        entry_date: form.entry_date,
        title: form.title.trim() || "No post",
        reference_url: form.reference_url.trim(),
        video_url: form.video_url.trim(),
        pdf_url: form.pdf_url.trim(),
        notes: form.notes,
        no_post: form.no_post,
        ...(chooseRecording ? { recorded: form.recordingStatus === "recorded" } : {}),
      };
      if (entry) {
        const serviceChanged = !form.no_post && form.service_id && form.service_id !== entry.service?.id;
        const publishing = Object.fromEntries(
          (["caption", "thumbnail_url", "instagram_post_url", "youtube_post_url"] as const)
            .filter((key) => form[key].trim() !== (entry[key] ?? ""))
            .map((key) => [key, form[key].trim()]),
        );
        onSaved(
          await send<CalendarEntry>(
            `${base}/${entry.id}`,
            json("PATCH", { ...payload, ...publishing, ...(serviceChanged ? { service_id: form.service_id } : {}) }),
          ),
          "Entry saved.",
        );
      } else {
        onCreated(
          await send<CalendarEntry>(
            base,
            json("POST", {
              ...payload,
              ...(role !== "CLIENT" ? { client_id: form.client_id } : {}),
              ...(form.priority && !form.no_post ? { priority: form.priority } : {}),
              ...(form.service_id && !form.no_post ? { service_id: form.service_id } : {}),
            }),
          ),
        );
      }
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not save the entry.");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!entry) return;
    setBusy(true);
    try {
      await send<void>(`${base}/${entry.id}`, { method: "DELETE" });
      onDeleted(entry.id);
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Could not delete the entry.");
      setConfirmDelete(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="cal-dialog-backdrop"
      role="presentation"
      onMouseDown={(event) => event.target === event.currentTarget && !busy && onClose()}
    >
      <section className="cal-dialog" role="dialog" aria-modal="true" aria-labelledby="cal-dialog-title">
        <header>
          <div>
            <span>
              {entry
                ? role === "ADMIN"
                  ? entry.client.name.toUpperCase()
                  : "CALENDAR ENTRY"
                : role === "STAFF"
                  ? "NEW VIDEO · THE TICKET WILL BE YOURS"
                  : "NEW ENTRY"}
            </span>
            <h2 id="cal-dialog-title">{entry ? (entry.no_post ? "No post day" : entry.title) : "Plan a video"}</h2>
            {entry && <p>Added by {entry.created_by_name}</p>}
          </div>
          <button type="button" className="cal-icon-button" aria-label="Close" onClick={onClose} disabled={busy}>
            <X />
          </button>
        </header>

        <form onSubmit={submit} noValidate className="cal-form">
          {message && (
            <div className="cal-form-message" role="alert">
              {message}
            </div>
          )}
          {locked && (
            <p className="cal-form-hint">Your agency is working on this video, so its date and title are fixed.</p>
          )}
          {role !== "CLIENT" && !entry && (
            <label className="cal-field wide">
              <span>Client</span>
              <LooplessSelect
                value={form.client_id}
                onValueChange={(value) => setForm((current) => ({ ...current, client_id: value }))}
                ariaLabel="Client"
                options={[
                  { value: "", label: "Choose a client" },
                  ...clients.map((item) => ({ value: item.id, label: item.name })),
                ]}
              />
            </label>
          )}
          <label className="cal-field">
            <span>Posting date</span>
            <LooplessDate
              value={form.entry_date}
              onValueChange={(value) => setForm((current) => ({ ...current, entry_date: value }))}
              ariaLabel="Posting date"
              disabled={locked}
              clearable={false}
            />
          </label>
          {role !== "STAFF" && (
            <div className="cal-field">
              <span>Day type</span>
              <button
                type="button"
                role="switch"
                aria-checked={form.no_post}
                className={`cal-switch${form.no_post ? " on" : ""}`}
                disabled={locked}
                onClick={() => {
                  setForm((current) => ({ ...current, no_post: !current.no_post }));
                  setRecordingError(false);
                }}
              >
                <i aria-hidden="true" /> {form.no_post ? "No post on this day" : "Post on this day"}
              </button>
            </div>
          )}
          {!form.no_post && (
            <>
              <label className="cal-field wide">
                <span>Title</span>
                <input
                  value={form.title}
                  maxLength={200}
                  disabled={locked}
                  placeholder="e.g. Diwali offer reel"
                  onChange={(event) => setForm((current) => ({ ...current, title: event.target.value }))}
                />
              </label>
              {chooseRecording && (
                <div className="cal-field wide" ref={recordingField}>
                  <span>
                    Recording status <em aria-hidden="true">*</em>
                  </span>
                  <LooplessSelect
                    value={form.recordingStatus}
                    ariaLabel="Recording status (required)"
                    onValueChange={(value) => {
                      setForm((current) => ({ ...current, recordingStatus: value }));
                      if (value) setRecordingError(false);
                    }}
                    options={RECORDING_OPTIONS}
                  />
                  {recordingError && (
                    <div className="cal-form-message" role="alert">
                      Choose Recorded or Unrecorded.
                    </div>
                  )}
                </div>
              )}
              {!serviceLocked && (
                <div className="cal-field wide">
                  <span>Service {(!entry || entry.no_post) && <em aria-hidden="true">*</em>}</span>
                  <LooplessSelect
                    value={form.service_id}
                    ariaLabel="Service"
                    onValueChange={(value) => setForm((current) => ({ ...current, service_id: value }))}
                    options={[
                      { value: "", label: services.length ? "Choose the service" : "No services yet" },
                      ...services.map((item) => ({ value: item.id, label: item.name })),
                    ]}
                  />
                  {replacesTicket && (
                    <p className="cal-form-hint">
                      This video is already assigned. Saving cancels its ticket and opens a new one with the new service
                      and its prices, to be assigned again.
                    </p>
                  )}
                </div>
              )}
              {serviceLocked && entry?.service && (
                <div className="cal-field wide">
                  <span>Service</span>
                  <p className="cal-muted">
                    {entry.service.name}
                    {taskStatus === "APPROVED" || taskStatus === "COMPLETED"
                      ? " · fixed: this video is approved"
                      : " · fixed while your agency works on it"}
                  </p>
                </div>
              )}
              {!entry && (
                <div className="cal-field wide">
                  <span>Priority</span>
                  <LooplessSelect
                    value={form.priority}
                    ariaLabel="Priority"
                    onValueChange={(value) => setForm((current) => ({ ...current, priority: value }))}
                    options={[
                      { value: "", label: "Automatic (by how soon the date is)" },
                      { value: "LOW", label: "Low" },
                      { value: "MEDIUM", label: "Medium" },
                      { value: "HIGH", label: "High" },
                      { value: "URGENT", label: "Urgent" },
                    ]}
                  />
                </div>
              )}
              <label className="cal-field wide">
                <span>Reference link</span>
                <input
                  type="url"
                  value={form.reference_url}
                  maxLength={1000}
                  placeholder="https://instagram.com/reel/…"
                  onChange={(event) => setForm((current) => ({ ...current, reference_url: event.target.value }))}
                />
              </label>
            </>
          )}
          {!form.no_post && (
            <>
              <label className="cal-field">
                <span>Video link</span>
                <input
                  type="url"
                  value={form.video_url}
                  maxLength={1000}
                  placeholder="https://drive.google.com/…"
                  onChange={(event) => setForm((current) => ({ ...current, video_url: event.target.value }))}
                />
              </label>
              <label className="cal-field">
                <span>PDF link</span>
                <input
                  type="url"
                  value={form.pdf_url}
                  maxLength={1000}
                  placeholder="https://drive.google.com/…"
                  onChange={(event) => setForm((current) => ({ ...current, pdf_url: event.target.value }))}
                />
              </label>
            </>
          )}
          <label className="cal-field wide">
            <span>Notes</span>
            <textarea
              rows={3}
              value={form.notes}
              maxLength={2000}
              placeholder="Idea, script points, location, outfit…"
              onChange={(event) => setForm((current) => ({ ...current, notes: event.target.value }))}
            />
          </label>

          {entry && !entry.no_post && (
            <div className="cal-field wide">
              <span>Video</span>
              <div className="cal-dialog-task">
                {entry.task ? (
                  <TaskBadge task={entry.task} role={role} />
                ) : role === "ADMIN" ? (
                  <CreateTaskLink entry={entry} />
                ) : (
                  <span className="cal-muted">Not started yet</span>
                )}
                {entry.reference_url && (
                  <a href={entry.reference_url} target="_blank" rel="noreferrer noopener" className="cal-ref">
                    <ExternalLink /> Open reference
                  </a>
                )}
              </div>
            </div>
          )}

          {entry && !form.no_post && (
            <>
              <div className="cal-field wide">
                <strong>Publishing handoff</strong>
                {approvedUrl && /^https?:\/\//i.test(approvedUrl) && (
                  <a href={approvedUrl} target="_blank" rel="noreferrer" className="cal-ref">
                    <ExternalLink /> Open approved video
                  </a>
                )}
              </div>
              <label className="cal-field wide">
                <span>Caption</span>
                <textarea
                  rows={3}
                  maxLength={2200}
                  value={form.caption}
                  onChange={(event) => setForm((current) => ({ ...current, caption: event.target.value }))}
                />
              </label>
              {(
                [
                  ["thumbnail_url", "Thumbnail link"],
                  ["instagram_post_url", "Instagram post URL"],
                  ["youtube_post_url", "YouTube post URL"],
                ] as const
              ).map(([key, label]) => (
                <label className="cal-field" key={key}>
                  <span>{label}</span>
                  <input
                    type="url"
                    maxLength={1000}
                    value={form[key]}
                    onChange={(event) => setForm((current) => ({ ...current, [key]: event.target.value }))}
                  />
                </label>
              ))}
            </>
          )}

          <footer>
            {entry && canDelete && (
              <button type="button" className="cal-delete" disabled={busy} onClick={() => setConfirmDelete(true)}>
                <Trash2 /> Delete
              </button>
            )}
            <span className="cal-footer-space" />
            <button type="button" className="cal-btn" onClick={onClose} disabled={busy}>
              Cancel
            </button>
            <button type="submit" className="cal-btn primary" disabled={busy}>
              {busy ? <RefreshCw className="spin" /> : null}
              {entry ? "Save" : role === "STAFF" ? "Add video" : "Add entry"}
            </button>
          </footer>
        </form>
      </section>
      <ConfirmationDialog
        open={confirmDelete}
        title="Delete this entry?"
        description={
          role === "CLIENT"
            ? "It is removed from your calendar and the work on it is stopped."
            : delivered
              ? "It is removed from the calendar. The video is already delivered, so its task stays."
              : "It is removed from the calendar and its task is cancelled, so it leaves everyone's tasks."
        }
        confirmLabel="Delete entry"
        tone="danger"
        loading={busy}
        onCancel={() => setConfirmDelete(false)}
        onConfirm={() => void remove()}
      />
    </div>
  );
}
