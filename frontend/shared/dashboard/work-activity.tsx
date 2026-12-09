"use client";

import { ChevronLeft, ChevronRight, Flame, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, errorText, formatDate, formatMonth, query } from "../production/client";
import { subscribeRealtime } from "../realtime/realtime";
import "../styles/work-activity.css";

type ActivityTask = { id: string | null; title: string | null; actions: string[] };
type DayKind = "WORKDAY" | "OFF" | "LEAVE" | "FUTURE";
type ActivityDay = { day: string; kind: DayKind; tasks: ActivityTask[] };
type ActivityWeek = {
  start: string;
  end: string;
  task_count: number;
  active_days: number;
  days: { day: string; kind: DayKind; task_count: number }[];
};
type Activity = {
  today: string;
  month: string;
  active: boolean;
  streak: number;
  week?: ActivityWeek | null;
  days: ActivityDay[];
};

const SHORT_DATE = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const SHORT_WEEKDAY = new Intl.DateTimeFormat("en-IN", { weekday: "short", timeZone: "UTC" });

function StreakFlame({ active }: { active: boolean }) {
  return (
    <span className="work-streak-flame" data-active={active} aria-hidden="true">
      <Flame className="work-streak-flame-outer" />
      <Flame className="work-streak-flame-inner" />
    </span>
  );
}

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
  const streakLabel = `${activity.streak}-day work streak`;
  return (
    <Link
      href="/dashboard#work-activity"
      className="work-activity-button"
      aria-label={`${streakLabel}. View work activity`}
      title={streakLabel}
    >
      <StreakFlame active={activity.active} />
      <strong>{activity.streak}</strong>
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

function WeeklyWorkActivity({ week, today }: { week: ActivityWeek; today: string }) {
  const peak = Math.max(1, ...week.days.map(({ task_count }) => task_count));
  return (
    <div>
      <div className="work-activity-weekly-totals">
        <span>
          <b>{week.task_count}</b> {week.task_count === 1 ? "task" : "tasks"} this week
        </span>
        <span>
          <b>{week.active_days}</b> active {week.active_days === 1 ? "day" : "days"}
        </span>
      </div>
      <ol
        className="work-activity-weekly-bars"
        aria-label={`Daily task activity, ${SHORT_DATE.format(new Date(week.start))} to ${SHORT_DATE.format(new Date(week.end))}`}
      >
        {week.days.map(({ day, kind, task_count: count }) => {
          const label = count === 1 ? "1 task" : `${count} tasks`;
          const description = kind === "FUTURE" ? "Upcoming" : label;
          return (
            <li key={day} data-today={day === today} data-kind={kind} title={`${formatDate(day)} · ${description}`}>
              <span className="work-activity-screen-reader">{`${formatDate(day)} · ${description}`}</span>
              <span className="work-activity-bar-track" aria-hidden="true">
                <i data-empty={count === 0} style={{ height: count ? `${(count / peak) * 100}%` : undefined }} />
              </span>
              <small aria-hidden="true">{SHORT_WEEKDAY.format(new Date(day)).slice(0, 2)}</small>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function WorkActivityCard({ endpoint }: { endpoint: string }) {
  const history = useRef<HTMLDialogElement>(null);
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
    <article
      id="work-activity"
      className="company-dashboard-panel production-dash-panel work-activity"
      aria-labelledby="work-activity-title"
      aria-busy={!activity && !error}
    >
      <div className="work-activity-card-heading">
        <h2 id="work-activity-title">Work streak</h2>
        {activity && (
          <button
            type="button"
            className="work-activity-link"
            aria-haspopup="dialog"
            onClick={() => history.current?.showModal()}
          >
            History
          </button>
        )}
      </div>
      {activity ? (
        <>
          <p className="work-activity-streak">
            <StreakFlame active={activity.active} />
            <strong>{activity.streak}</strong>
            <span>consecutive {activity.streak === 1 ? "workday" : "workdays"}</span>
          </p>
          {activity.week && <WeeklyWorkActivity week={activity.week} today={activity.today} />}
        </>
      ) : error ? (
        <p className="production-dash-footnote" role="alert">
          {error}{" "}
          <button type="button" className="work-activity-link" onClick={retry}>
            Retry
          </button>
        </p>
      ) : (
        <p className="production-dash-footnote" role="status">
          Loading work activity…
        </p>
      )}

      <dialog
        ref={history}
        className="work-activity-history"
        aria-labelledby="work-activity-history-title"
        onClose={() => {
          setSelectedDay("");
          setMonth("");
        }}
      >
        <div className="work-activity-history-heading">
          <h2 id="work-activity-history-title">Activity history</h2>
          <button
            type="button"
            className="work-activity-icon-button"
            aria-label="Close activity history"
            onClick={() => history.current?.close()}
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
        {error ? (
          <p className="production-dash-footnote" role="alert">
            {error}{" "}
            <button type="button" className="work-activity-link" onClick={retry}>
              Retry
            </button>
          </p>
        ) : (
          activity && (
            <div aria-busy={loadingMonth}>
              <div className="work-activity-history-toolbar">
                <h3>Daily task activity</h3>
                <div className="work-activity-month">
                  <button
                    type="button"
                    className="work-activity-icon-button"
                    aria-label="Previous month"
                    disabled={loadingMonth}
                    onClick={() => navigate(-1)}
                  >
                    <ChevronLeft size={16} />
                  </button>
                  <span>{monthName}</span>
                  <button
                    type="button"
                    className="work-activity-icon-button"
                    aria-label="Next month"
                    disabled={loadingMonth || activity.month.slice(0, 7) >= activity.today.slice(0, 7)}
                    onClick={() => navigate(1)}
                  >
                    <ChevronRight size={16} />
                  </button>
                </div>
              </div>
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
                          disabled={loadingMonth || day.kind === "FUTURE"}
                          onClick={() => setSelectedDay(day.day === selectedDay ? "" : day.day)}
                        />
                      );
                    })}
                  </div>
                ))}
              </div>
              <div className="work-activity-legend" aria-label="Color intensity shows more tasks">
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
            </div>
          )
        )}
      </dialog>
    </article>
  );
}
