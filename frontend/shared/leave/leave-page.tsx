"use client";

import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { CalendarDays, Check, ChevronLeft, ChevronRight, ClipboardList, Search, X } from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { OrbitLoader } from "../branding/orbit-loader";
import { Toast } from "../feedback/toast";
import { PersonPhoto } from "../people/person-photo";
import { api, errorText, formatDate, formatDateTime, query } from "../production/client";
import { subscribeRealtime } from "../realtime/realtime";
import "./leave.css";

const ENDPOINT = "/api/company/leave";
const WEEKS = 4;
const PAGE_SIZE = 50;
const WEEKDAYS = ["MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"];
const DAY_LABEL = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DURATIONS = { FULL_DAY: "Full day", FIRST_HALF: "First half", SECOND_HALF: "Second half" } as const;
const REQUEST_STATUS = { PENDING: "Pending", APPROVED: "Approved", REJECTED: "Rejected" } as const;
const AVAILABILITY = {
  AVAILABLE: "Available",
  HALF_DAY: "Half-day leave",
  ON_LEAVE: "On leave",
  PENDING: "Pending leave request",
  OFF: "Weekly off",
} as const;

type Duration = keyof typeof DURATIONS;
type RequestStatus = keyof typeof REQUEST_STATUS;
type Decision = Exclude<RequestStatus, "PENDING">;
type Availability = keyof typeof AVAILABILITY;
type LeaveRequest = {
  id: string;
  user_id: string;
  start_date: string;
  end_date: string;
  duration: Duration;
  status: RequestStatus;
  reason: string;
  decision_note: string;
  created_at: string;
  decided_at: string | null;
};
type Person = { user_id: string; name: string; code: string; role: "MANAGER" | "EMPLOYEE" };
type LeaveFeed = { today: string; timezone: string; working_days: string[]; requests: LeaveRequest[] };
type PersonalFeed = LeaveFeed & { total: number };
type TeamFeed = LeaveFeed & { start: string; end: string; people: Person[]; pending_requests: LeaveRequest[] };
type SelectedDay = { person: Person; date: string };
type CalendarView = "week" | "four-weeks";
type RosterFilter = { search: string; attentionOnly: boolean };

