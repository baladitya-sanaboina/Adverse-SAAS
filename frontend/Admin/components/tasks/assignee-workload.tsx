"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Clock3 } from "lucide-react";
import { subscribeRealtime, useLiveRefresh } from "@loopless-shared/realtime/realtime";
import { api, errorText, formatDate, query } from "@/lib/production/client";

type Workload = {
  start: string;
  end: string;
  assigned_minutes: number;
  capacity_minutes: number;
  task_count: number;
};

const availabilityWarning = {
  AVAILABLE: "",
  OFF: "The due date falls on this person's day off.",
  FULL_DAY: "Approved full-day leave on the due date.",
  FIRST_HALF: "Approved morning half-day leave on the due date.",
  SECOND_HALF: "Approved afternoon half-day leave on the due date.",
};

function AssigneeDueDateWarning({ userId, dueDate }: { userId: string; dueDate: string }) {
  const url = `/api/company/leave/availability${query({ user_id: userId, date: dueDate })}`;
  const [result, setResult] = useState<{ url: string; warning: string } | null>(null);

  useEffect(() => {
    let request: AbortController | undefined;
    async function load() {
      request?.abort();
      const controller = new AbortController();
      request = controller;
      try {
        const availability = await api<{ status: keyof typeof availabilityWarning }>(url, {
          signal: controller.signal,
        });
        if (!controller.signal.aborted) setResult({ url, warning: availabilityWarning[availability.status] });
      } catch {
        if (!controller.signal.aborted) setResult(null);
      }
    }
    void load();
    const stopListening = subscribeRealtime(({ type }) => {
      if (type === "leave.changed") void load();
    });
    return () => {
      request?.abort();
      stopListening();
    };
  }, [url]);

  return result?.url === url && result.warning ? (
    <p role="status">
      <strong>{result.warning}</strong>
    </p>
  ) : null;
}

export function effortLabel(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  if (!hours) return `${remainder}m`;
  return remainder ? `${hours}h ${remainder}m` : `${hours}h`;
}

export function AssigneeWorkload({
  userId,
  dueDate,
  estimate,
  taskId,
}: {
  userId: string;
  dueDate: string;
  estimate: number | null;
  taskId?: string;
}) {
  const url = `/api/company/tasks/assignee-workload${query({ user_id: userId, due_date: dueDate, exclude_task_id: taskId })}`;
  const [result, setResult] = useState<{ url: string; workload: Workload | null } | null>(null);
  const [capacity, setCapacity] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const latestRequest = useRef(0);
  const currentLoad = useRef<AbortController | null>(null);

  const load = useCallback(
    async (signal?: AbortSignal) => {
      const request = ++latestRequest.current;
      try {
        const workload = await api<Workload>(url, { signal });
        if (!signal?.aborted && request === latestRequest.current) setResult({ url, workload });
      } catch {
        if (!signal?.aborted && request === latestRequest.current) setResult({ url, workload: null });
      }
    },
    [url],
  );
  useEffect(() => {
    if (!dueDate) return;
    const controller = new AbortController();
    currentLoad.current = controller;
    const timer = window.setTimeout(() => void load(controller.signal), 0);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [dueDate, load]);
  useLiveRefresh(["task."], () => {
    if (dueDate && !saving && currentLoad.current) void load(currentLoad.current.signal);
  });

  const workload = result?.url === url ? result.workload : null;
  if (!dueDate) return <p className="production-info wide">Choose a due date to see weekly workload.</p>;
  if (!workload) {
    return (
      <div className="production-info wide">
        <AssigneeDueDateWarning userId={userId} dueDate={dueDate} />
        <p role="status">{result?.url === url ? "Weekly workload is unavailable." : "Loading weekly workload…"}</p>
      </div>
    );
  }

  const remaining = workload.capacity_minutes - workload.assigned_minutes - (estimate ?? 60);
  async function saveCapacity() {
    const hours = Number(capacity);
    if (!capacity?.trim() || !Number.isFinite(hours) || hours < 0 || hours > 168) {
      setError("Enter a weekly capacity from 0 to 168 hours.");
      return;
    }
    const minutes = Math.round(hours * 60);
    setSaving(true);
    setError("");
    try {
      await api(`/api/company/tasks/assignee-workload/${userId}`, {
        method: "PATCH",
        json: { capacity_minutes: minutes },
      });
      setResult((current) =>
        current?.workload ? { ...current, workload: { ...current.workload, capacity_minutes: minutes } } : current,
      );
      setCapacity(null);
    } catch (reason) {
      setError(errorText(reason, "Could not update weekly capacity."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="production-info wide">
      <AssigneeDueDateWarning userId={userId} dueDate={dueDate} />
      <p role="status">
        <strong>
          {formatDate(workload.start)} to {formatDate(workload.end)}
        </strong>
        {` · ${workload.task_count} open ${workload.task_count === 1 ? "task" : "tasks"} · ${effortLabel(workload.assigned_minutes)} planned out of ${effortLabel(workload.capacity_minutes)} capacity`}
        <br />
        {`With this task: ${effortLabel(Math.abs(remaining))} ${remaining < 0 ? "over capacity" : "available"}.`}
      </p>
      {capacity === null ? (
        <button
          type="button"
          className="management-secondary-action"
          onClick={() => setCapacity(String(Number((workload.capacity_minutes / 60).toFixed(2))))}
        >
          Set weekly capacity
        </button>
      ) : (
        <div className="production-inline-actions">
          <label className="management-field">
            <span>Weekly capacity (hours)</span>
            <span className="management-input">
              <Clock3 aria-hidden="true" />
              <input
                type="number"
                min="0"
                max="168"
                step="any"
                value={capacity}
                onChange={(event) => setCapacity(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter") event.preventDefault();
                }}
                disabled={saving}
              />
            </span>
          </label>
          <button
            type="button"
            className="management-primary-action"
            disabled={saving}
            onClick={() => void saveCapacity()}
          >
            {saving ? "Saving…" : "Save capacity"}
          </button>
          <button
            type="button"
            className="management-secondary-action"
            disabled={saving}
            onClick={() => {
              setCapacity(null);
              setError("");
            }}
          >
            Cancel
          </button>
        </div>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
