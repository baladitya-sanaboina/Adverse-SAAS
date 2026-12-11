"use client";

/*
 * Building blocks for the modern Tasks pages (Admin "Tasks" and the Manager/Employee "My Tasks"):
 * compact header, quick filter chips, richer board cards, a slide-in task sheet and a status
 * progress bar. Colours and type come from the existing theme tokens only.
 */
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type DragEvent,
  type FormEvent,
  type ReactNode,
} from "react";
import Link from "next/link";
import { photoSrc } from "../chat/chat-types";
import {
  Archive,
  CalendarDays,
  Check,
  ChevronDown,
  ChevronRight,
  List,
  Link2,
  MessageSquare,
  Paperclip,
  Play,
  Search,
  SquareKanban,
  X,
} from "lucide-react";
import { api, errorText, formatDateTime, PRIORITY_LABELS, STATUS_LABELS } from "./client";
import { Field } from "./production-ui";
import type { TaskPriority, TaskStatus, TaskSubmissionVersion } from "./types";
import "../styles/task-board.css";

export type TaskView = "board" | "list";
export type QuickFilter = "all" | "overdue" | "week" | "review" | "unassigned";

const CLOSED: TaskStatus[] = ["APPROVED", "COMPLETED", "CANCELLED"];
const IN_REVIEW: TaskStatus[] = ["SUBMITTED", "REVIEW"];

type Filterable = { status: TaskStatus; due_date: string | null; is_overdue: boolean; unassigned?: boolean };

function localDay(offset = 0): string {
  const date = new Date();
  date.setDate(date.getDate() + offset);
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

/** True when a task belongs to a quick filter. "Due this week" means today and the next six days. */
export function matchesQuick(task: Filterable, filter: QuickFilter): boolean {
  switch (filter) {
    case "overdue":
      return task.is_overdue;
    case "week":
      return (
        !CLOSED.includes(task.status) &&
        !task.is_overdue &&
        task.due_date !== null &&
        task.due_date >= localDay() &&
        task.due_date <= localDay(6)
      );
    case "review":
      return IN_REVIEW.includes(task.status);
    case "unassigned":
      return Boolean(task.unassigned) && task.status !== "CANCELLED";
    default:
      return true;
  }
}

/** Header line such as "12 open · 2 overdue · 3 to review". */
export function taskSummary(tasks: Filterable[], reviewLabel = "to review"): string {
  const open = tasks.filter((task) => !CLOSED.includes(task.status)).length;
  const overdue = tasks.filter((task) => task.is_overdue).length;
  const review = tasks.filter((task) => IN_REVIEW.includes(task.status)).length;
  return `${open} open · ${overdue} overdue · ${review} ${reviewLabel}`;
}

/** The first letter of a name, shown when there is no photo (owner request 2026-11-28). */
export function initials(name: string): string {
  return name.trim().charAt(0).toUpperCase() || "–";
}

function shortDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return new Intl.DateTimeFormat("en-IN", {
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" }),
  }).format(date);
}

/** Compact page header: title, live counts, search, Board/List switch and an optional main action. */
export function TasksHeader({
  title,
  summary,
  search,
  onSearch,
  searchPlaceholder,
  view,
  onView,
  action,
}: {
  title: string;
  summary: string;
  search: string;
  onSearch: (value: string) => void;
  searchPlaceholder: string;
  view: TaskView;
  onView: (view: TaskView) => void;
  action?: ReactNode;
}) {
  return (
    <header className="production-dash-header production-tasks-header">
      <div>
        <h1>{title}</h1>
        <p aria-live="polite">{summary}</p>
      </div>
      <div className="production-dash-actions">
        <label className="production-task-search">
          <Search aria-hidden="true" />
          <input
            value={search}
            onChange={(event) => onSearch(event.target.value)}
            placeholder={searchPlaceholder}
            aria-label={searchPlaceholder}
          />
        </label>
        <div className="production-view-toggle" role="group" aria-label="Task view">
          <button
            type="button"
            className={view === "board" ? "active" : ""}
            aria-pressed={view === "board"}
            onClick={() => onView("board")}
          >
            <SquareKanban aria-hidden="true" /> Board
          </button>
          <button
            type="button"
            className={view === "list" ? "active" : ""}
            aria-pressed={view === "list"}
            onClick={() => onView("list")}
          >
            <List aria-hidden="true" /> List
          </button>
        </div>
        {action}
      </div>
    </header>
  );
}

