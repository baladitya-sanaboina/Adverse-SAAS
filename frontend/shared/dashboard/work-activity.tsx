"use client";

import { ChevronLeft, ChevronRight, Flame } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, errorText, formatDate, formatMonth, query } from "../production/client";
import { subscribeRealtime } from "../realtime/realtime";
import { Panel, PanelHead } from "./role-dashboard-ui";
import "../styles/work-activity.css";

type ActivityTask = { id: string | null; title: string | null; actions: string[] };
type ActivityDay = { day: string; kind: "WORKDAY" | "OFF" | "LEAVE" | "FUTURE"; tasks: ActivityTask[] };
type Activity = { today: string; month: string; active: boolean; days: ActivityDay[] };

function useActivity(endpoint: string, month = "", summary = false) {
  const [activity, setActivity] = useState<Activity | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);

  useEffect(() => {
    let timer: number | undefined;
    function refreshSoon() {
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setRefresh((value) => value + 1), 250);
    }
    function onVisibility() {
      if (!document.hidden) refreshSoon();
    }
    const unsubscribe = subscribeRealtime(({ type, data }) => {
      if (
        type === "work-activity.changed" ||
        type === "leave.changed" ||
        (type === "refresh" && data.type === "task.changed")
      ) {
        refreshSoon();
      }
    });
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      unsubscribe();
      document.removeEventListener("visibilitychange", onVisibility);
      window.clearTimeout(timer);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    api<Activity>(`${endpoint}${query({ month, summary })}`, { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        setActivity(result);
        setError("");
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(errorText(failure, "Unable to load work activity."));
      });
    return () => controller.abort();
  }, [endpoint, month, summary, refresh]);

  return { activity, error, retry: () => setRefresh((value) => value + 1) };
}

export function WorkActivityButton({ endpoint }: { endpoint: string }) {
  const { activity, error } = useActivity(endpoint, "", true);
  if (!activity || error) return null;
  return (
    <Link
      href="/dashboard#work-activity"
      className="work-activity-button"
      data-active={activity.active}
      aria-label={activity.active ? "Active work streak. View work activity" : "View work activity"}
      title="Work activity"
    >
      <Flame size={17} aria-hidden="true" />
    </Link>
  );
}

function moveMonth(month: string, offset: number) {
  const date = new Date(`${month}T00:00:00Z`);
  date.setUTCMonth(date.getUTCMonth() + offset);
  return date.toISOString().slice(0, 10);
}

function dayDescription(day: ActivityDay) {
  if (day.kind === "FUTURE") return "Upcoming";
  const count = day.tasks.length;
  const work = count ? `${count} ${count === 1 ? "task" : "tasks"}` : "No task activity";
  if (day.kind === "OFF") return `${work} · Day off`;
  if (day.kind === "LEAVE") return `${work} · Approved leave`;
  return work;
}

export function WorkActivityPanel({ endpoint }: { endpoint: string }) {
  const [month, setMonth] = useState("");
  const [selectedDay, setSelectedDay] = useState("");
  const { activity, error, retry } = useActivity(endpoint, month);
  const details = activity?.days.find((day) => day.day === selectedDay);
  const monthName = activity ? formatMonth(activity.month) : "";
  const loadingMonth = Boolean(month && activity?.month !== month);
  const firstWeekday = activity ? (new Date(`${activity.month}T00:00:00Z`).getUTCDay() + 6) % 7 : 0;
  const cells: Array<ActivityDay | null> = [...Array<null>(firstWeekday).fill(null), ...(activity?.days ?? [])];
  const weeks = Array.from({ length: Math.ceil(cells.length / 7) }, (_, index) =>
    cells.slice(index * 7, (index + 1) * 7),
  );

  function navigate(offset: number) {
    if (!activity) return;
    const next = moveMonth(activity.month, offset);
    setSelectedDay("");
    setMonth(next === activity.today.slice(0, 7) + "-01" ? "" : next);
  }

  return (
    <section id="work-activity" className="work-activity">
      <Panel>
        <PanelHead
          eyebrow="TASKS"
          title="Work Activity"
          aside={
            activity && (
              <div className="work-activity-month">
                <button type="button" aria-label="Previous month" disabled={loadingMonth} onClick={() => navigate(-1)}>
                  <ChevronLeft size={16} />
                </button>
                <span>{monthName}</span>
                <button
                  type="button"
                  aria-label="Next month"
                  disabled={loadingMonth || activity.month.slice(0, 7) >= activity.today.slice(0, 7)}
                  onClick={() => navigate(1)}
                >
                  <ChevronRight size={16} />
                </button>
              </div>
            )
          }
        />
        <div className="production-dash-panel-body" aria-busy={loadingMonth || (!activity && !error)}>
          {error ? (
            <p className="production-dash-footnote" role="alert">
              {error}{" "}
              <button type="button" className="work-activity-retry" onClick={retry}>
                Retry
              </button>
            </p>
          ) : !activity ? (
            <p className="production-dash-footnote" role="status">
              Loading work activity…
            </p>
          ) : (
            <>
              <div className="work-activity-weeks" aria-label={`Daily task activity for ${monthName}`}>
                {weeks.map((week, weekIndex) => (
                  <div key={weekIndex} className="work-activity-week">
                    {week.map((day, index) => {
                      if (!day) return <span key={index} aria-hidden="true" />;
                      const label = `${formatDate(day.day)} · ${dayDescription(day)}`;
                      return (
                        <button
                          key={day.day}
                          type="button"
                          className="work-activity-day"
                          data-level={Math.min(day.tasks.length, 4)}
                          data-kind={day.kind}
                          data-today={day.day === activity.today}
                          aria-label={label}
                          aria-pressed={day.day === selectedDay}
                          title={label}
                          disabled={day.kind === "FUTURE"}
                          onClick={() => setSelectedDay(day.day === selectedDay ? "" : day.day)}
                        />
                      );
                    })}
                  </div>
                ))}
              </div>
              <div className="work-activity-legend" aria-label="Darker squares mean more tasks">
                <span>Less</span>
                {[0, 1, 2, 3, 4].map((level) => (
                  <i key={level} className="work-activity-day" data-level={level} aria-hidden="true" />
                ))}
                <span>More</span>
              </div>
              {details && (
                <div className="work-activity-details" aria-live="polite">
                  <strong>{formatDate(details.day)}</strong>
                  <span>{dayDescription(details)}</span>
                  {details.tasks.length > 0 && (
                    <ul>
                      {details.tasks.map((task, index) => (
                        <li key={task.id ?? index}>
                          {task.id ? <Link href={`/tasks?task=${task.id}`}>{task.title}</Link> : "Previous task"}
                          <small>{task.actions.join(" · ")}</small>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </Panel>
    </section>
  );
}
