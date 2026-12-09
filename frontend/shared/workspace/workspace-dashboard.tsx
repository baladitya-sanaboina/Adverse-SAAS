"use client";

/*
 * Manager and Employee dashboards, money first (owner request 2026-12-05), in the style of the
 * Admin dashboard. Two parts:
 *   1. My money: tiles alongside a work streak summary, then for a manager the money due,
 *      the commission chart and top-ups by date; for an employee the salary of the last six months.
 *   2. My work: tiles, Today's focus, work by status, my performance against last month, work
 *      delivered and the latest approvals.
 * Amounts are always shown here (owner request 2026-11-28: no show/hide for managers or
 * employees), and the server only ever sends a person their own pay.
 */
import Link from "next/link";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  CalendarCheck,
  CheckCheck,
  ClipboardList,
  HandCoins,
  Hourglass,
  Landmark,
  TrendingDown,
  TrendingUp,
  TriangleAlert,
  Wallet,
} from "lucide-react";
import {
  DashHeader,
  DashLoading,
  MonthBars,
  Panel,
  PanelHead,
  StatusBars,
  Tile,
  lastMonths,
  monthKey,
  todayText,
} from "../dashboard/role-dashboard-ui";
import { STATUS_LABELS, api, errorText, formatDate, money as formatMoney } from "../production/client";
import { usePrivateMoney } from "../production/privacy";
import type { EmployeeSalary, ManagerEarnings, Paged, TaskStatus } from "../production/types";
import type { WorkerTask, WorkspaceDashboard } from "./types";
import { useLiveRefresh } from "../realtime/realtime";
import { WorkActivityCard } from "../dashboard/work-activity";
import { TodayFocus } from "./today-focus";
import { PaymentsByDatePanel, monthRange, type DatedPayment } from "../dashboard/payments-by-date";
import { EarningsPanel, isoDay, type EarningItem } from "../dashboard/earnings-panel";
import { methodLabel } from "../production/client";

type Role = "MANAGER" | "EMPLOYEE";
type Me = { user: { name: string }; company: { name: string } | null; access?: Record<string, string> };
type Numbers = {
  delivered: number;
  with_due: number;
  on_time: number;
  on_time_pct: number | null;
  revisions: number;
  avg_turnaround_days: number | null;
};
type Performance = { this_month: Numbers; last_month: Numbers };

const DONE: TaskStatus[] = ["APPROVED", "COMPLETED"];

function compactMoney(amount: number, currency: string): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(amount);
}

function SectionTitle({ number, children }: { number: number; children: ReactNode }) {
  return (
    <h2 className="production-dash-section-title">
      <b>{number}</b>
      {children}
    </h2>
  );
}

/** "Up 20% vs last month". */
function Change({ now, before }: { now: number; before: number }) {
  const pct = ((now - before) / before) * 100;
  const up = pct >= 0;
  return (
    <span className={`production-dash-delta ${up ? "up" : "down"}`}>
      {up ? <TrendingUp aria-hidden="true" /> : <TrendingDown aria-hidden="true" />}
      {up ? "Up" : "Down"} {Math.abs(pct).toFixed(0)}% vs last month
    </span>
  );
}

// Amounts are always shown (owner request 2026-11-28: no show/hide for managers or employees).
export function WorkspaceDashboardPage({ role }: { role: Role }) {
  return <WorkspaceDashboardContent role={role} />;
}