/** Row of one-click filters with live counts, followed by the detailed dropdown filters. */
export function QuickFilters({
  chips,
  value,
  onChange,
  children,
}: {
  chips: { key: QuickFilter; label: string; count: number }[];
  value: QuickFilter;
  onChange: (value: QuickFilter) => void;
  children?: ReactNode;
}) {
  return (
    <div className="production-task-filters">
      <div className="production-chips" role="group" aria-label="Quick filters">
        {chips.map((chip) => (
          <button
            type="button"
            key={chip.key}
            className={`production-chip${value === chip.key ? " active" : ""}${
              chip.key === "overdue" && chip.count > 0 ? " alert" : ""
            }`}
            aria-pressed={value === chip.key}
            onClick={() => onChange(chip.key)}
          >
            {chip.label}
            <b>{chip.count}</b>
          </button>
        ))}
      </div>
      {children && <div className="production-task-selects">{children}</div>}
    </div>
  );
}

/** The person's photo when they have one and it loads, otherwise their initials (owner request 2026-12-05). */
function PersonBadge({ name, image }: { name: string | null; image?: string | null }) {
  const src = name ? photoSrc(image) : null;
  const [failed, setFailed] = useState("");
  const showPhoto = Boolean(src) && failed !== src;
  return (
    <b aria-hidden="true" className={name ? (showPhoto ? "photo" : undefined) : "empty"}>
      {showPhoto && src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt="" onError={() => setFailed(src)} />
      ) : name ? (
        initials(name)
      ) : (
        ""
      )}
    </b>
  );
}

/** Board card: code (with Urgent/High flag), amount, title, client, assignee, counts and due date. */
export function TaskCard({
  code,
  service,
  title,
  client,
  priority,
  person,
  personImage,
  personTitle,
  dueDate,
  overdue,
  closed,
  amount,
  files,
  comments,
  dragging,
  draggable,
  onOpen,
  onDragStart,
  onDragEnd,
  changesRound,
}: {
  code: string;
  service: string;
  title: string;
  client: string;
  priority: TaskPriority;
  person: string | null;
  /** Profile photo of the person, shown instead of the initials when it loads. */
  personImage?: string | null;
  personTitle?: string;
  dueDate: string | null;
  overdue: boolean;
  closed: boolean;
  amount?: string | null;
  files: number;
  comments: number;
  dragging: boolean;
  draggable: boolean;
  onOpen: () => void;
  onDragStart: (event: DragEvent<HTMLButtonElement>) => void;
  onDragEnd: () => void;
  /** Open round of changes asked on this work (2026-12-08); shown as "Changes · R2". */
  changesRound?: number | null;
}) {
  const flagged = priority === "URGENT" || priority === "HIGH";
  return (
    <div className="production-task-card-wrap">
      <button
        type="button"
        className={`production-board-card production-task-card${dragging ? " dragging" : ""}`}
        draggable={draggable}
        onDragStart={onDragStart}
        onDragEnd={onDragEnd}
        onClick={onOpen}
        aria-label={`Open ${code}: ${title}, ${PRIORITY_LABELS[priority]} priority`}
      >
        <span className="production-task-card-top">
          <small>
            {code}
            {flagged && (
              <em className={`production-priority priority-${priority.toLowerCase()}`}>{PRIORITY_LABELS[priority]}</em>
            )}
            {changesRound ? (
              <em className="production-priority priority-urgent" title="Changes requested">
                Changes · R{changesRound}
              </em>
            ) : null}
          </small>
          {amount && <span className="production-task-card-amount">{amount}</span>}
        </span>
        <strong>{title}</strong>
        <span className="production-task-card-client">
          {client} · {service}
        </span>
        <footer>
          <span className="production-board-person" title={personTitle ?? person ?? "Not assigned"}>
            <PersonBadge name={person} image={personImage} />
            <span className="name">{person ?? "Unassigned"}</span>
          </span>
          <span className="production-task-card-meta">
            {files > 0 && (
              <span title={`${files} ${files === 1 ? "file" : "files"}`}>
                <Paperclip aria-hidden="true" />
                {files}
              </span>
            )}
            {comments > 0 && (
              <span title={`${comments} ${comments === 1 ? "comment" : "comments"}`}>
                <MessageSquare aria-hidden="true" />
                {comments}
              </span>
            )}
            {dueDate && (
              <span
                className={`production-due${overdue ? " overdue" : ""}${closed ? " closed" : ""}`}
                title={overdue ? "Overdue" : "Due date"}
              >
                <CalendarDays aria-hidden="true" />
                {shortDate(dueDate)}
              </span>
            )}
          </span>
        </footer>
      </button>
    </div>
  );
}

