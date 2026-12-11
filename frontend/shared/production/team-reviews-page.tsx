"use client";

/*
 * Reviews for the team (owner request 2026-12-11): the Admin sees every video in review, a
 * manager or employee only the tasks they are assigned to or monitor (the server filters it).
 * Same shape as the client's Reviews page: three tabs (Changes to do, Waiting for approval,
 * Approved, each with its count), the videos as cards (owner 2026-12-11: the plain text list was
 * hard to read, worst on a phone), and one review open at a time: its facts as label and value,
 * the next step, then the Videos & changes box from the task (Watch V1/V2, changes with their
 * time, Send the next version, Approve, Request changes). Mail links (?task=<id>) open that
 * review directly. No prices on this page.
 */

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ChevronRight, ExternalLink, Film, Info } from "lucide-react";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { useMyAccess } from "../access/use-my-access";
import { DashLoading, Panel } from "../dashboard/role-dashboard-ui";
import { useLiveRefresh } from "../realtime/realtime";
import { Toast } from "../feedback/toast";
import { VideoVersionsPanel } from "./video-versions";
import { STATUS_LABELS, api, errorText, formatDate, money } from "./client";
import type { TaskChange, TaskStatus, TaskSubmissionVersion } from "./types";
import "../styles/production.css";
import "../styles/team-reviews.css";

type Who = "ADMIN" | "STAFF";
type Ref = { id: string; name: string };
type ReviewItem = {
  id: string;
  code: string;
  title: string;
  client: Ref;
  service_name: string;
  status: TaskStatus;
  submission_version: number;
  submitted_at: string | null;
  approved_at: string | null;
  change_round: number;
  changes_open: boolean;
  open_changes: number;
  assignee: Ref | null;
  monitor: Ref | null;
  my_role: "ASSIGNEE" | "MONITOR" | null;
  posting_date: string | null;
};
/** The task as the review needs it: the Admin's and the worker's task share these fields. */
type ReviewTask = {
  id: string;
  code: string;
  title: string;
  status: TaskStatus;
  allowed_statuses: TaskStatus[];
  submission_version?: number;
  submission_versions?: TaskSubmissionVersion[];
  changes?: TaskChange[];
  changes_open?: boolean;
  draft_video_url?: string | null;
  can_edit_video_link?: boolean;
  can_request_changes?: boolean;
  // Admin only.
  client_price?: string;
  commission?: string | null;
  currency?: string;
  client?: Ref;
  assignee?: Ref | null;
};
type Tab = "todo" | "waiting" | "approved";

const TABS: { key: Tab; label: string; empty: string }[] = [
  { key: "todo", label: "Changes to do", empty: "No changes waiting. Changes asked on a video show up here." },
  { key: "waiting", label: "Waiting for approval", empty: "No videos are waiting for approval." },
  { key: "approved", label: "Approved", empty: "No approved videos yet." },
];
const TONE: Record<Tab, string> = { todo: "changing", waiting: "waiting", approved: "done" };
const TASK_ID = /^[0-9a-f-]{36}$/i;

function tabOf(item: ReviewItem): Tab {
  if (item.status === "APPROVED" || item.status === "COMPLETED") return "approved";
  if (item.status === "REVIEW" || item.changes_open) return "todo";
  return "waiting";
}

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** What is waiting, from this person's side. */
function stateLine(item: ReviewItem): string {
  const version = item.submission_version;
  const tab = tabOf(item);
  if (tab === "approved") {
    return `V${version} approved${item.approved_at ? ` on ${formatDate(item.approved_at)}` : ""}. Closed.`;
  }
  if (tab === "todo") {
    const changes = item.open_changes > 0 ? plural(item.open_changes, "change") : "Changes";
    if (item.my_role === "ASSIGNEE") return `${changes} to do on V${version}. Send V${version + 1} when ready.`;
    return `${changes} to do on V${version}. ${item.assignee?.name ?? "The editor"} sends V${version + 1}.`;
  }
  return `V${version} sent${item.submitted_at ? ` ${formatDate(item.submitted_at)}` : ""}. Waiting for approval.`;
}

