"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Copy, X } from "lucide-react";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import "../styles/calendar-plan.css";

type Choice = { id: string; name: string };
type PlanRow = { id: number; title: string; date: string; recorded: string };
type SourceRow = { title: string; entry_date: string; no_post: boolean };
type Send = <T>(url: string, init?: RequestInit) => Promise<T>;

const RECORDING = [
  { value: "", label: "Choose status" },
  { value: "recorded", label: "Recorded" },
  { value: "unrecorded", label: "Unrecorded" },
];
const MAX_VIDEOS = 50;

function shiftDate(date: string, days: number) {
  const value = new Date(`${date}T00:00:00Z`);
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}

export function CalendarPlanDialog({
  base,
  role,
  clients,
  defaultClient,
  initialDate,
  send,
  onClose,
  onSaved,
}: {
  base: string;
  role: "ADMIN" | "CLIENT" | "STAFF";
  clients: Choice[];
  defaultClient: string;
  initialDate: string;
  send: Send;
  onClose: () => void;
  onSaved: (count: number) => void;
}) {
  const [client, setClient] = useState(defaultClient || (clients.length === 1 ? clients[0].id : ""));
  const [services, setServices] = useState<Choice[]>([]);
  const [service, setService] = useState("");
  const [assignees, setAssignees] = useState<Choice[]>([]);
  const [assignee, setAssignee] = useState("");
  const [firstDate, setFirstDate] = useState(initialDate);
  const [recorded, setRecorded] = useState("");
  const [pasted, setPasted] = useState("");
  const [rows, setRows] = useState<PlanRow[]>([]);
  const [requestId, setRequestId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [serviceError, setServiceError] = useState("");

  useEffect(() => {
    if (!client && role !== "CLIENT") return;
    const controller = new AbortController();
    const filter = role === "CLIENT" ? "" : `?client_id=${encodeURIComponent(client)}`;
    void send<Choice[]>(`${base}/services${filter}`, { signal: controller.signal })
      .then((items) => {
        if (!controller.signal.aborted) {
          setServices(items);
          if (items.length === 1) setService(items[0].id);
        }
      })
      .catch((reason) => {
        if (!controller.signal.aborted)
          setServiceError(reason instanceof Error ? reason.message : "Could not load services.");
      });
    return () => controller.abort();
  }, [base, client, role, send]);

  useEffect(() => {
    if (role !== "ADMIN") return;
    const controller = new AbortController();
    void send<Choice[]>("/api/company/tasks/assignee-options", { signal: controller.signal })
      .then((items) => !controller.signal.aborted && setAssignees(items))
      .catch(() => undefined);
    return () => controller.abort();
  }, [role, send]);

  useEffect(() => {
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !busy && !event.defaultPrevented) onClose();
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [busy, onClose]);

  function previewPaste() {
    setError("");
    const lines = pasted
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (!firstDate || lines.length < 1 || lines.length > MAX_VIDEOS)
      return setError(`Choose a first date and paste 1–${MAX_VIDEOS} video titles.`);
    setRows(
      lines.map((line, id) => {
        const match = /^(\d{4}-\d{2}-\d{2})\t(.+)$/.exec(line);
        return { id, title: (match ? match[2] : line).trim(), date: match?.[1] ?? shiftDate(firstDate, id), recorded };
      }),
    );
  }

  async function copyLastWeek() {
    setError("");
    if (!firstDate || (role !== "CLIENT" && !client))
      return setError("Choose a client and the first date of the new week.");
    setBusy(true);
    try {
      const params = new URLSearchParams({ start: shiftDate(firstDate, -7), end: shiftDate(firstDate, -1) });
      if (role !== "CLIENT") params.set("client_id", client);
      const { items } = await send<{ items: SourceRow[] }>(`${base}?${params}`);
      const videos = items.filter((item) => !item.no_post && item.title.trim());
      if (videos.length === 0 || videos.length > MAX_VIDEOS)
        throw new Error(
          videos.length
            ? `Choose a week with up to ${MAX_VIDEOS} videos.`
            : "No videos were planned in the previous seven days.",
        );
      setRows(
        videos.map((item, id) => ({
          id,
          title: item.title,
          date: shiftDate(item.entry_date, 7),
          recorded: "unrecorded",
        })),
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not copy the week.");
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (busy) return;
    if ((!client && role !== "CLIENT") || !service) return setError("Choose a client and service first.");
    if (rows.some((row) => !row.date || !row.title.trim() || row.title.trim().length > 200 || !row.recorded))
      return setError("Every video needs a date, recording status, and a title of up to 200 characters.");
    if (assignee && !rows.some((row) => row.recorded === "recorded"))
      return setError("Choose Recorded for at least one video, or leave the batch unassigned.");
    if (!rows.length) return;
    const key = requestId || crypto.randomUUID();
    setRequestId(key);
    setBusy(true);
    try {
      const { count } = await send<{ count: number }>(`${base}/plan`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          request_id: key,
          ...(role !== "CLIENT" ? { client_id: client } : {}),
          service_id: service,
          ...(assignee ? { assignee_user_id: assignee } : {}),
          items: rows.map((row) => ({
            entry_date: row.date,
            title: row.title.trim(),
            recorded: row.recorded === "recorded",
          })),
        }),
      });
      onSaved(count);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save the plan.");
    } finally {
      setBusy(false);
    }
  }

  const updateRow = (id: number, value: Partial<PlanRow>) =>
    setRows((current) => current.map((row) => (row.id === id ? { ...row, ...value } : row)));

  return (
    <div
      className="cal-dialog-backdrop"
      role="presentation"
      onClick={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <section
        className="cal-dialog cal-plan-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="calendar-plan-title"
      >
        <header>
          <div>
            <h2 id="calendar-plan-title">Bulk plan videos</h2>
            <p>Preview the plan before adding linked tasks to your calendar.</p>
          </div>
          <button
            type="button"
            className="cal-icon-button"
            aria-label="Close bulk plan"
            onClick={onClose}
            disabled={busy}
          >
            <X />
          </button>
        </header>
        <form className="cal-form" onSubmit={(event) => void save(event)}>
          {role !== "CLIENT" && (
            <label className="cal-field">
              <span>Client</span>
              <LooplessSelect
                ariaLabel="Plan client"
                value={client}
                disabled={busy}
                onValueChange={(value) => {
                  setClient(value);
                  setServices([]);
                  setService("");
                  setServiceError("");
                  setRows([]);
                }}
                options={[
                  { value: "", label: "Choose client" },
                  ...clients.map((item) => ({ value: item.id, label: item.name })),
                ]}
              />
            </label>
          )}
          <label className="cal-field">
            <span>Service</span>
            <LooplessSelect
              ariaLabel="Plan service"
              value={service}
              disabled={busy}
              onValueChange={setService}
              options={[
                { value: "", label: "Choose service" },
                ...services.map((item) => ({ value: item.id, label: item.name })),
              ]}
            />
          </label>
          {role === "ADMIN" && (
            <label className="cal-field">
              <span>Assign recorded videos to</span>
              <LooplessSelect
                ariaLabel="Plan editor"
                value={assignee}
                disabled={busy}
                onValueChange={setAssignee}
                options={[
                  { value: "", label: "Leave unassigned" },
                  ...assignees.map((item) => ({ value: item.id, label: item.name })),
                ]}
              />
            </label>
          )}
          {rows.length === 0 ? (
            <>
              <label className="cal-field">
                <span>First posting date</span>
                <LooplessDate
                  value={firstDate}
                  onValueChange={setFirstDate}
                  ariaLabel="Plan first date"
                  clearable={false}
                  disabled={busy}
                />
              </label>
              <label className="cal-field">
                <span>Default recording status</span>
                <LooplessSelect
                  value={recorded}
                  onValueChange={setRecorded}
                  ariaLabel="Plan recording status"
                  options={RECORDING}
                  disabled={busy}
                />
              </label>
              <label className="cal-field wide">
                <span>Paste one title per line, or a date and title separated by a tab</span>
                <textarea rows={5} value={pasted} onChange={(event) => setPasted(event.target.value)} disabled={busy} />
              </label>
            </>
          ) : (
            <ol className="cal-plan-rows">
              {rows.map((row, index) => (
                <li key={row.id}>
                  <label className="cal-field">
                    <span>Video {index + 1}</span>
                    <input
                      value={row.title}
                      maxLength={200}
                      onChange={(event) => updateRow(row.id, { title: event.target.value })}
                      disabled={busy}
                      required
                    />
                  </label>
                  <label className="cal-field">
                    <span>Posting date</span>
                    <LooplessDate
                      ariaLabel={`Video ${index + 1} date`}
                      value={row.date}
                      onValueChange={(date) => updateRow(row.id, { date })}
                      clearable={false}
                      disabled={busy}
                    />
                  </label>
                  <label className="cal-field">
                    <span>Recording status</span>
                    <LooplessSelect
                      ariaLabel={`Video ${index + 1} recording status`}
                      value={row.recorded}
                      onValueChange={(value) => updateRow(row.id, { recorded: value })}
                      options={RECORDING}
                      disabled={busy}
                    />
                  </label>
                  <button
                    type="button"
                    className="cal-icon-button"
                    aria-label={`Remove video ${index + 1}`}
                    aria-disabled={rows.length === 1}
                    disabled={busy || rows.length === 1}
                    onClick={() => setRows((current) => current.filter((item) => item.id !== row.id))}
                  >
                    <X />
                  </button>
                </li>
              ))}
            </ol>
          )}
          {(error || serviceError) && (
            <p className="cal-form-message" role="alert">
              {error || serviceError}
            </p>
          )}
          <div className="cal-plan-actions">
            {rows.length ? (
              <>
                <button
                  type="button"
                  className="cal-btn"
                  disabled={busy}
                  onClick={() => {
                    setRows([]);
                    setError("");
                  }}
                >
                  Back
                </button>
                <button type="submit" className="cal-btn primary" disabled={busy}>
                  {busy ? "Saving…" : `Add ${rows.length} ${rows.length === 1 ? "video" : "videos"}`}
                </button>
              </>
            ) : (
              <>
                <button type="button" className="cal-btn" disabled={busy} onClick={() => void copyLastWeek()}>
                  <Copy /> Copy last week
                </button>
                <button
                  type="button"
                  className="cal-btn primary"
                  disabled={busy}
                  onClick={(event) => {
                    event.preventDefault();
                    previewPaste();
                  }}
                >
                  Preview dates
                </button>
              </>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