/**
 * Panel that slides in from the right over the board. Escape, the close button or a click on
 * the dimmed area closes it. Escape is ignored while a confirmation dialog is open over it.
 */
export function TaskSheet({ label, onClose, children }: { label: string; onClose: () => void; children: ReactNode }) {
  const panel = useRef<HTMLElement>(null);
  const close = useRef(onClose);

  useEffect(() => {
    close.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    panel.current?.focus();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      const target = event.target instanceof Element ? event.target : null;
      if (target?.closest(".loopless-select") || document.querySelector(".confirm-dialog-backdrop")) return;
      close.current();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      previous?.focus();
    };
  }, []);

  return (
    <div className="production-sheet-layer">
      <div className="production-sheet-backdrop" aria-hidden="true" onClick={() => close.current()} />
      <aside className="production-sheet" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} ref={panel}>
        {children}
      </aside>
    </div>
  );
}

/** Sticky top of the sheet: eyebrow, title, badges, extra actions and the close button. */
export function SheetHeader({
  eyebrow,
  title,
  badges,
  actions,
  onClose,
}: {
  eyebrow: string;
  title: string;
  badges?: ReactNode;
  actions?: ReactNode;
  onClose: () => void;
}) {
  return (
    <header className="production-sheet-head">
      <div>
        <span>{eyebrow}</span>
        <h2>{title}</h2>
        {badges && <div className="production-detail-head">{badges}</div>}
      </div>
      <div className="production-sheet-tools">
        {actions}
        <button type="button" className="production-sheet-close" onClick={onClose} aria-label="Close task panel">
          <X aria-hidden="true" />
        </button>
      </div>
    </header>
  );
}

const STEPS: TaskStatus[] = ["ASSIGNED", "IN_PROGRESS", "SUBMITTED", "REVIEW", "APPROVED", "COMPLETED"];

/** Assigned → In Progress → Submitted → Review → Approved → Completed, with the current step marked. */
export function StatusProgress({ status }: { status: TaskStatus }) {
  const index = STEPS.indexOf(status);
  const cancelled = status === "CANCELLED";
  return (
    <div className={`production-progress${cancelled ? " cancelled" : ""}`}>
      <ol aria-label={`Progress: ${STATUS_LABELS[status]}`}>
        {STEPS.map((step, position) => {
          const done = position < index || status === "COMPLETED";
          const current = position === index && status !== "COMPLETED";
          return (
            <li
              key={step}
              className={done ? "done" : current ? "current" : undefined}
              aria-current={position === index ? "step" : undefined}
            >
              <b aria-hidden="true">{done ? <Check /> : position + 1}</b>
              <span>{STATUS_LABELS[step]}</span>
            </li>
          );
        })}
      </ol>
      {(cancelled || status === "PENDING") && (
        <p>{cancelled ? "This task was cancelled." : "Not assigned yet. Assign someone to start the work."}</p>
      )}
    </div>
  );
}

/* Board columns fold by due date (owner request 2026-11-28): this week by day, the rest of this
   month by week, other months by month, then tasks with no due date. Today's group starts open;
   click a group to open or close it. Approved and completed columns list the newest first. */
type DueGroup<T> = { key: string; sort: string; label: string; today: boolean; tasks: T[] };

const pad2 = (value: number) => String(value).padStart(2, "0");
const isoDate = (date: Date) => `${date.getFullYear()}-${pad2(date.getMonth() + 1)}-${pad2(date.getDate())}`;
const dateOf = (value: string) => {
  const [year, month, day] = value.slice(0, 10).split("-").map(Number);
  return new Date(year, month - 1, day);
};
const mondayOf = (date: Date) =>
  new Date(date.getFullYear(), date.getMonth(), date.getDate() - ((date.getDay() + 6) % 7));
const dueText = (options: Intl.DateTimeFormatOptions, value: Date) =>
  new Intl.DateTimeFormat("en-IN", options).format(value);