/** The short state on a card and on the open review. */
function stateChip(item: ReviewItem): string {
  const tab = tabOf(item);
  if (tab === "approved") return "Approved";
  if (tab === "waiting") return "Waiting for approval";
  return item.open_changes > 0 ? `${plural(item.open_changes, "change")} to do` : "Changes to do";
}

function initials(name: string) {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase())
      .join("") || "?"
  );
}

function ReviewsHeader({ who }: { who: Who }) {
  return (
    <header className="production-dash-header">
      <div>
        <h1>Reviews</h1>
        <p>
          {who === "ADMIN"
            ? "Every video in review: the changes asked, each version and what happens next"
            : "Videos on your tasks: the changes asked, each version and what happens next"}
        </p>
      </div>
    </header>
  );
}

function ReviewCard({ item, who, onOpen }: { item: ReviewItem; who: Who; onOpen: () => void }) {
  const tab = tabOf(item);
  const mine = who === "STAFF" && item.my_role === "ASSIGNEE";
  const person = mine ? "You" : (item.assignee?.name ?? "Not assigned");
  const when =
    tab === "approved"
      ? item.approved_at && `Approved ${formatDate(item.approved_at)}`
      : item.submitted_at && `Sent ${formatDate(item.submitted_at)}`;
  return (
    <button type="button" className="team-review-card" onClick={onOpen}>
      <span className="team-review-card-top">
        <span className="team-review-icon" aria-hidden="true">
          <Film />
        </span>
        <small>
          {item.code} · {item.service_name}
        </small>
        <b className="team-review-version">V{item.submission_version}</b>
      </span>
      <strong className="team-review-card-title">{item.title}</strong>
      <span className="team-review-card-client">{item.client.name}</span>
      <em className={`team-review-chip ${TONE[tab]}`}>{stateChip(item)}</em>
      <span className="team-review-card-foot">
        <span className="team-review-person">
          <i aria-hidden="true" className={item.assignee ? undefined : "none"}>
            {mine ? "Y" : item.assignee ? initials(item.assignee.name) : "–"}
          </i>
          <span>
            <small>Editor</small>
            {person}
          </span>
        </span>
        {when && <small className="team-review-when">{when}</small>}
        <span className="team-review-open">
          Open <ChevronRight aria-hidden="true" />
        </span>
      </span>
    </button>
  );
}