function dayAt(value: string, days: number) {
  const date = new Date(`${value}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

function weekdayIndex(value: string) {
  return (new Date(`${value}T00:00:00Z`).getUTCDay() + 6) % 7;
}

function shortDate(value: string) {
  return new Intl.DateTimeFormat("en-IN", { timeZone: "UTC", day: "numeric", month: "short" }).format(
    new Date(`${value}T00:00:00Z`),
  );
}

function datesLabel(start: string, end: string) {
  return start === end ? formatDate(start) : `${formatDate(start)} – ${formatDate(end)}`;
}

function dayStatus(working: boolean, requests: LeaveRequest[]): Availability {
  if (!working) return "OFF";
  const approved = requests.find((request) => request.status === "APPROVED");
  if (approved) return approved.duration === "FULL_DAY" ? "ON_LEAVE" : "HALF_DAY";
  return requests.some((request) => request.status === "PENDING") ? "PENDING" : "AVAILABLE";
}

function coversDay(request: LeaveRequest, date: string) {
  return request.start_date <= date && date <= request.end_date;
}

function useLeaveData<T>(path: string) {
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<{ path: string; revision: number; data: T | null; error: string } | null>(null);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);

  useEffect(() => {
    const request = new AbortController();
    void api<T>(path, { signal: request.signal }).then(
      (data) => {
        if (!request.signal.aborted) setResult({ path, revision, data, error: "" });
      },
      (error: unknown) => {
        if (!request.signal.aborted) {
          setResult({ path, revision, data: null, error: errorText(error, "Could not load leave information.") });
        }
      },
    );
    return () => request.abort();
  }, [path, revision]);

  useEffect(
    () =>
      subscribeRealtime((event) => {
        if (event.type === "leave.changed") refresh();
      }),
    [refresh],
  );

  const current = result?.path === path ? result : null;
  return {
    data: current?.data ?? null,
    error: current?.revision === revision ? current.error : "",
    loading: current?.revision !== revision,
    refresh,
  };
}

function LoadError({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div className="leave-error" role="alert">
      <p>{message}</p>
      <button type="button" className="leave-button" onClick={retry}>
        Retry
      </button>
    </div>
  );
}

function RequestSummary({ request, name }: { request: LeaveRequest; name?: string }) {
  return (
    <div className="leave-request-summary">
      <div className="leave-request-title">
        <strong>{name ?? datesLabel(request.start_date, request.end_date)}</strong>
        <span className="leave-status" data-state={request.status}>
          {REQUEST_STATUS[request.status]}
        </span>
      </div>
      <p>
        {name ? `${datesLabel(request.start_date, request.end_date)} · ` : ""}
        {DURATIONS[request.duration]} · Requested {formatDateTime(request.created_at)}
      </p>
      {request.reason && <p className="leave-note">{request.reason}</p>}
      {request.decided_at && <p>Decision recorded {formatDateTime(request.decided_at)}</p>}
      {request.decision_note && <p className="leave-note">{request.decision_note}</p>}
    </div>
  );
}

function LeaveDialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      className="leave-dialog"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
    >
      <header className="leave-heading">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="leave-button leave-icon" aria-label="Close details" onClick={close}>
          <X aria-hidden="true" />
        </button>
      </header>
      {children}
    </dialog>
  );
}

function TeamCalendar({
  data,
  start,
  view,
  filter,
  changeView,
  changeFilter,
  select,
}: {
  data: TeamFeed;
  start: string;
  view: CalendarView;
  filter: RosterFilter;
  changeView: (next: CalendarView) => void;
  changeFilter: (next: RosterFilter) => void;
  select: (day: SelectedDay) => void;
}) {
  const overview = view === "four-weeks";
  const dates = Array.from({ length: overview ? WEEKS * 7 : 7 }, (_, index) => {
    const date = dayAt(start, index);
    const weekday = weekdayIndex(date);
    return {
      date,
      label: formatDate(date),
      weekday,
      working: data.working_days.includes(WEEKDAYS[weekday]),
      weekStart: index % 7 === 0,
    };
  });
  const byPerson = new Map<string, LeaveRequest[]>();
  for (const request of data.requests) {
    const existing = byPerson.get(request.user_id) ?? [];
    existing.push(request);
    byPerson.set(request.user_id, existing);
  }
  const search = filter.search.trim().toLowerCase();
  const matching = data.people
    .filter((person) => `${person.name} ${person.code} ${person.role}`.toLowerCase().includes(search))
    .map((person) => {
      const requests = byPerson.get(person.user_id) ?? [];
      const cells = dates.map(({ date, label, working, weekStart }) => ({
        date,
        label,
        weekStart,
        status: dayStatus(
          working,
          requests.filter((request) => coversDay(request, date)),
        ),
      }));
      return { person, cells, attention: cells.some(({ status }) => status !== "AVAILABLE" && status !== "OFF") };
    });
  const needsAttention = matching.filter(({ attention }) => attention);
  const visible = filter.attentionOnly ? needsAttention : matching;

  return (
    <>
      <div className="leave-calendar-tools">
        <label className="leave-team-search">
          <Search aria-hidden="true" />
          <span className="leave-screen-reader">Search team members</span>
          <input
            type="search"
            placeholder="Search team members"
            value={filter.search}
            onChange={(event) => changeFilter({ ...filter, search: event.target.value })}
          />
        </label>
        <button
          type="button"
          className="leave-button leave-attention-filter"
          aria-pressed={filter.attentionOnly}
          title="Show people with leave or a pending request in this period"
          onClick={() => changeFilter({ ...filter, attentionOnly: !filter.attentionOnly })}
        >
          Needs attention <span>{needsAttention.length}</span>
        </button>
        <div className="leave-view-switch" role="group" aria-label="Availability calendar view">
          <button type="button" className="leave-button" aria-pressed={!overview} onClick={() => changeView("week")}>
            Week
          </button>
          <button
            type="button"
            className="leave-button"
            aria-pressed={overview}
            onClick={() => changeView("four-weeks")}
          >
            Four weeks
          </button>
        </div>
      </div>
      {visible.length ? (
        <div
          className="leave-calendar-scroll"
          tabIndex={0}
          aria-label="Scrollable team availability calendar"
          role="region"
        >
          <table className="leave-calendar" data-view={view} aria-label="Team availability by date">
            <thead>
              {overview && (
                <tr>
                  <th scope="col" rowSpan={2} className="leave-person">
                    Team member
                  </th>
                  {dates
                    .filter(({ weekStart }) => weekStart)
                    .map(({ date }) => (
                      <th key={date} colSpan={7} scope="colgroup" className="leave-week">
                        {shortDate(date)}
                      </th>
                    ))}
                </tr>
              )}
              <tr>
                {!overview && (
                  <th scope="col" className="leave-person">
                    Team member
                  </th>
                )}
                {dates.map(({ date, label, weekday, weekStart }) => (
                  <th
                    key={date}
                    scope="col"
                    title={label}
                    data-today={date === data.today || undefined}
                    className={weekStart ? "leave-week-start" : ""}
                  >
                    <span className="leave-date-label" aria-hidden="true">
                      {overview ? DAY_LABEL[weekday][0] : DAY_LABEL[weekday]}
                      {!overview && <strong>{Number(date.slice(8))}</strong>}
                    </span>
                    <span className="leave-screen-reader">{label}</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {visible.map(({ person, cells, attention }) => (
                <tr key={person.user_id} data-attention={attention || undefined}>
                  <th scope="row" className="leave-person">
                    <div className="leave-person-name">
                      <span className="leave-avatar" aria-hidden="true">
                        <PersonPhoto name={person.name} />
                      </span>
                      <span className="leave-person-label" title={person.name}>
                        <strong>{person.name}</strong>
                        <small>
                          {person.role === "MANAGER" ? "Manager" : "Employee"}
                          {person.code && ` · ${person.code}`}
                        </small>
                      </span>
                      {attention && <span className="leave-attention" role="img" aria-label="Needs attention" />}
                    </div>
                  </th>
                  {cells.map(({ date, label, status, weekStart }) => {
                    const description = `${person.name}, ${label}, ${AVAILABILITY[status]}`;
                    return (
                      <td key={date} className={weekStart ? "leave-week-start" : ""}>
                        <button
                          type="button"
                          className="leave-day"
                          data-state={status}
                          aria-current={date === data.today ? "date" : undefined}
                          aria-label={description}
                          title={description}
                          onClick={() => select({ person, date })}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="leave-empty">
          {matching.length
            ? "No matching team members need attention in this period."
            : data.people.length
              ? "No team members match this search."
              : "No managers or employees to show."}
        </p>
      )}
      <div className="leave-calendar-footer">
        <ul className="leave-legend" aria-label="Calendar statuses">
          {(Object.keys(AVAILABILITY) as Availability[]).map((status) => (
            <li key={status}>
              <span className="leave-swatch" data-state={status} aria-hidden="true" />
              {AVAILABILITY[status]}
            </li>
          ))}
        </ul>
        <span className="leave-roster-count" aria-live="polite">
          {visible.length} of {data.people.length} team members
        </span>
      </div>
    </>
  );
}

function ReviewRequest({
  request,
  name,
  close,
  decided,
}: {
  request: LeaveRequest;
  name: string;
  close: () => void;
  decided: (status: Decision) => void;
}) {
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const noteId = useId();

  async function decide(status: Decision) {
    setSaving(true);
    setProblem("");
    try {
      await api(`${ENDPOINT}/requests/${request.id}`, {
        method: "PATCH",
        json: { status, decision_note: note.trim() },
      });
      decided(status);
    } catch (error) {
      setProblem(errorText(error, "Could not record the decision."));
      setSaving(false);
    }
  }

  return (
    <LeaveDialog title="Review leave request" close={close}>
      <RequestSummary request={request} name={name} />
      <div className="leave-field">
        <label htmlFor={noteId}>
          Decision note <span>Optional</span>
        </label>
        <textarea
          id={noteId}
          rows={3}
          maxLength={500}
          value={note}
          onChange={(event) => setNote(event.target.value)}
          disabled={saving}
        />
      </div>
      {problem && (
        <p className="leave-error-copy" role="alert">
          {problem}
        </p>
      )}
      <div className="leave-actions">
        <button type="button" className="leave-button" disabled={saving} onClick={() => void decide("REJECTED")}>
          Reject
        </button>
        <button
          type="button"
          className="leave-button leave-primary"
          disabled={saving}
          onClick={() => void decide("APPROVED")}
        >
          <Check aria-hidden="true" /> Approve
        </button>
      </div>
    </LeaveDialog>
  );
}

export function TeamAvailabilityPage() {
  const [rangeStart, setRangeStart] = useState("");
  const [selectedWeek, setSelectedWeek] = useState("");
  const [view, setView] = useState<CalendarView>("week");
  const [filter, setFilter] = useState<RosterFilter>({ search: "", attentionOnly: false });
  const [selectedDay, setSelectedDay] = useState<SelectedDay | null>(null);
  const [review, setReview] = useState<LeaveRequest | null>(null);
  const [notice, setNotice] = useState("");
  const range = rangeStart ? query({ start: rangeStart, end: dayAt(rangeStart, WEEKS * 7 - 1) }) : "";
  const { data, error, loading, refresh } = useLeaveData<TeamFeed>(`${ENDPOINT}/calendar${range}`);
  const visibleWeeks = view === "week" ? 1 : WEEKS;
  const visibleStart = selectedWeek || data?.start || "";
  const visibleEnd = visibleStart ? dayAt(visibleStart, visibleWeeks * 7 - 1) : "";
  const currentWeek = data ? dayAt(data.today, -weekdayIndex(data.today)) : "";

  function showRange(start: string, weeks: number) {
    setSelectedWeek(start);
    if (data && (start < data.start || dayAt(start, weeks * 7 - 1) > data.end)) {
      setRangeStart(start === currentWeek ? "" : start);
    }
  }

  function changeView(next: CalendarView) {
    if (view === next) return;
    setView(next);
    showRange(visibleStart, next === "week" ? 1 : WEEKS);
  }

  const personName = (id: string) => data?.people.find((person) => person.user_id === id)?.name ?? "Team member";
  const dayRequests =
    selectedDay && data
      ? data.requests.filter(
          (request) => request.user_id === selectedDay.person.user_id && coversDay(request, selectedDay.date),
        )
      : [];
  const selectedWeekday = selectedDay ? weekdayIndex(selectedDay.date) : 0;
  const selectedStatus = dayStatus(data?.working_days.includes(WEEKDAYS[selectedWeekday]) ?? false, dayRequests);

  return (
    <>
      <DashboardHero
        title=""
        highlight="Team Availability"
        description="Check who is available and review staff leave requests."
        compact
      />
      <div className="dash-content leave-page">
        <Toast message={notice} onClose={() => setNotice("")} />
        <section className="leave-panel" aria-labelledby="leave-calendar-title" aria-busy={loading}>
          <header className="leave-heading">
            <div>
              <h2 id="leave-calendar-title">Availability calendar</h2>
              {data && (
                <p>
                  {datesLabel(visibleStart, visibleEnd)} · {data.timezone}
                </p>
              )}
            </div>
            <div className="leave-actions">
              <button
                type="button"
                className="leave-button leave-icon"
                aria-label={view === "week" ? "Previous week" : "Previous four weeks"}
                disabled={!data || loading}
                onClick={() => showRange(dayAt(visibleStart, -visibleWeeks * 7), visibleWeeks)}
              >
                <ChevronLeft aria-hidden="true" />
              </button>
              <button
                type="button"
                className="leave-button"
                disabled={!data || loading || visibleStart === currentWeek}
                onClick={() => showRange(currentWeek, visibleWeeks)}
              >
                This week
              </button>
              <button
                type="button"
                className="leave-button leave-icon"
                aria-label={view === "week" ? "Next week" : "Next four weeks"}
                disabled={!data || loading}
                onClick={() => showRange(dayAt(visibleStart, visibleWeeks * 7), visibleWeeks)}
              >
                <ChevronRight aria-hidden="true" />
              </button>
            </div>
          </header>
          {error && <LoadError message={error} retry={refresh} />}
          {loading && !data && (
            <div className="leave-loading">
              <OrbitLoader size={42} label="Loading team availability" />
            </div>
          )}
          {data && (
            <TeamCalendar
              data={data}
              start={visibleStart}
              view={view}
              filter={filter}
              changeView={changeView}
              changeFilter={setFilter}
              select={setSelectedDay}
            />
          )}
        </section>
        {data && (
          <section className="leave-panel" aria-labelledby="leave-pending-title">
            <header className="leave-heading">
              <h2 id="leave-pending-title">Pending requests</h2>
              <span className="leave-count">{data.pending_requests.length}</span>
            </header>
            {data.pending_requests.length ? (
              <ul className="leave-request-list">
                {data.pending_requests.map((request) => (
                  <li key={request.id}>
                    <RequestSummary request={request} name={personName(request.user_id)} />
                    <button type="button" className="leave-button" onClick={() => setReview(request)}>
                      Review request
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="leave-empty">No pending leave requests.</p>
            )}
          </section>
        )}
      </div>
      {selectedDay && (
        <LeaveDialog title={selectedDay.person.name} close={() => setSelectedDay(null)}>
          <div className="leave-request-title">
            <strong>{formatDate(selectedDay.date)}</strong>
            <span className="leave-status" data-state={selectedStatus}>
              {AVAILABILITY[selectedStatus]}
            </span>
          </div>
          {dayRequests.map((request) => (
            <div className="leave-day-detail" key={request.id}>
              <RequestSummary request={request} />
              {request.status === "PENDING" && (
                <button
                  type="button"
                  className="leave-button"
                  onClick={() => {
                    setSelectedDay(null);
                    setReview(request);
                  }}
                >
                  Review request
                </button>
              )}
            </div>
          ))}
        </LeaveDialog>
      )}
      {review && (
        <ReviewRequest
          key={review.id}
          request={review}
          name={personName(review.user_id)}
          close={() => setReview(null)}
          decided={(status) => {
            setReview((current) => (current?.id === review.id ? null : current));
            setNotice(`Leave request ${REQUEST_STATUS[status].toLowerCase()}.`);
            refresh();
          }}
        />
      )}
    </>
  );
}

export function MyLeavePage() {
  const [page, setPage] = useState(0);
  const [duration, setDuration] = useState<Duration>("FULL_DAY");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState("");
  const [notice, setNotice] = useState("");
  const { data, error, loading, refresh } = useLeaveData<PersonalFeed>(
    `${ENDPOINT}/me${query({ offset: page * PAGE_SIZE, limit: PAGE_SIZE })}`,
  );
  const startDate = start || data?.today || "";
  const endDate = duration === "FULL_DAY" && end >= startDate ? end : startDate;
  const startId = useId();
  const endId = useId();
  const reasonId = useId();

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || !startDate) return;
    setSaving(true);
    setProblem("");
    try {
      await api(`${ENDPOINT}/me`, {
        method: "POST",
        json: { start_date: startDate, end_date: endDate, duration, reason: reason.trim() },
      });
      setStart("");
      setEnd("");
      setReason("");
      setDuration("FULL_DAY");
      setPage(0);
      setNotice("Leave request submitted.");
      refresh();
    } catch (error) {
      setProblem(errorText(error, "Could not submit your request."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <DashboardHero
        title=""
        highlight="My Leave"
        description="Request time off and see the status of past requests."
        compact
      />
      <div className="dash-content leave-page leave-personal">
        <Toast message={notice} onClose={() => setNotice("")} />
        <section className="leave-panel" aria-labelledby="leave-form-title">
          <header className="leave-heading">
            <h2 id="leave-form-title">
              <CalendarDays aria-hidden="true" /> Request leave
            </h2>
          </header>
          <form className="leave-form" onSubmit={(event) => void submit(event)}>
            <fieldset disabled={saving}>
              <legend>Duration</legend>
              <div className="leave-choices">
                {(Object.keys(DURATIONS) as Duration[]).map((value) => (
                  <label key={value}>
                    <input
                      type="radio"
                      name="leave-duration"
                      value={value}
                      checked={duration === value}
                      onChange={() => setDuration(value)}
                    />
                    <span>{DURATIONS[value]}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="leave-dates">
              <div className="leave-field">
                <label htmlFor={startId}>{duration === "FULL_DAY" ? "Start date" : "Date"}</label>
                <LooplessDate
                  id={startId}
                  value={startDate}
                  onValueChange={setStart}
                  ariaLabel={duration === "FULL_DAY" ? "Start date" : "Date"}
                  clearable={false}
                  disabled={saving}
                />
              </div>
              {duration === "FULL_DAY" && (
                <div className="leave-field">
                  <label htmlFor={endId}>End date</label>
                  <LooplessDate
                    id={endId}
                    value={endDate}
                    onValueChange={setEnd}
                    ariaLabel="End date"
                    min={startDate}
                    clearable={false}
                    disabled={saving}
                  />
                </div>
              )}
            </div>
            <div className="leave-field">
              <label htmlFor={reasonId}>
                Reason <span>Optional</span>
              </label>
              <textarea
                id={reasonId}
                rows={3}
                maxLength={500}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                disabled={saving}
              />
            </div>
            {problem && (
              <p className="leave-error-copy" role="alert">
                {problem}
              </p>
            )}
            <button type="submit" className="leave-button leave-primary" disabled={saving || !startDate}>
              {saving ? "Submitting…" : "Submit request"}
            </button>
          </form>
        </section>
        <section className="leave-panel" aria-labelledby="leave-history-title" aria-busy={loading}>
          <header className="leave-heading">
            <h2 id="leave-history-title">
              <ClipboardList aria-hidden="true" /> Request history
            </h2>
          </header>
          {error && <LoadError message={error} retry={refresh} />}
          {loading && !data && (
            <div className="leave-loading">
              <OrbitLoader size={42} label="Loading leave requests" />
            </div>
          )}
          {data &&
            (data.requests.length ? (
              <ul className="leave-request-list">
                {data.requests.map((request) => (
                  <li key={request.id}>
                    <RequestSummary request={request} />
                  </li>
                ))}
              </ul>
            ) : (
              <p className="leave-empty">You haven&apos;t requested leave yet.</p>
            ))}
          {data && (page > 0 || data.total > PAGE_SIZE) && (
            <div className="leave-actions leave-pagination">
              <button
                type="button"
                className="leave-button"
                disabled={page === 0 || loading}
                onClick={() => setPage(page - 1)}
              >
                Previous
              </button>
              <button
                type="button"
                className="leave-button"
                disabled={(page + 1) * PAGE_SIZE >= data.total || loading}
                onClick={() => setPage(page + 1)}
              >
                Next
              </button>
            </div>
          )}
        </section>
      </div>
    </>
  );
}