export function groupByDue<T extends { due_date: string | null }>(tasks: T[], today: string): DueGroup<T>[] {
  const weekStart = isoDate(mondayOf(dateOf(today)));
  const weekEnd = isoDate(
    new Date(dateOf(weekStart).getFullYear(), dateOf(weekStart).getMonth(), dateOf(weekStart).getDate() + 6),
  );
  const groups = new Map<string, DueGroup<T>>();
  for (const task of tasks) {
    const due = task.due_date?.slice(0, 10) ?? null;
    let group: Omit<DueGroup<T>, "tasks">;
    if (!due) {
      group = { key: "none", sort: "9999", label: "No due date", today: false };
    } else if (due >= weekStart && due <= weekEnd) {
      const day = dueText({ weekday: "short", day: "numeric", month: "short" }, dateOf(due));
      group = { key: `day-${due}`, sort: due, label: due === today ? `Today · ${day}` : day, today: due === today };
    } else if (due.slice(0, 7) === today.slice(0, 7)) {
      const monday = mondayOf(dateOf(due));
      group = {
        key: `week-${isoDate(monday)}`,
        sort: isoDate(monday),
        label: `Week of ${dueText({ day: "numeric", month: "short" }, monday)}`,
        today: false,
      };
    } else {
      group = {
        key: `month-${due.slice(0, 7)}`,
        sort: `${due.slice(0, 7)}-01`,
        label: dueText({ month: "long", year: "numeric" }, dateOf(due)),
        today: false,
      };
    }
    const entry = groups.get(group.key) ?? { ...group, tasks: [] };
    entry.tasks.push(task);
    groups.set(group.key, entry);
  }
  return [...groups.values()].sort((a, b) => a.sort.localeCompare(b.sort));
}