function ReviewDetail({
  who,
  item,
  canOpenTask,
  onBack,
  onNotice,
  onChanged,
}: {
  who: Who;
  item: ReviewItem;
  canOpenTask: boolean;
  onBack: () => void;
  onNotice: (message: string) => void;
  onChanged: () => void;
}) {
  const [task, setTask] = useState<ReviewTask | null>(null);
  const [error, setError] = useState("");
  const base = who === "ADMIN" ? "/api/company/tasks" : "/api/workspace/tasks";

  const load = useCallback(async () => {
    setError("");
    try {
      setTask(
        await api<ReviewTask>(who === "ADMIN" ? `/api/company/tasks/${item.id}` : `/api/workspace/reviews/${item.id}`),
      );
    } catch (problem) {
      setError(errorText(problem, "Unable to load this review."));
    }
  }, [item.id, who]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  useLiveRefresh(["task."], () => void load());

  const tab = tabOf(item);
  const facts: [string, string][] = [
    ["Client", item.client.name],
    ["Type", item.service_name],
    ["Editor", item.assignee?.name ?? "Not assigned"],
    ...(item.monitor ? ([["Manager", item.monitor.name]] as [string, string][]) : []),
    ["Latest version", `V${item.submission_version}`],
    ...(item.posting_date ? ([["Posting date", formatDate(item.posting_date)]] as [string, string][]) : []),
  ];
  const billing =
    task && who === "ADMIN" && task.client_price && task.currency
      ? `${money(task.client_price, task.currency)} will be billed to ${task.client?.name ?? item.client.name}${
          task.commission
            ? ` and ${money(task.commission, task.currency)} commission recorded for ${task.assignee?.name}`
            : ""
        }.`
      : "The client and the Admin will see this version as approved.";

  return (
    <>
      <div className="production-inline-actions team-reviews-back">
        <button type="button" className="production-upload" onClick={onBack}>
          <ArrowLeft aria-hidden="true" /> Back to reviews
        </button>
        {canOpenTask && (
          <Link href={`/tasks?task=${item.id}`} className="production-upload">
            <ExternalLink aria-hidden="true" /> Open full task
          </Link>
        )}
      </div>
      <Panel>
        <div className="production-dash-panel-body">
          <div className="team-review-head">
            <span className="team-review-icon" aria-hidden="true">
              <Film />
            </span>
            <div>
              <small>{item.code}</small>
              <h3>{item.title}</h3>
              <div className="team-review-chips">
                <em className={`team-review-chip ${TONE[tab]}`}>{stateChip(item)}</em>
                <em className="team-review-chip">{STATUS_LABELS[item.status]}</em>
              </div>
            </div>
          </div>
          <dl className="team-review-facts">
            {facts.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <p className={`team-review-next ${TONE[tab]}`}>
            <Info aria-hidden="true" />
            <span>
              <b>Next step</b>
              {stateLine(item)}
            </span>
          </p>
        </div>
      </Panel>
      {error ? (
        <div className="organization-state">
          <h3>{error}</h3>
          <button type="button" onClick={() => void load()}>
            Retry
          </button>
        </div>
      ) : !task ? (
        <DashLoading />
      ) : (
        <VideoVersionsPanel<unknown>
          key={`${task.status}:${task.submission_version}:${task.changes_open ?? false}:${task.draft_video_url ?? ""}`}
          status={task.status}
          versions={task.submission_versions ?? []}
          submissionVersion={task.submission_version ?? 0}
          changes={task.changes ?? []}
          changesOpen={Boolean(task.changes_open)}
          fileBase={`${base}/${task.id}/changes`}
          draftUrl={task.draft_video_url}
          draftEndpoint={task.can_edit_video_link ? `${base}/${task.id}/video-link` : null}
          sendEndpoint={task.allowed_statuses.includes("SUBMITTED") ? `${base}/${task.id}/status` : null}
          changesUrl={task.can_request_changes ? `${base}/${task.id}/changes` : null}
          approve={
            task.allowed_statuses.includes("APPROVED")
              ? {
                  endpoint: `${base}/${task.id}/status`,
                  description: billing,
                  confirmLabel: who === "ADMIN" ? "Approve task" : undefined,
                }
              : null
          }
          onSaved={(_, message) => {
            onNotice(message);
            onChanged();
            void load();
          }}
        />
      )}
    </>
  );
}

export function TeamReviewsPage({ who }: { who: Who }) {
  const access = useMyAccess();
  const canOpenTask = who === "ADMIN" || (access["feature.tasks"] ?? "EDIT") !== "NONE";
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState<Tab | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [clientId, setClientId] = useState("");
  const [personId, setPersonId] = useState("");
  const [role, setRole] = useState("");
  const request = useRef(0);

  const load = useCallback(async () => {
    const current = ++request.current;
    try {
      const data = await api<{ items: ReviewItem[] }>(
        who === "ADMIN" ? "/api/company/reviews" : "/api/workspace/reviews",
      );
      if (current !== request.current) return;
      setItems(data.items);
      setError("");
    } catch (problem) {
      if (current === request.current) setError(errorText(problem, "Unable to load reviews."));
    }
  }, [who]);

  // A mail or bell link (?task=<id>) opens that review straight away.
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const id = new URLSearchParams(window.location.search).get("task");
      if (id && TASK_ID.test(id)) setOpenId(id);
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  useLiveRefresh(["task."], () => void load());

  function open(id: string | null) {
    setOpenId(id);
    setError("");
    window.history.replaceState(null, "", id ? `/reviews?task=${id}` : "/reviews");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  const filtered = useMemo(
    () =>
      (items ?? []).filter(
        (item) =>
          (!clientId || item.client.id === clientId) &&
          (!personId || item.assignee?.id === personId || item.monitor?.id === personId) &&
          (!role || item.my_role === role),
      ),
    [items, clientId, personId, role],
  );
  const counts = useMemo(
    () =>
      Object.fromEntries(TABS.map(({ key }) => [key, filtered.filter((item) => tabOf(item) === key).length])) as Record<
        Tab,
        number
      >,
    [filtered],
  );
  const clients = useMemo(() => {
    const seen = new Map<string, string>();
    for (const item of items ?? []) seen.set(item.client.id, item.client.name);
    return [...seen].sort((a, b) => a[1].localeCompare(b[1]));
  }, [items]);
  const people = useMemo(() => {
    const seen = new Map<string, string>();
    for (const item of items ?? []) {
      if (item.assignee) seen.set(item.assignee.id, item.assignee.name);
      if (item.monitor) seen.set(item.monitor.id, item.monitor.name);
    }
    return [...seen].sort((a, b) => a[1].localeCompare(b[1]));
  }, [items]);
  const monitors = (items ?? []).some((item) => item.my_role === "MONITOR");

  if (!items) {
    return (
      <div className="dash-content production-dashboard team-reviews">
        <ReviewsHeader who={who} />
        {error ? (
          <div className="organization-state">
            <h3>{error}</h3>
            <button type="button" onClick={() => void load()}>
              Retry
            </button>
          </div>
        ) : (
          <DashLoading />
        )}
      </div>
    );
  }

  // Until a tab is chosen, the first one with something in it.
  const shownTab = tab ?? TABS.find(({ key }) => counts[key] > 0)?.key ?? "todo";
  const shown = filtered.filter((item) => tabOf(item) === shownTab);
  const current = TABS.find(({ key }) => key === shownTab) ?? TABS[0];
  const opened = openId ? items.find((item) => item.id === openId) : null;

  return (
    <div className="dash-content production-dashboard team-reviews">
      <ReviewsHeader who={who} />
      <Toast message={notice} onClose={() => setNotice("")} />
      {error && <div className="organization-form-error">{error}</div>}

      {openId ? (
        opened ? (
          <ReviewDetail
            key={opened.id}
            who={who}
            item={opened}
            canOpenTask={canOpenTask}
            onBack={() => {
              setTab(tabOf(opened));
              open(null);
            }}
            onNotice={setNotice}
            onChanged={() => void load()}
          />
        ) : (
          <Panel>
            <div className="production-dash-panel-body">
              <p className="production-muted">This video is not in your reviews.</p>
              <div className="production-inline-actions team-reviews-back">
                <button type="button" className="production-upload" onClick={() => open(null)}>
                  <ArrowLeft aria-hidden="true" /> Back to reviews
                </button>
              </div>
            </div>
          </Panel>
        )
      ) : (
        <>
          <div className="team-reviews-bar">
            <nav className="team-reviews-tabs" aria-label="Reviews">
              {TABS.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  className={`${TONE[item.key]}${shownTab === item.key ? " active" : ""}`}
                  aria-pressed={shownTab === item.key}
                  onClick={() => setTab(item.key)}
                >
                  <strong>{counts[item.key]}</strong>
                  <span>{item.label}</span>
                </button>
              ))}
            </nav>
            <div className="team-reviews-filters">
              {who === "ADMIN" ? (
                <>
                  <LooplessSelect
                    value={clientId}
                    onValueChange={setClientId}
                    ariaLabel="Filter by client"
                    options={[
                      { value: "", label: "All clients" },
                      ...clients.map(([value, label]) => ({ value, label })),
                    ]}
                  />
                  <LooplessSelect
                    value={personId}
                    onValueChange={setPersonId}
                    ariaLabel="Filter by person"
                    options={[
                      { value: "", label: "All people" },
                      ...people.map(([value, label]) => ({ value, label })),
                    ]}
                  />
                </>
              ) : (
                monitors && (
                  <LooplessSelect
                    value={role}
                    onValueChange={setRole}
                    ariaLabel="Show reviews"
                    options={[
                      { value: "", label: "All my reviews" },
                      { value: "ASSIGNEE", label: "Assigned to me" },
                      { value: "MONITOR", label: "I monitor" },
                    ]}
                  />
                )
              )}
            </div>
          </div>
          {shown.length === 0 ? (
            <Panel>
              <div className="production-dash-panel-body">
                <p className="production-muted">{current.empty}</p>
              </div>
            </Panel>
          ) : (
            <div className="team-review-list">
              {shown.map((item) => (
                <ReviewCard key={item.id} item={item} who={who} onOpen={() => open(item.id)} />
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