function WorkspaceDashboardContent({ role }: { role: Role }) {
  const money = usePrivateMoney(formatMoney);
  const chartMoney = usePrivateMoney(compactMoney);
  const [me, setMe] = useState<Me | null>(null);
  const [dash, setDash] = useState<WorkspaceDashboard | null>(null);
  const [tasks, setTasks] = useState<WorkerTask[]>([]);
  const [earnings, setEarnings] = useState<ManagerEarnings | null>(null);
  const [salary, setSalary] = useState<EmployeeSalary | null>(null);
  const [performance, setPerformance] = useState<Performance | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const [profile, dashboard, list, pay, numbers] = await Promise.all([
        api<Me>("/api/auth/me").catch(() => null),
        api<WorkspaceDashboard>("/api/workspace/dashboard"),
        api<Paged<WorkerTask>>("/api/workspace/tasks?page_size=500"),
        role === "MANAGER"
          ? api<ManagerEarnings>("/api/workspace/earnings/commission").catch(() => null)
          : api<EmployeeSalary>("/api/workspace/earnings/salary").catch(() => null),
        api<Performance>("/api/workspace/performance").catch(() => null),
      ]);
      setMe(profile);
      setDash(dashboard);
      setTasks(list.items);
      if (role === "MANAGER") setEarnings(pay as ManagerEarnings | null);
      else setSalary(pay as EmployeeSalary | null);
      if (numbers) setPerformance(numbers);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load your dashboard."));
    }
  }, [role]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  useLiveRefresh(["task.", "payout.", "salary."], () => void load());

  const months = useMemo(() => lastMonths(6), []);
  const thisMonth = months[months.length - 1];
  const lastMonth = months[months.length - 2];
  const thisYear = thisMonth.slice(0, 4);
  const delivered = useMemo(
    () =>
      tasks
        .filter((task) => task.my_role === "ASSIGNEE" && DONE.includes(task.status) && task.approved_at)
        .sort((a, b) => (b.approved_at ?? "").localeCompare(a.approved_at ?? "")),
    [tasks],
  );

  const commissionWhere = (match: (key: string) => boolean) =>
    (earnings?.tasks ?? [])
      .filter((line) => DONE.includes(line.status) && match(monthKey(line.approved_at) ?? ""))
      .reduce((sum, line) => sum + Number(line.commission), 0);
  const commissionThisMonth = commissionWhere((key) => key === thisMonth);
  const commissionLastMonth = commissionWhere((key) => key === lastMonth);
  const salaryPaidFor = (key: string) =>
    (salary?.payments ?? [])
      .filter((payment) => payment.period_month.slice(0, 7) === key)
      .reduce((sum, payment) => sum + Number(payment.amount), 0);
  const topupsThisMonth = (earnings?.payouts ?? [])
    .filter((payout) => payout.paid_on.slice(0, 7) === thisMonth)
    .reduce((sum, payout) => sum + Number(payout.amount), 0);
  const yearTotal =
    role === "MANAGER"
      ? commissionWhere((key) => key.startsWith(thisYear))
      : (salary?.payments ?? [])
          .filter((payment) => payment.paid_on.slice(0, 4) === thisYear)
          .reduce((sum, payment) => sum + Number(payment.amount), 0);

  const subtitle = `${todayText()}${me?.company ? ` · ${me.company.name}` : ""}`;
  const earningsHref = role === "MANAGER" ? "/earnings" : "/salary";
  const canViewWorkActivity = me && !["OFF", "NONE"].includes(me.access?.["feature.tasks"] ?? "");

  return (
    <div className="dash-content production-dashboard">
      <DashHeader
        name={me?.user.name ?? ""}
        subtitle={subtitle}
        actions={
          <>
            <Link href={earningsHref} className="management-secondary-action">
              <Wallet /> {role === "MANAGER" ? "My earnings" : "My salary"}
            </Link>
            <Link href="/tasks" className="management-primary-action">
              <ClipboardList /> My tasks
            </Link>
          </>
        }
      />

      {error ? (
        <div className="organization-state">
          <h3>{error}</h3>
          <button type="button" onClick={() => void load()}>
            Retry
          </button>
        </div>
      ) : !dash ? (
        <DashLoading />
      ) : (
        <div className="production-dash-body">
          <SectionTitle number={1}>My money</SectionTitle>

          <section
            className={`company-dashboard-kpis${canViewWorkActivity ? " work-activity-kpis" : ""}`}
            aria-label="Dashboard summary"
          >
            {canViewWorkActivity && <WorkActivityCard endpoint="/api/workspace/tasks/work-activity" />}
            <Tile
              title={role === "MANAGER" ? "Commission this month" : "Salary this month"}
              value={money(dash.current_month_earnings, dash.currency)}
              icon={<HandCoins />}
            >
              {role === "MANAGER" && commissionLastMonth > 0 && (
                <>
                  <Change now={commissionThisMonth} before={commissionLastMonth} />
                  {" · "}
                </>
              )}
              {Number(dash.pending_payment) > 0
                ? `${money(dash.pending_payment, dash.currency)} not paid yet`
                : "Everything paid"}
            </Tile>
            {role === "MANAGER" ? (
              <Tile
                title={Number(earnings?.wallet?.balance ?? 0) < 0 ? "Due to you" : "Advance left"}
                value={money(Math.abs(Number(earnings?.wallet?.balance ?? 0)), dash.currency)}
                icon={<Wallet />}
                tone={Number(earnings?.wallet?.balance ?? 0) < 0 ? "negative" : undefined}
              >
                {earnings?.wallet ? `Topped up ${money(earnings.wallet.topped_up, dash.currency)}` : "No top-ups yet"}
              </Tile>
            ) : (
              <Tile
                title="Not paid yet"
                value={money(salary?.pending ?? dash.pending_payment, salary?.currency ?? dash.currency)}
                icon={<Wallet />}
                tone={Number(salary?.pending ?? dash.pending_payment) > 0 ? "negative" : undefined}
              >
                {salary?.current_monthly_salary
                  ? `Monthly salary ${money(salary.current_monthly_salary, salary.currency)}`
                  : "No monthly salary set yet"}
              </Tile>
            )}
            {role === "MANAGER" ? (
              <Tile title="Top-ups this month" value={money(topupsThisMonth, dash.currency)} icon={<Landmark />}>
                Paid {money(earnings?.paid ?? 0, dash.currency)} in all
              </Tile>
            ) : (
              <Tile
                title="Paid for last month"
                value={money(salaryPaidFor(lastMonth), dash.currency)}
                icon={<Landmark />}
              >
                Salary for{" "}
                {new Intl.DateTimeFormat("en-IN", { month: "long" }).format(new Date(`${lastMonth}-01T00:00:00`))}
              </Tile>
            )}
            <Tile
              title={role === "MANAGER" ? "Commission this year" : "Paid this year"}
              value={money(yearTotal, dash.currency)}
              icon={<CalendarCheck />}
            >
              Since 1 January {thisYear}
            </Tile>
          </section>

          {role === "MANAGER" && earnings && <ManagerDuePanel earnings={earnings} money={money} />}

          {role === "MANAGER" && earnings && <ManagerEarningsPanel earnings={earnings} money={money} />}

          {role === "MANAGER" && earnings && <ManagerPaymentsPanel earnings={earnings} money={money} />}

          {role === "EMPLOYEE" && (
            <Panel>
              <PanelHead
                eyebrow="SALARY"
                title="Paid for each of the last 6 months"
                aside={
                  <Link href="/salary" className="production-dash-link">
                    Payslips
                  </Link>
                }
              />
              <div className="production-dash-panel-body">
                <MonthBars
                  label="Salary paid for each month"
                  points={months.map((key) => {
                    const value = salaryPaidFor(key);
                    return { key, value, display: chartMoney(value, salary?.currency ?? dash.currency) };
                  })}
                />
                {salary && Number(salary.pending) > 0 && (
                  <p className="production-dash-footnote">
                    {money(salary.pending, salary.currency)} of your salary is not paid yet.
                  </p>
                )}
              </div>
            </Panel>
          )}

          <SectionTitle number={2}>My work</SectionTitle>

          <section className="company-dashboard-kpis" aria-label="Your work">
            <Tile
              title="Open tasks"
              value={String(dash.counts.assigned + dash.counts.in_progress)}
              icon={<ClipboardList />}
            >
              {dash.counts.overdue > 0 ? `${dash.counts.overdue} overdue` : "Nothing overdue"}
            </Tile>
            <Tile
              title="Waiting for review"
              value={String(dash.counts.submitted + dash.counts.in_review)}
              icon={<Hourglass />}
            >
              The Admin approves these
            </Tile>
            <Tile
              title="Delivered this month"
              value={String(
                performance?.this_month.delivered ??
                  delivered.filter((task) => monthKey(task.approved_at) === thisMonth).length,
              )}
              icon={<CheckCheck />}
            >
              {performance && performance.last_month.delivered > 0 ? (
                <Change now={performance.this_month.delivered} before={performance.last_month.delivered} />
              ) : (
                "Approved by the Admin"
              )}
            </Tile>
            <Tile
              title="On time"
              value={
                performance?.this_month.on_time_pct != null ? `${Math.round(performance.this_month.on_time_pct)}%` : "–"
              }
              icon={<CalendarCheck />}
            >
              {performance?.this_month.with_due
                ? `${performance.this_month.on_time} of ${performance.this_month.with_due} handed in by the due date`
                : "Tasks with a due date, this month"}
            </Tile>
          </section>

          <section className="company-dashboard-grid production-dash-grid">
            <TodayFocus endpoint="/api/workspace/tasks/focus" scope="WORKER" />
          </section>

          <section className="production-dash-grid2">
            <Panel>
              <PanelHead
                eyebrow="WORK"
                title={`${dash.counts.assigned + dash.counts.in_progress + dash.counts.submitted + dash.counts.in_review} in progress`}
              />
              <div className="production-dash-panel-body">
                <StatusBars
                  href={(status) => `/tasks?status=${status}`}
                  rows={[
                    { key: "ASSIGNED", label: STATUS_LABELS.ASSIGNED, count: dash.counts.assigned },
                    { key: "IN_PROGRESS", label: STATUS_LABELS.IN_PROGRESS, count: dash.counts.in_progress },
                    { key: "SUBMITTED", label: STATUS_LABELS.SUBMITTED, count: dash.counts.submitted },
                    { key: "REVIEW", label: STATUS_LABELS.REVIEW, count: dash.counts.in_review },
                    { key: "APPROVED", label: STATUS_LABELS.APPROVED, count: dash.counts.approved },
                    { key: "COMPLETED", label: STATUS_LABELS.COMPLETED, count: dash.counts.completed },
                  ]}
                />
                <p className="production-dash-footnote">
                  {dash.counts.overdue > 0 ? `${dash.counts.overdue} overdue · ` : ""}
                  {role === "MANAGER" ? `${dash.counts.monitoring} monitoring` : "Only your own tasks"}
                </p>
              </div>
            </Panel>
            <PerformancePanel performance={performance} />
          </section>

          <section className="production-dash-grid2">
            <Panel>
              <PanelHead eyebrow="DELIVERIES" title="Work delivered, last 6 months" />
              <div className="production-dash-panel-body">
                <MonthBars
                  label="Tasks approved per month"
                  points={months.map((key) => {
                    const value = delivered.filter((task) => monthKey(task.approved_at) === key).length;
                    return { key, value, display: String(value) };
                  })}
                />
              </div>
            </Panel>
            <Panel>
              <PanelHead
                eyebrow="DELIVERED"
                title="Recently approved"
                aside={
                  <Link href="/tasks" className="production-dash-link">
                    All tasks
                  </Link>
                }
              />
              <div className="production-dash-panel-body">
                {delivered.length === 0 ? (
                  <p className="production-dash-empty">
                    <CheckCheck aria-hidden="true" />
                    Approved work shows up here.
                  </p>
                ) : (
                  <ul className="production-dash-rows">
                    {delivered.slice(0, 5).map((task) => (
                      <li key={task.id}>
                        <Link href={`/tasks?task=${task.id}`}>
                          <span>
                            <small>
                              {task.code} · {task.service_name}
                            </small>
                            <strong>{task.title}</strong>
                          </span>
                          <span className="meta">
                            <em>{task.my_commission ? money(task.my_commission, task.currency) : "Approved"}</em>
                            <small>{formatDate(task.approved_at)}</small>
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </Panel>
          </section>
        </div>
      )}
    </div>
  );
}

/** My own numbers this month against last month (owner request 2026-12-05). No money. */
function PerformancePanel({ performance }: { performance: Performance | null }) {
  const pct = (value: number | null) => (value === null ? "–" : `${Math.round(value)}%`);
  const dayCount = (value: number | null) => (value === null ? "–" : value.toFixed(1));
  const rows = performance
    ? [
        {
          label: "Delivered",
          now: String(performance.this_month.delivered),
          before: String(performance.last_month.delivered),
        },
        {
          label: "On time",
          now: pct(performance.this_month.on_time_pct),
          before: pct(performance.last_month.on_time_pct),
        },
        {
          label: "Sent back for changes",
          now: String(performance.this_month.revisions),
          before: String(performance.last_month.revisions),
        },
        {
          label: "Days per task",
          now: dayCount(performance.this_month.avg_turnaround_days),
          before: dayCount(performance.last_month.avg_turnaround_days),
        },
      ]
    : [];
  return (
    <Panel>
      <PanelHead eyebrow="MY PERFORMANCE" title="This month vs last month" />
      <div className="production-dash-panel-body">
        {!performance ? (
          <p className="production-dash-empty">Loading…</p>
        ) : (
          <table className="production-dash-table">
            <thead>
              <tr>
                <th scope="col">Measure</th>
                <th scope="col">This month</th>
                <th scope="col">Last month</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  <td>{row.now}</td>
                  <td>{row.before}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="production-dash-footnote">
          On time = handed in on or before the due date. Days per task = from assignment to approval.
        </p>
      </div>
    </Panel>
  );
}

type Money = (amount: string | number, currency: string) => string;

function dayText(value: string): string {
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(
    new Date(`${value.slice(0, 10)}T00:00:00`),
  );
}

/** Money the Admin owes the manager (owner request 2026-11-28): shown only when something is due.
 * Overdue once the advance has been used up for a day or more. */
function ManagerDuePanel({ earnings, money }: { earnings: ManagerEarnings; money: Money }) {
  const [now] = useState(() => Date.now());
  const wallet = earnings.wallet;
  const owed = wallet ? Math.max(0, -Number(wallet.balance)) : Number(earnings.pending);
  if (!(owed > 0)) return null;
  const current = wallet?.periods[wallet.periods.length - 1];
  const since = current?.ran_out_on ?? null;
  const days = since ? Math.max(0, Math.floor((now - new Date(`${since}T00:00:00`).getTime()) / 86_400_000)) : 0;
  const waiting = earnings.tasks
    .filter((task) => task.approved_at && (!since || task.approved_at.slice(0, 10) >= since))
    .sort((a, b) => (b.approved_at ?? "").localeCompare(a.approved_at ?? ""));
  return (
    <Panel>
      <PanelHead
        eyebrow={days > 0 ? "OVERDUE PAYMENTS" : "PENDING PAYMENTS"}
        title={`${money(owed, earnings.currency)} due to you`}
        aside={
          days > 0 ? (
            <span className="production-dash-due-badge">
              <TriangleAlert aria-hidden="true" />
              {days} {days === 1 ? "day" : "days"} overdue
            </span>
          ) : undefined
        }
      />
      <div className="production-dash-panel-body">
        <p className="production-dash-footnote">
          {since
            ? `Your advance ran out on ${dayText(since)}. The work approved since then is waiting for a top-up from the Admin.`
            : "Commission earned and not paid yet."}
        </p>
        {waiting.length > 0 && (
          <ul className="production-dash-rows">
            {waiting.slice(0, 6).map((task) => (
              <li key={task.task_id}>
                <Link href={`/tasks?task=${task.task_id}`}>
                  <span>
                    <small>
                      {task.code} · {task.service_name}
                    </small>
                    <strong>{task.title}</strong>
                  </span>
                  <span className="meta">
                    <em className={days > 0 ? "overdue" : undefined}>{money(task.commission, earnings.currency)}</em>
                    <small>Approved {dayText(task.approved_at ?? "")}</small>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Panel>
  );
}

/** The manager's commission by date, week, month and year (owner request 2026-11-28). */
function ManagerEarningsPanel({ earnings, money }: { earnings: ManagerEarnings; money: Money }) {
  const items = useMemo<EarningItem[]>(
    () =>
      earnings.tasks
        .filter((task) => task.approved_at && DONE.includes(task.status))
        .map((task) => {
          const stamp = task.approved_at ?? "";
          const at = new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(stamp) ? stamp : `${stamp}Z`);
          return {
            key: task.task_id,
            day: isoDay(at),
            title: task.title,
            detail: `${task.code} · ${task.service_name}`,
            amount: Number(task.commission),
          };
        }),
    [earnings.tasks],
  );
  return (
    <EarningsPanel
      items={items}
      money={(amount) => money(amount, earnings.currency)}
      eyebrow="MY EARNINGS"
      amountLabel="Commission earned"
      countLabel="Tasks approved"
    />
  );
}

/** Top-ups the manager received, by month and date (owner request 2026-11-28). */
function ManagerPaymentsPanel({ earnings, money }: { earnings: ManagerEarnings; money: Money }) {
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  });
  const rows = useMemo<DatedPayment[]>(() => {
    const range = monthRange(month);
    return earnings.payouts
      .filter((payout) => payout.paid_on.slice(0, 10) >= range.start && payout.paid_on.slice(0, 10) <= range.end)
      .map((payout) => ({
        id: payout.id,
        day: payout.paid_on.slice(0, 10),
        title: "Top-up from the Admin",
        detail: `${methodLabel(payout.method)}${payout.reference ? ` · ${payout.reference}` : ""}`,
        amount: Number(payout.amount),
        direction: "IN" as const,
      }));
  }, [earnings.payouts, month]);
  return (
    <PaymentsByDatePanel
      rows={rows}
      month={month}
      onMonth={setMonth}
      money={(amount) => money(amount, earnings.currency)}
      eyebrow="MY PAYMENTS"
      inLabel="Received"
      empty="No top-ups received in this month."
    />
  );
}