export function BoardColumnGroups<T extends { id: string; due_date: string | null }>({
  tasks,
  newestFirst = false,
  render,
}: {
  tasks: T[];
  newestFirst?: boolean;
  render: (task: T) => ReactNode;
}) {
  const [today] = useState(() => isoDate(new Date()));
  const [toggled, setToggled] = useState<Record<string, boolean>>({});
  const groups = useMemo(() => {
    const list = groupByDue(tasks, today);
    const ordered = newestFirst
      ? [...list.filter((group) => group.key !== "none").reverse(), ...list.filter((group) => group.key === "none")]
      : list;
    // Today always on top (owner request 2026-12-02).
    return [...ordered.filter((group) => group.today), ...ordered.filter((group) => !group.today)];
  }, [tasks, today, newestFirst]);
  // Only today's group starts open; every other day is folded (owner request 2026-12-02).
  const openByDefault = groups.find((group) => group.today)?.key ?? "";
  return (
    <>
      {groups.map((group) => {
        const open = toggled[group.key] ?? group.key === openByDefault;
        return (
          <div key={group.key} className={`production-board-group${group.today ? " today" : ""}`}>
            <button
              type="button"
              className="production-board-group-head"
              aria-expanded={open}
              onClick={() => setToggled((current) => ({ ...current, [group.key]: !open }))}
            >
              {open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
              <span>{group.label}</span>
              <b>{group.tasks.length}</b>
            </button>
            {open && group.tasks.map(render)}
          </div>
        );
      })}
    </>
  );
}

/* Web addresses in a task's text open in a new tab (owner request 2026-11-28: script and PDF
   links from the content calendar showed as plain text). Everything else stays plain text. */
export function LinkedText({ text }: { text: string }) {
  const parts = text.split(/(https?:\/\/[^\s<>"']+)/g);
  return (
    <>
      {parts.map((part, index) =>
        /^https?:\/\//.test(part) ? (
          <a key={index} href={part} target="_blank" rel="noopener noreferrer" className="production-text-link">
            {part}
          </a>
        ) : (
          part
        ),
      )}
    </>
  );
}

/* Moving a task to Submitted asks for the finished video's link, or N/A (owner request
   2026-12-02). `ask(code)` opens the box and resolves to the link, "N/A", or null if cancelled;
   render `dialog` once in the page. */
export function useSubmissionLink() {
  const [request, setRequest] = useState<{ code: string; resolve: (link: string | null) => void } | null>(null);
  const [link, setLink] = useState("");
  const [problem, setProblem] = useState("");

  const ask = useCallback(
    (code: string) =>
      new Promise<string | null>((resolve) => {
        setLink("");
        setProblem("");
        setRequest({ code, resolve });
      }),
    [],
  );

  const finish = (value: string | null) => {
    request?.resolve(value);
    setRequest(null);
  };

  const submit = () => {
    const value = link.trim();
    if (!/^https?:\/\//i.test(value)) {
      setProblem("Paste the full link (starting with https://), or choose N/A.");
      return;
    }
    finish(value);
  };

  const dialog = request ? (
    <div
      className="submit-link-backdrop"
      role="presentation"
      onMouseDown={(event) => event.target === event.currentTarget && finish(null)}
    >
      <div className="submit-link-card" role="dialog" aria-modal="true" aria-labelledby="submit-link-title">
        <h2 id="submit-link-title">Submit {request.code}</h2>
        <p>Add the link to the finished video. It shows on the task and in the client&apos;s content calendar.</p>
        <label>
          <span>Video link</span>
          <input
            autoFocus
            value={link}
            placeholder="https://drive.google.com/…"
            onChange={(event) => {
              setLink(event.target.value);
              setProblem("");
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") submit();
              if (event.key === "Escape") finish(null);
            }}
          />
        </label>
        {problem && <small role="alert">{problem}</small>}
        <footer>
          <button type="button" className="submit-link-secondary" onClick={() => finish(null)}>
            Cancel
          </button>
          <button type="button" className="submit-link-secondary" onClick={() => finish("N/A")}>
            N/A
          </button>
          <button type="button" className="submit-link-primary" onClick={submit}>
            Submit
          </button>
        </footer>
      </div>
    </div>
  ) : null;

  return { ask, dialog };
}

/** What came with the video from the content calendar (owner request 2026-12-03): every field
 *  is listed, and a missing one says "Not added" so nobody wonders whether it was forgotten. */
export type TaskAssets = {
  entry_id: string;
  reference_url?: string | null;
  script_url?: string | null;
  video_url?: string | null;
  pdf_url?: string | null;
  notes?: string | null;
  script_file_name?: string | null;
  recorded?: boolean;
  from_client?: boolean;
  caption?: string;
  thumbnail_url?: string;
  instagram_post_url?: string;
  youtube_post_url?: string;
};

/** The brief at the top of every task box (owner request 2026-12-03): the description and what came
 *  with the video from the content calendar, the same for the Admin, managers and employees. */
export function TaskAssetsFacts({
  assets,
  scriptHref,
  description,
}: {
  assets?: TaskAssets | null;
  scriptHref?: string;
  /** The task's description, shown first when given. */
  description?: string;
}) {
  const missing = <span className="task-asset-missing">Not added</span>;
  // Reference, Video and PDF links (owner request 2026-12-11: the video link replaced the script).
  // An older entry's script link or file still shows when it has one.
  const rows: { label: string; value: ReactNode }[] = [
    { label: "Reference link", value: assets?.reference_url ? <LinkedText text={assets.reference_url} /> : missing },
    { label: "Video link", value: assets?.video_url ? <LinkedText text={assets.video_url} /> : missing },
    { label: "PDF link", value: assets?.pdf_url ? <LinkedText text={assets.pdf_url} /> : missing },
  ];
  if (assets?.script_url) rows.push({ label: "Script link", value: <LinkedText text={assets.script_url} /> });
  if (assets?.script_file_name) {
    rows.push({
      label: "Script file",
      value: scriptHref ? (
        <a href={scriptHref} target="_blank" rel="noreferrer">
          {assets.script_file_name}
        </a>
      ) : (
        assets.script_file_name
      ),
    });
  }
  return (
    <div className="production-panel-body">
      {description !== undefined && (
        <div className="task-asset-notes">
          <strong>Description</strong>
          {description.trim() ? (
            <p className="production-description">
              <LinkedText text={description} />
            </p>
          ) : (
            missing
          )}
        </div>
      )}
      {!assets && (
        <p className="production-muted">Made on the Tasks page, so nothing came with it from the content calendar.</p>
      )}
      {assets && (
        <p className={`task-asset-recorded${assets.recorded ? " done" : ""}`}>
          {assets.recorded
            ? "Recorded"
            : assets.from_client
              ? "Waiting for the client to record this video. It can be assigned once they tick Recorded."
              : "Unrecorded"}
        </p>
      )}
      <dl className="production-facts">
        {rows.map((row) => (
          <div key={row.label}>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </div>
        ))}
      </dl>
      <div className="task-asset-notes">
        <strong>Notes</strong>
        {assets?.notes ? (
          <p className="production-description">
            <LinkedText text={assets.notes} />
          </p>
        ) : (
          missing
        )}
      </div>
    </div>
  );
}

const SUBMITTED_OR_LATER: TaskStatus[] = ["SUBMITTED", "REVIEW", "APPROVED", "COMPLETED"];

/** Title for the "Finished video" panel, the same for the Admin, managers and employees
 *  (owner request 2026-12-03: the Admin must see the link as soon as the task opens). */
export function finishedVideoTitle(url: string | null | undefined, status: TaskStatus, changesOpen = false): string {
  if (changesOpen) return "New video link needed";
  const link = (url ?? "").trim();
  if (/^https?:\/\//i.test(link)) return "Link added";
  if (link.toUpperCase() === "N/A") return "No link (N/A)";
  return SUBMITTED_OR_LATER.includes(status) ? "No link given" : "Not submitted yet";
}

/** Body of the "Finished video" panel: the link given at submission, or why there is none. */
export function FinishedVideoFacts({
  url,
  status,
  versions = [],
  handoff,
}: {
  url: string | null | undefined;
  status: TaskStatus;
  versions?: TaskSubmissionVersion[];
  handoff?: TaskAssets | null;
}) {
  const link = (url ?? "").trim();
  const watchVideo = /^https?:\/\//i.test(link) ? (
    <div>
      <a className="management-primary-action" href={link} target="_blank" rel="noreferrer">
        <Play aria-hidden="true" /> Watch Video
      </a>
    </div>
  ) : null;
  if (versions.length > 0) {
    const published = status === "APPROVED" || status === "COMPLETED";
    const links: [string, string | undefined][] = [
      ["Thumbnail", handoff?.thumbnail_url],
      ["Instagram post", handoff?.instagram_post_url],
      ["YouTube post", handoff?.youtube_post_url],
    ];
    return (
      <div className="production-panel-body">
        {watchVideo}
        <dl className="production-facts">
          {versions.map((item) => (
            <div key={item.version}>
              <dt>
                V{item.version}
                {item.approved_at ? " · Approved" : ""}
              </dt>
              <dd>
                {watchVideo && item.url === link ? (
                  "Current video"
                ) : item.url && /^https?:\/\//i.test(item.url) ? (
                  <a href={item.url} target="_blank" rel="noreferrer">
                    Watch V{item.version}
                  </a>
                ) : (
                  "No video link"
                )}
                <small> · {formatDateTime(item.submitted_at)}</small>
              </dd>
            </div>
          ))}
          {published &&
            links
              .filter(([, href]) => href)
              .map(([name, href]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>
                    <a href={href} target="_blank" rel="noreferrer">
                      Open link
                    </a>
                  </dd>
                </div>
              ))}
        </dl>
        {published && handoff?.caption && (
          <div className="task-asset-notes">
            <strong>Caption</strong>
            <p className="production-description">{handoff.caption}</p>
          </div>
        )}
      </div>
    );
  }
  if (watchVideo) return <div className="production-panel-body">{watchVideo}</div>;
  return (
    <div className="production-panel-body">
      <p className="production-muted">
        {link.toUpperCase() === "N/A"
          ? "The work was submitted without a link (N/A)."
          : SUBMITTED_OR_LATER.includes(status)
            ? "This task was submitted before links were asked for, so there is no link."
            : "The link is added when the work is submitted."}
      </p>
    </div>
  );
}

export function TaskBrandLibraryLink({ clientId }: { clientId: string }) {
  return (
    <div className="production-panel-body">
      <Link className="production-upload" href={`/brand-library?client=${encodeURIComponent(clientId)}`}>
        <Archive /> Client Brand Library
      </Link>
    </div>
  );
}

type DraftVideoTask = {
  draft_video_url?: string | null;
  submission_version?: number;
  can_edit_video_link?: boolean;
  changes_open?: boolean;
};

export function DraftVideoLink<T extends DraftVideoTask>({
  endpoint,
  task,
  onSaved,
}: {
  endpoint: string;
  task: T;
  onSaved: (task: T, message: string) => void;
}) {
  const url = task.draft_video_url ?? null;
  const [editor, setEditor] = useState<{ value: string; prior: string | null; version: number } | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  if (!url && !task.can_edit_video_link) return null;

  async function save(clear: boolean) {
    if (!editor || saving) return;
    const next = clear ? null : editor.value.trim();
    if (!clear) {
      try {
        const parsed = new URL(next ?? "");
        if (!["http:", "https:"].includes(parsed.protocol)) throw new Error();
      } catch {
        setError("Enter a valid HTTP or HTTPS video link.");
        return;
      }
    }
    setSaving(true);
    setError("");
    try {
      const updated = await api<T>(endpoint, {
        method: "PATCH",
        json: { url: next, expected_url: editor.prior, expected_submission_version: editor.version },
      });
      setEditor(null);
      onSaved(updated, next ? "Draft video link saved." : "Draft video link removed.");
    } catch (problem) {
      setError(errorText(problem, "Could not save the video link."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="production-panel-body">
      {url && (
        <dl className="production-facts">
          <div>
            <dt>Draft video link</dt>
            <dd>
              <a href={url} target="_blank" rel="noreferrer">
                Open draft video
              </a>
            </dd>
          </div>
        </dl>
      )}
      {task.can_edit_video_link &&
        (editor ? (
          <form
            className="management-form"
            noValidate
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              void save(false);
            }}
          >
            <Field
              label="Draft video link"
              hint="The client sees this link after you submit the task."
              error={error}
              wide
            >
              <input
                type="url"
                className="management-input"
                aria-invalid={Boolean(error)}
                value={editor.value}
                maxLength={1000}
                placeholder="https://"
                disabled={saving}
                onChange={(event) => {
                  setEditor({ ...editor, value: event.target.value });
                  setError("");
                }}
              />
            </Field>
            <div className="production-inline-actions wide">
              <button type="submit" className="management-primary-action" disabled={saving}>
                {saving ? "Saving…" : "Save draft link"}
              </button>
              <button
                type="button"
                className="management-secondary-action"
                disabled={saving}
                onClick={() => setEditor(null)}
              >
                Cancel
              </button>
              {editor.prior && (
                <button
                  type="button"
                  className="management-secondary-action"
                  disabled={saving}
                  onClick={() => void save(true)}
                >
                  Remove draft link
                </button>
              )}
            </div>
          </form>
        ) : (
          <button
            type="button"
            className={task.changes_open && !url ? "management-primary-action" : "management-secondary-action"}
            onClick={() => {
              setError("");
              setEditor({ value: url ?? "", prior: url, version: task.submission_version ?? 0 });
            }}
          >
            <Link2 /> {url ? "Edit Video Link" : "Add Video Link"}
          </button>
        ))}
    </div>
  );
}

/** The finished video's link, asked for inside the task's status panel when it moves to
 *  Submitted (owner request 2026-12-03): the box turns red when it is still empty. */
export function checkSubmissionLink(value: string): string {
  const link = value.trim();
  if (link.toUpperCase() === "N/A") return "";
  if (!link) return "Add the link to the finished video, or choose N/A.";
  if (!/^https?:\/\//i.test(link)) return "Paste the full link, starting with https://, or choose N/A.";
  return "";
}

export function SubmissionLinkField({
  value,
  onChange,
  problem,
  autoFocus = false,
}: {
  value: string;
  onChange: (value: string) => void;
  problem: string;
  autoFocus?: boolean;
}) {
  const na = value.trim().toUpperCase() === "N/A";
  return (
    <div className={`submit-link-field${problem ? " bad" : ""}`}>
      <span>Link to the finished video *</span>
      <div>
        <input
          value={na ? "" : value}
          disabled={na}
          autoFocus={autoFocus}
          placeholder={na ? "No link (N/A)" : "https://drive.google.com/…"}
          aria-invalid={Boolean(problem)}
          aria-label="Link to the finished video"
          onChange={(event) => onChange(event.target.value)}
        />
        <button
          type="button"
          className={na ? "on" : undefined}
          aria-pressed={na}
          onClick={() => onChange(na ? "" : "N/A")}
        >
          N/A
        </button>
      </div>
      <small role={problem ? "alert" : undefined}>
        {problem || "It shows on the task and in the client's content calendar."}
      </small>
    </div>
  );
}
