"use client";

/*
 * Earnings (owner request 2026-11-28, Admin only): for every approved video, what came in from
 * the client, the manager's commission on it, and what the Admin kept. Work only: salaries and
 * payments are on the Dashboard (owner decision 2026-12-02). Built so anyone can
 * read it at a glance: four big numbers, one picture per day/week/month, and one card per person
 * with a split bar (blue = paid to them, green = yours).
 * Data: GET /company/finance/team-earnings (the server refuses everyone but the Admin).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronUp, Clapperboard, HandCoins, PiggyBank, UserRound } from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { TableSkeleton } from "@/components/production/production-ui";
import { PERIOD_OPTIONS, api, errorText, formatDate, money, query, today } from "@/lib/production/client";
import type { ReportPeriod } from "@/lib/production/types";
import { useLiveRefresh } from "@loopless-shared/realtime/realtime";
import { PersonPhoto } from "@loopless-shared/people/person-photo";
import "@/styles/organization.css";
import "@/styles/production.css";
import "@/styles/earnings.css";

type Role = "ADMIN" | "MANAGER" | "EMPLOYEE" | "NONE";
type Person = {
  id: string | null;
  name: string;
  role: Role;
  image_url?: string | null;
  videos: number;
  value: string;
  pay: string;
  pay_kind: "COMMISSION" | "SALARY" | "NONE";
  profit: string;
};
type Line = {
  task_id: string;
  code: string;
  day: string;
  title: string;
  client_name: string;
  service_name: string;
  person_id: string | null;
  value: string;
  pay: string | null;
  profit: string;
};
type Point = { start: string; value: string; pay: string; profit: string };
type Earnings = {
  period: { period: ReportPeriod; start: string | null; end: string | null };
  currency: string;
  bucket: "day" | "week" | "month";
  videos: number;
  value: string;
  team_pay: string;
  profit: string;
  own_work: string;
  own_videos: number;
  people: Person[];
  points: Point[];
  lines: Line[];
};
type Show = (amount: string | number) => string;

const ROLE_TEXT: Record<Role, string> = {
  ADMIN: "You",
  MANAGER: "Manager",
  EMPLOYEE: "Employee",
  NONE: "Not assigned",
};
const BUCKET_TEXT = { day: "DAY BY DAY", week: "WEEK BY WEEK", month: "MONTH BY MONTH" };

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function barLabel(bucket: Earnings["bucket"], start: string): string {
  const date = new Date(`${start}T00:00:00`);
  if (bucket === "month") return new Intl.DateTimeFormat("en-IN", { month: "short" }).format(date);
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(date);
}

export function EarningsPage() {
  const [period, setPeriod] = useState<ReportPeriod>("last_30_days");
  const [start, setStart] = useState(`${today().slice(0, 7)}-01`);
  const [end, setEnd] = useState(today());
  const [data, setData] = useState<Earnings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  // Day / week / month grouping for the graph and the profit table (owner request 2026-11-29).
  const [bucket, setBucket] = useState<Earnings["bucket"] | null>(null);
  const [todayData, setTodayData] = useState<Earnings | null>(null);

  const custom = period === "custom";
  const range = query({ period, start: custom ? start : null, end: custom ? end : null, bucket });

  const load = useCallback(async () => {
    if (custom && (!start || !end)) return;
    setLoading(true);
    setError("");
    try {
      const [chosen, todays] = await Promise.all([
        api<Earnings>(`/api/company/finance/team-earnings${range}`),
        api<Earnings>(`/api/company/finance/team-earnings${query({ period: "today" })}`).catch(() => null),
      ]);
      setData(chosen);
      setTodayData(todays);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load earnings."));
    } finally {
      setLoading(false);
    }
  }, [range, custom, start, end]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 200);
    return () => window.clearTimeout(timer);
  }, [load]);
  useLiveRefresh(["task."], () => void load());

  const currency = data?.currency ?? "INR";
  const show = useCallback<Show>((amount) => money(amount, currency), [currency]);
  const periodText = data?.period.start
    ? data.period.start === data.period.end
      ? formatDate(data.period.start)
      : `${formatDate(data.period.start)} – ${formatDate(data.period.end)}`
    : "All time";

  return (
    <>
      <DashboardHero
        title=""
        highlight="Earnings"
        description="What every video brought in, the managers' commission on it, and what you kept."
        compact
      />
      <div className="dash-content">
        <section className="organization-workspace production-workspace earn-page" aria-live="polite">
          <header className="management-toolbar">
            <div>
              <span>Showing</span>
              <strong>{periodText}</strong>
            </div>
          </header>
          <div className="organization-tools production-period">
            <LooplessSelect
              value={period}
              onValueChange={(value) => setPeriod(value as ReportPeriod)}
              ariaLabel="Period"
              options={PERIOD_OPTIONS}
            />
            {custom && (
              <>
                <LooplessDate value={start} onValueChange={setStart} ariaLabel="From" max={end || undefined} />
                <LooplessDate value={end} onValueChange={setEnd} ariaLabel="To" min={start || undefined} />
              </>
            )}
          </div>

          {error ? (
            <div className="organization-state">
              <h3>{error}</h3>
              <button type="button" onClick={() => void load()}>
                Retry
              </button>
            </div>
          ) : loading && !data ? (
            <TableSkeleton />
          ) : data ? (
            <div className={`earn-body${loading ? " refreshing" : ""}`}>
              {todayData && <TodayStrip data={todayData} show={show} />}
              <BigNumbers data={data} show={show} />
              <Chart data={data} show={show} onBucket={setBucket} />
              <ProfitTable data={data} show={show} />
              <section className="earn-people" aria-label="Earnings by person">
                <h2>Who earned what</h2>
                {data.people.length === 0 ? (
                  <p className="production-muted">No approved videos in this period yet.</p>
                ) : (
                  <div className="earn-people-grid">
                    {data.people.map((person) => {
                      const key = person.id ?? "none";
                      return (
                        <PersonCard
                          key={key}
                          person={person}
                          lines={data.lines.filter((line) => line.person_id === person.id)}
                          show={show}
                          open={open === key}
                          onToggle={() => setOpen((current) => (current === key ? null : key))}
                        />
                      );
                    })}
                  </div>
                )}
              </section>
            </div>
          ) : null}
        </section>
      </div>
    </>
  );
}

function BigNumbers({ data, show }: { data: Earnings; show: Show }) {
  const value = Number(data.value);
  const kept = Number(data.profit);
  const share = value > 0 ? Math.round((kept / value) * 100) : null;
  return (
    <div className="earn-big">
      <article>
        <span className="earn-big-icon in">
          <Clapperboard aria-hidden="true" />
        </span>
        <small>Work brought in</small>
        <strong>{show(data.value)}</strong>
        <em>{plural(data.videos, "video")} approved</em>
      </article>
      <article>
        <span className="earn-big-icon team">
          <HandCoins aria-hidden="true" />
        </span>
        <small>Manager commission</small>
        <strong>{show(data.team_pay)}</strong>
        <em>Earned by managers on their videos</em>
      </article>
      <article className={`kept${kept < 0 ? " loss" : ""}`}>
        <span className="earn-big-icon kept">
          <PiggyBank aria-hidden="true" />
        </span>
        <small>You kept</small>
        <strong>{show(data.profit)}</strong>
        <em>{share === null ? "No work yet" : `${share}% of the work`}</em>
      </article>
      <article>
        <span className="earn-big-icon me">
          <UserRound aria-hidden="true" />
        </span>
        <small>Your own work</small>
        <strong>{show(data.own_work)}</strong>
        <em>{data.own_videos ? `${plural(data.own_videos, "video")} by you · all yours` : "No videos by you"}</em>
      </article>
    </div>
  );
}

/** Today at a glance, whatever period is chosen below (owner request 2026-11-29). */
function TodayStrip({ data, show }: { data: Earnings; show: Show }) {
  const kept = Number(data.profit);
  const day = data.period.start ? new Date(`${data.period.start}T00:00:00`) : null;
  return (
    <div className="earn-today" aria-label="Today">
      <div>
        <span>TODAY</span>
        <strong>
          {day ? new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" }).format(day) : ""}
        </strong>
      </div>
      <p>
        <small>Came in</small>
        <b>{show(data.value)}</b>
      </p>
      <p>
        <small>Manager commission</small>
        <b>{show(data.team_pay)}</b>
      </p>
      <p className={kept < 0 ? "loss" : "kept"}>
        <small>You kept today</small>
        <b>{show(data.profit)}</b>
      </p>
      <p>
        <small>Videos</small>
        <b>{data.videos}</b>
      </p>
    </div>
  );
}

/** Day-wise / week-wise / month-wise profit, newest first (owner request 2026-11-29). */
function ProfitTable({ data, show }: { data: Earnings; show: Show }) {
  const rows = [...data.points].reverse().filter((point) => Number(point.value) !== 0 || Number(point.pay) !== 0);
  const title = { day: "Day-wise profit", week: "Week-wise profit", month: "Month-wise profit" }[data.bucket];
  const label = (start: string) => {
    const date = new Date(`${start}T00:00:00`);
    if (data.bucket === "day")
      return new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" }).format(date);
    if (data.bucket === "week")
      return `Week of ${new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(date)}`;
    return new Intl.DateTimeFormat("en-IN", { month: "long", year: "numeric" }).format(date);
  };
  return (
    <article className="company-dashboard-panel production-dash-panel earn-profit-table">
      <header>
        <div>
          <span>EARNINGS AND PROFIT</span>
          <h2>{title}</h2>
        </div>
      </header>
      {rows.length === 0 ? (
        <p className="production-muted earn-profit-empty">No approved work or pay in this period.</p>
      ) : (
        <div className="earn-profit-wrap">
          <table>
            <thead>
              <tr>
                <th>{data.bucket === "day" ? "Day" : data.bucket === "week" ? "Week" : "Month"}</th>
                <th className="num">Came in</th>
                <th className="num">Manager commission</th>
                <th className="num">You kept</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((point) => (
                <tr key={point.start}>
                  <td>{label(point.start)}</td>
                  <td className="num">{show(point.value)}</td>
                  <td className="num">{show(point.pay)}</td>
                  <td className={`num ${Number(point.profit) < 0 ? "loss" : "kept"}`}>{show(point.profit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}

function Chart({
  data,
  show,
  onBucket,
}: {
  data: Earnings;
  show: Show;
  onBucket: (bucket: Earnings["bucket"]) => void;
}) {
  const highest = useMemo(
    () => Math.max(1, ...data.points.map((point) => Math.max(Number(point.value), Number(point.pay)))),
    [data.points],
  );
  return (
    <article className="company-dashboard-panel production-dash-panel earn-chart-panel">
      <header>
        <div>
          <span>{BUCKET_TEXT[data.bucket]}</span>
          <h2>Came in, commission and kept</h2>
        </div>
        <div className="earn-views" role="tablist" aria-label="Group by">
          {(["day", "week", "month"] as const).map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={data.bucket === item}
              className={data.bucket === item ? "active" : undefined}
              onClick={() => onBucket(item)}
            >
              {item === "day" ? "Day-wise" : item === "week" ? "Week-wise" : "Month-wise"}
            </button>
          ))}
        </div>
        <div className="earn-legend" aria-hidden="true">
          <span>
            <i className="kept" /> You kept
          </span>
          <span>
            <i className="team" /> Manager commission
          </span>
          <span>
            <i className="loss" /> Commission more than the price
          </span>
        </div>
      </header>
      <div className="earn-bars" role="list" aria-label="Earnings over time">
        {data.points.map((point) => {
          const value = Number(point.value);
          const pay = Number(point.pay);
          const kept = Math.max(value - pay, 0);
          const covered = Math.min(pay, value);
          const loss = Math.max(pay - value, 0);
          const height = (amount: number) => `${(amount / highest) * 100}%`;
          return (
            <div
              key={point.start}
              className="earn-bar-col"
              role="listitem"
              title={`${barLabel(data.bucket, point.start)}: came in ${show(value)}, paid ${show(pay)}, kept ${show(point.profit)}`}
            >
              <div className="earn-bar-stack">
                {loss > 0 && <i className="loss" style={{ height: height(loss) }} />}
                {kept > 0 && <i className="kept" style={{ height: height(kept) }} />}
                {covered > 0 && <i className="team" style={{ height: height(covered) }} />}
              </div>
              <small>{barLabel(data.bucket, point.start)}</small>
            </div>
          );
        })}
      </div>
    </article>
  );
}

function PersonCard({
  person,
  lines,
  show,
  open,
  onToggle,
}: {
  person: Person;
  lines: Line[];
  show: Show;
  open: boolean;
  onToggle: () => void;
}) {
  const value = Number(person.value);
  const pay = Number(person.pay);
  const kept = Number(person.profit);
  const first = person.name.split(/\s+/)[0] || person.name;
  const paidWidth = value > 0 ? Math.min((pay / value) * 100, 100) : pay > 0 ? 100 : 0;
  const keptWidth = value > 0 ? Math.max((kept / value) * 100, 0) : 0;
  const payText =
    person.pay_kind === "COMMISSION"
      ? `${show(pay)} to ${first} (commission)`
      : person.pay_kind === "SALARY"
        ? "On salary · no commission per video"
        : person.role === "ADMIN"
          ? "Nothing to pay: you did it"
          : "Nobody to pay";
  return (
    <article className={`earn-person ${person.role.toLowerCase()}`}>
      <header>
        <b aria-hidden="true" style={person.image_url ? { overflow: "hidden" } : undefined}>
          <PersonPhoto name={person.name} image={person.image_url} />
        </b>
        <div>
          <strong>{person.role === "ADMIN" ? `${person.name} (you)` : person.name}</strong>
          <small>
            {ROLE_TEXT[person.role]} · {plural(person.videos, "video")}
          </small>
        </div>
      </header>
      <p className="earn-person-in">
        <span>Came in</span>
        <strong>{show(value)}</strong>
      </p>
      <div className="earn-split" role="img" aria-label={`${payText}; ${show(kept)} for you`}>
        {paidWidth > 0 && <i className={kept < 0 ? "loss" : "team"} style={{ width: `${paidWidth}%` }} />}
        {keptWidth > 0 && <i className="kept" style={{ width: `${keptWidth}%` }} />}
      </div>
      <ul className="earn-person-lines">
        <li>
          <i className="team" aria-hidden="true" />
          {payText}
        </li>
        <li className={kept < 0 ? "loss" : "kept"}>
          <i className={kept < 0 ? "loss" : "kept"} aria-hidden="true" />
          {kept < 0 ? `${show(-kept)} more commission than the price` : `${show(kept)} for you`}
        </li>
      </ul>
      {lines.length > 0 && (
        <button type="button" className="earn-person-toggle" onClick={onToggle} aria-expanded={open}>
          {open ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
          {open ? "Hide videos" : `See ${plural(lines.length, "video")}`}
        </button>
      )}
      {open && (
        <div className="earn-person-videos">
          <table>
            <thead>
              <tr>
                <th>Date</th>
                <th>Video</th>
                <th className="num">Came in</th>
                <th className="num">To them</th>
                <th className="num">To you</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line) => (
                <tr key={line.task_id}>
                  <td className="nowrap">{formatDate(line.day)}</td>
                  <td>
                    <strong>{line.title}</strong>
                    <small>
                      {line.code} · {line.client_name}
                    </small>
                  </td>
                  <td className="num">{show(line.value)}</td>
                  <td className="num">{line.pay === null ? "—" : show(line.pay)}</td>
                  <td className="num kept">{show(line.profit)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}
