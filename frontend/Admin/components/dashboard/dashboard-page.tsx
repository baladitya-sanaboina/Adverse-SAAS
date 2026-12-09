"use client";

/*
 * Admin dashboard, money first (owner request 2026-12-05). Two parts:
 *   1. Money: five tiles, one money chart (received / delivered / team cost / margin) with the
 *      monthly target, pipeline and top-client share beside it, money to collect by age, profit
 *      per client and per service, one Clients table (budget, billing and payments together),
 *      manager sheets that need a top-up and every payment by date.
 *   2. Work and team: Today's focus, work by status with the stage where work waits longest,
 *      and each person's performance.
 * Amounts stay behind the "Show amounts" password, and the server only serves them to the Admin.
 * Everything follows live changes to work and money.
 */
import Link from "next/link";
import { WorkActivityPanel } from "@loopless-shared/dashboard/work-activity";
import { TodayFocus } from "@loopless-shared/workspace/today-focus";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  CircleDollarSign,
  HandCoins,
  Landmark,
  PiggyBank,
  Plus,
  TrendingDown,
  TrendingUp,
  UsersRound,
  Wallet,
} from "lucide-react";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { loadCompanyDashboard } from "@/lib/company-dashboard/client";
import type { CompanyDashboard } from "@/lib/company-dashboard/types";
import { MoneyPrivacy, PrivacyToggle, useMoneyPrivacy, usePrivateMoney } from "@loopless-shared/production/privacy";
import {
  STATUS_LABELS,
  api,
  errorText,
  formatDate,
  methodLabel,
  money as formatMoney,
  query,
} from "@/lib/production/client";
import type {
  ClientPayment,
  ManagerPayout,
  PaymentList,
  ReportPeriod,
  SalaryPayment,
  TaskStatus,
} from "@/lib/production/types";
import { PaymentsByDatePanel, monthRange, type DatedPayment } from "@loopless-shared/dashboard/payments-by-date";
import { EarningsPanel, type EarningItem, type EarningSeries } from "@loopless-shared/dashboard/earnings-panel";
import { STATUS_TEXT, ownerLine, type SheetsOverview } from "@/components/sheets/sheet-types";
import { useLiveRefresh } from "@loopless-shared/realtime/realtime";
import { PersonPhoto } from "@loopless-shared/people/person-photo";
import "@/styles/production.css";

// Password asked before the Admin dashboard shows money (owner request 2026-11-14; 3422 since
// 2026-11-28). Screen privacy only: the server already limits money to the Admin.
// Checked by the server since 2026-12-02; the Admin changes it in Company settings.
const checkMoneyPassword = async (password: string) =>
  (await api<{ ok: boolean }>("/api/company/money-password/check", { method: "POST", json: { password } })).ok;

type AdminDashboard = {
  period: { period: ReportPeriod; start: string | null; end: string | null };
  currency: string;
  money: {
    revenue: string;
    revenue_change_pct: number | null;
    team_cost: string;
    gross_margin: string;
    margin_pct: number | null;
    pending_client_payments: string;
    pending_team_payments: string;
    /** Since 2026-11-28 revenue = money received, team cost = salaries + top-ups paid. */
    received_count?: number;
    salaries_paid?: string;
    topups_paid?: string;
    work_delivered?: string;
  };
  status_counts: Partial<Record<TaskStatus, number>>;
  open_tasks: number;
  overdue_tasks: number;
  team: {
    person: { id: string; name: string; role: "MANAGER" | "EMPLOYEE"; image_url?: string | null };
    open_tasks: number;
    completed_tasks: number;
    pending: string;
  }[];
};

type Ref = { id: string; name: string; code?: string };
type Insights = {
  currency: string;
  money: {
    team_cost_change_pct: number | null;
    margin_change_pct: number | null;
    balance_all_time: string;
    pipeline: string;
    pipeline_items: number;
    monthly_target: string | null;
    target_progress: string;
  };
  top_client: { client: Ref; received: string; share_pct: number } | null;
  aging: { days_0_30: string; days_31_60: string; days_60_plus: string };
  clients: {
    client: Ref;
    billed: string;
    received: string;
    due: string;
    budget_percent_used: number | null;
    last_payment_on: string | null;
    unpaid_invoices: number;
    overdue_invoices: number;
    oldest_due_days: number | null;
    delivered: string;
    commission: string;
    profit: string;
  }[];
  services: {
    service: Ref;
    items: number;
    delivered: string;
    commission: string;
    margin: string;
    margin_pct: number | null;
  }[];
  people: {
    person: { id: string; name: string; role: "MANAGER" | "EMPLOYEE"; image_url?: string | null };
    open_tasks: number;
    delivered: number;
    with_due: number;
    on_time: number;
    on_time_pct: number | null;
    revisions: number;
    avg_turnaround_days: number | null;
  }[];
  stages: { status: TaskStatus; avg_hours: number | null; moves: number; waiting_now: number }[];
  bottleneck: TaskStatus | null;
  avg_turnaround_days: number | null;
};
type SeriesDay = { day: string; received: string; delivered: string; salaries: string; topups: string };

const PERIODS: { value: ReportPeriod; label: string }[] = [
  { value: "this_month", label: "This month" },
  { value: "previous_month", label: "Previous month" },
  { value: "last_30_days", label: "Last 30 days" },
  { value: "this_week", label: "This week" },
  { value: "today", label: "Today" },
  { value: "all", label: "All time" },
];
const WORKFLOW: TaskStatus[] = ["PENDING", "ASSIGNED", "IN_PROGRESS", "SUBMITTED", "REVIEW", "APPROVED", "COMPLETED"];

function greeting(): string {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

function duration(hours: number | null): string {
  if (hours === null) return "–";
  if (hours < 1) return "< 1 h";
  if (hours < 48) return `${Math.round(hours)} h`;
  return `${(hours / 24).toFixed(1)} d`;
}

function days(value: number | null): string {
  return value === null ? "–" : `${value.toFixed(1)} ${value >= 0.95 && value < 1.05 ? "day" : "days"}`;
}

/* ------------------------------------------------------------------ building blocks */

function Tile({
  title,
  value,
  icon,
  children,
  tone,
  spark,
}: {
  title: string;
  value: string;
  icon: ReactNode;
  children: ReactNode;
  tone?: "negative";
  spark?: number[];
}) {
  return (
    <article className="company-dashboard-kpi production-dash-tile">
      <div>
        <span>{title}</span>
        <i aria-hidden="true">{icon}</i>
      </div>
      <strong className={tone === "negative" ? "negative" : undefined}>{value}</strong>
      {spark && <Spark values={spark} />}
      <small>{children}</small>
    </article>
  );
}

/** A small line of the last six months. Hidden with the amounts. */
function Spark({ values }: { values: number[] }) {
  const { hidden } = useMoneyPrivacy();
  if (hidden || values.length < 2 || values.every((value) => value === 0)) return null;
  const low = Math.min(...values);
  const high = Math.max(...values);
  const span = high - low || 1;
  const points = values
    .map((value, index) => `${(index / (values.length - 1)) * 100},${26 - ((value - low) / span) * 22}`)
    .join(" ");
  return (
    <svg className="production-dash-spark" viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={points} />
    </svg>
  );
}

/** "Up 12% vs previous period". For a cost, going up is shown as bad. */
function Delta({ pct, cost }: { pct: number | null | undefined; cost?: boolean }) {
  const { hidden } = useMoneyPrivacy();
  if (pct === null || pct === undefined) return null;
  const up = pct >= 0;
  const good = cost ? !up : up;
  return (
    <span className={`production-dash-delta ${good ? "up" : "down"}`}>
      {up ? <TrendingUp aria-hidden="true" /> : <TrendingDown aria-hidden="true" />}
      {up ? "Up" : "Down"} {hidden ? "••" : Math.abs(pct).toFixed(0)}% vs previous period
    </span>
  );
}

function PanelHead({ eyebrow, title, aside }: { eyebrow: string; title: string; aside?: ReactNode }) {
  return (
    <header>
      <div>
        <span>{eyebrow}</span>
        <h2>{title}</h2>
      </div>
      {aside}
    </header>
  );
}

function SectionTitle({ number, children }: { number: number; children: ReactNode }) {
  return (
    <h2 className="production-dash-section-title">
      <b>{number}</b>
      {children}
    </h2>
  );
}

/* ------------------------------------------------------------------ page */

export function DashboardPage() {
  const [company, setCompany] = useState<CompanyDashboard | null>(null);
  const [data, setData] = useState<AdminDashboard | null>(null);
  const [insights, setInsights] = useState<Insights | null>(null);
  const [insightsError, setInsightsError] = useState("");
  const [period, setPeriod] = useState<ReportPeriod>("this_month");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [dashboard, more, overview] = await Promise.all([
        api<AdminDashboard>(`/api/company/finance/dashboard${query({ period })}`),
        api<Insights>(`/api/company/finance/insights${query({ period })}`).catch((requestError: unknown) => {
          setInsightsError(errorText(requestError, "Unable to load these numbers."));
          return null;
        }),
        loadCompanyDashboard().catch(() => null),
      ]);
      setData(dashboard);
      if (more) {
        setInsights(more);
        setInsightsError("");
      }
      if (overview) setCompany(overview);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load the dashboard."));
    } finally {
      setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // Revenue and costs follow every change to work and money live (owner report 2026-11-28),
  // and again when the Admin comes back to this tab.
  useLiveRefresh(["task.", "payment.", "payout.", "salary.", "invoice.", "budget."], () => void load());
  useEffect(() => {
    const again = () => document.visibilityState === "visible" && void load();
    document.addEventListener("visibilitychange", again);
    return () => document.removeEventListener("visibilitychange", again);
  }, [load]);

  const firstName = company?.current_user.name.split(/\s+/)[0] ?? "";
  const todayText = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "numeric", month: "long" }).format(
    new Date(),
  );

  return (
    <MoneyPrivacy password={checkMoneyPassword}>
      <div className="dash-content production-dashboard">
        <header className="production-dash-header">
          <div>
            <h1>
              {greeting()}
              {firstName ? `, ${firstName}` : ""}
            </h1>
            <p>
              {todayText}
              {company ? ` · ${company.company.name}` : ""}
            </p>
          </div>
          <div className="production-dash-actions">
            <PrivacyToggle />
            <LooplessSelect
              value={period}
              onValueChange={(value) => setPeriod(value as ReportPeriod)}
              ariaLabel="Dashboard period"
              options={PERIODS}
            />
            <Link href="/payments" className="management-secondary-action">
              <Wallet /> Record payment
            </Link>
            <Link href="/tasks?mode=create" className="management-primary-action">
              <Plus /> Create task
            </Link>
          </div>
        </header>

        {error ? (
          <div className="organization-state">
            <h3>{error}</h3>
            <button type="button" onClick={() => void load()}>
              Retry
            </button>
          </div>
        ) : !data ? (
          <div className="company-dashboard-loading" aria-busy="true" aria-label="Loading dashboard">
            <div className="company-dashboard-loading__cards">
              {[1, 2, 3, 4].map((item) => (
                <i key={item} />
              ))}
            </div>
            <div className="company-dashboard-loading__panels">
              <i />
              <i />
            </div>
          </div>
        ) : (
          <DashboardBody
            data={data}
            insights={insights}
            insightsError={insightsError}
            refreshing={loading}
            onTargetSaved={() => void load()}
          />
        )}
      </div>
    </MoneyPrivacy>
  );
}

function DashboardBody({
  data,
  insights,
  insightsError,
  refreshing,
  onTargetSaved,
}: {
  data: AdminDashboard;
  insights: Insights | null;
  insightsError: string;
  refreshing: boolean;
  onTargetSaved: () => void;
}) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const { currency, money: m } = data;
  const series = useMoneySeries();
  const [sheets, setSheets] = useState<SheetsOverview | null>(null);

  const loadSheets = useCallback(async () => {
    try {
      setSheets(await api<SheetsOverview>("/api/company/finance/sheets"));
    } catch {
      setSheets(null);
    }
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => void loadSheets(), 0);
    return () => window.clearTimeout(timer);
  }, [loadSheets]);
  useLiveRefresh(["task.", "payment.", "payout.", "budget."], () => void loadSheets());

  // Six months of each money line for the small graphs on the tiles.
  const sparks = useMemo(() => {
    const now = new Date();
    const keys = Array.from({ length: 6 }, (_, index) => {
      const date = new Date(now.getFullYear(), now.getMonth() - 5 + index, 1);
      return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
    });
    const all = series.days ?? [];
    const sum = (pick: (day: SeriesDay) => number) =>
      keys.map((key) => all.filter((day) => day.day.startsWith(key)).reduce((total, day) => total + pick(day), 0));
    const received = sum((day) => Number(day.received));
    const cost = sum((day) => Number(day.salaries) + Number(day.topups));
    const net = received.map((value, index) => value - cost[index]);
    const before = all
      .filter((day) => day.day < `${keys[0]}-01`)
      .reduce((total, day) => total + Number(day.received) - Number(day.salaries) - Number(day.topups), 0);
    const balance = net.map((_, index) => before + net.slice(0, index + 1).reduce((total, value) => total + value, 0));
    return { received, cost, net, balance };
  }, [series.days]);

  const marginNegative = Number(m.gross_margin) < 0;
  const balance = insights ? Number(insights.money.balance_all_time) : null;
  const overdueInvoices = insights?.clients.reduce((sum, row) => sum + row.overdue_invoices, 0) ?? 0;

  return (
    <div className={`production-dash-body${refreshing ? " refreshing" : ""}`}>
      <SectionTitle number={1}>Money</SectionTitle>

      <section className="company-dashboard-kpis production-dash-kpis-5" aria-label="Money summary">
        {/* Revenue = money received from clients; team cost = salaries and top-ups paid
            (owner decision 2026-11-28). The work side is the small print. */}
        <Tile title="Received" value={money(m.revenue, currency)} icon={<CircleDollarSign />} spark={sparks.received}>
          {m.revenue_change_pct === null ? (
            `${m.received_count ?? 0} client ${m.received_count === 1 ? "payment" : "payments"}`
          ) : (
            <Delta pct={m.revenue_change_pct} />
          )}
          {` · work delivered ${money(m.work_delivered ?? 0, currency)}`}
        </Tile>
        <Tile title="Team cost" value={money(m.team_cost, currency)} icon={<HandCoins />} spark={sparks.cost}>
          {insights?.money.team_cost_change_pct != null && (
            <>
              <Delta pct={insights.money.team_cost_change_pct} cost />
              {" · "}
            </>
          )}
          Top-ups {money(m.topups_paid ?? 0, currency)} · salaries {money(m.salaries_paid ?? 0, currency)}
        </Tile>
        <Tile
          title="Margin"
          value={money(m.gross_margin, currency)}
          icon={<TrendingUp />}
          tone={marginNegative ? "negative" : undefined}
          spark={sparks.net}
        >
          {insights?.money.margin_change_pct != null && (
            <>
              <Delta pct={insights.money.margin_change_pct} />
              {" · "}
            </>
          )}
          {m.margin_pct === null
            ? "No money in this period"
            : `${hidden ? "••" : m.margin_pct.toFixed(0)}% of received`}
        </Tile>
        <Tile
          title="Cash in hand"
          value={balance === null ? "–" : money(balance, currency)}
          icon={<Landmark />}
          tone={balance !== null && balance < 0 ? "negative" : undefined}
          spark={sparks.balance}
        >
          All time: received minus paid to the team
        </Tile>
        <Tile title="To collect" value={money(m.pending_client_payments, currency)} icon={<Wallet />}>
          {overdueInvoices > 0 ? `${overdueInvoices} ${overdueInvoices === 1 ? "invoice" : "invoices"} overdue · ` : ""}
          To your team: {money(m.pending_team_payments, currency)}
        </Tile>
      </section>

      <section className="company-dashboard-grid production-dash-grid">
        <MoneyChartPanel currency={currency} series={series} />
        <div className="production-dash-stack">
          <TargetPanel insights={insights} currency={currency} onSaved={onTargetSaved} />
          <article className="company-dashboard-panel production-dash-panel">
            <PanelHead
              eyebrow="PIPELINE"
              title={insights ? money(insights.money.pipeline, currency) : "–"}
              aside={
                <Link href="/tasks" className="production-dash-link">
                  Tasks
                </Link>
              }
            />
            <div className="production-dash-panel-body">
              <p className="production-dash-footnote">
                {insights
                  ? `Client price of ${insights.money.pipeline_items} ${
                      insights.money.pipeline_items === 1 ? "task" : "tasks"
                    } not delivered yet: money on its way.`
                  : insightsError || "Loading…"}
              </p>
            </div>
          </article>
          <TopClientPanel insights={insights} currency={currency} />
        </div>
      </section>

      {insightsError && !insights ? (
        <p className="production-dash-empty">{insightsError}</p>
      ) : insights ? (
        <>
          <section className="production-dash-grid3">
            <AgingPanel insights={insights} />
            <ClientProfitPanel insights={insights} />
            <ServiceMarginPanel insights={insights} />
          </section>
          <ClientsPanel insights={insights} sheets={sheets} />
        </>
      ) : null}

      <section className="production-dash-grid2">
        <ManagerSheetsPanel sheets={sheets} currency={currency} />
        <AdminPaymentsPanel currency={currency} />
      </section>

      <SectionTitle number={2}>Work and team</SectionTitle>

      <WorkActivityPanel endpoint="/api/company/tasks/work-activity" />

      <section className="company-dashboard-grid production-dash-grid">
        <TodayFocus endpoint="/api/company/tasks/focus" scope="ADMIN" />
      </section>

      <section className="production-dash-grid2">
        <StatusPanel data={data} insights={insights} />
        <TeamPanel data={data} insights={insights} />
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------ money chart */

type MoneySeriesState = { days: SeriesDay[] | null; error: string };

function useMoneySeries(): MoneySeriesState {
  const [state, setState] = useState<MoneySeriesState>({ days: null, error: "" });
  const load = useCallback(async () => {
    try {
      const result = await api<{ days: SeriesDay[] }>("/api/company/finance/money-series");
      setState({ days: result.days, error: "" });
    } catch (requestError) {
      setState((old) => ({ days: old.days, error: errorText(requestError, "Unable to load the money chart.") }));
    }
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);
  useLiveRefresh(["task.", "payment.", "payout.", "salary."], () => void load());
  return state;
}

type EarningsData = {
  currency: string;
  lines: {
    key: string;
    day: string;
    title: string;
    client_name: string;
    service_name: string;
    amount: string;
    commission: string;
  }[];
};

/** One chart for the money (owner request 2026-12-05): money received, work delivered (client
 * prices with the managers' commission, as the old Earnings section), team cost and margin, by
 * date, week, month or year. Replaces "Revenue vs team cost" and "Earnings". */
function MoneyChartPanel({ currency, series }: { currency: string; series: MoneySeriesState }) {
  const money = usePrivateMoney(formatMoney);
  const [earnings, setEarnings] = useState<EarningsData | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setEarnings(await api<EarningsData>("/api/company/finance/earnings"));
      setError("");
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load earnings."));
    }
  }, []);
  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);
  useLiveRefresh(["task."], () => void load());

  const lines = useMemo<EarningSeries[]>(() => {
    const all = series.days ?? [];
    const dayText = (day: string) =>
      new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(new Date(`${day}T00:00:00`));
    const received: EarningItem[] = all
      .filter((day) => Number(day.received) !== 0)
      .map((day) => ({
        key: `in-${day.day}`,
        day: day.day,
        title: "Received from clients",
        detail: `Client payments · ${dayText(day.day)}`,
        amount: Number(day.received),
      }));
    const cost: EarningItem[] = all.flatMap((day) => {
      const out: EarningItem[] = [];
      if (Number(day.salaries) !== 0)
        out.push({
          key: `sal-${day.day}`,
          day: day.day,
          title: "Salaries paid",
          detail: `Employees · ${dayText(day.day)}`,
          amount: Number(day.salaries),
        });
      if (Number(day.topups) !== 0)
        out.push({
          key: `top-${day.day}`,
          day: day.day,
          title: "Manager top-ups",
          detail: `Managers · ${dayText(day.day)}`,
          amount: Number(day.topups),
        });
      return out;
    });
    const margin: EarningItem[] = all
      .map((day) => ({ day, net: Number(day.received) - Number(day.salaries) - Number(day.topups) }))
      .filter(({ net }) => net !== 0)
      .map(({ day, net }) => ({
        key: `net-${day.day}`,
        day: day.day,
        title: net >= 0 ? "More in than out" : "More out than in",
        detail: `Received minus paid to the team · ${dayText(day.day)}`,
        amount: net,
      }));
    const delivered: EarningItem[] = (earnings?.lines ?? []).map((line) => ({
      key: line.key,
      day: line.day,
      title: line.title,
      detail: `${line.client_name} · ${line.service_name}`,
      amount: Number(line.amount),
      commission: Number(line.commission),
    }));
    return [
      {
        id: "received",
        label: "Received",
        items: received,
        amountLabel: "Received from clients",
        countLabel: "Days with payments",
      },
      {
        id: "delivered",
        label: "Delivered",
        items: delivered,
        amountLabel: "Earned from clients",
        countLabel: "Items delivered",
      },
      { id: "cost", label: "Team cost", items: cost, amountLabel: "Paid to the team", countLabel: "Payments out" },
      {
        id: "margin",
        label: "Margin",
        items: margin,
        amountLabel: "Received minus team cost",
        countLabel: "Days with money moving",
      },
    ];
  }, [series.days, earnings]);

  return (
    <EarningsPanel
      series={lines}
      money={(amount) => money(amount, earnings?.currency ?? currency)}
      eyebrow="MONEY OVER TIME"
      loading={series.days === null && !series.error}
      error={series.error || error}
    />
  );
}

/* ------------------------------------------------------------------ target, top client */

/** The month's money-in goal (owner request 2026-12-05), set right here. */
function TargetPanel({
  insights,
  currency,
  onSaved,
}: {
  insights: Insights | null;
  currency: string;
  onSaved: () => void;
}) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const target = insights?.money.monthly_target ? Number(insights.money.monthly_target) : null;
  const progress = Number(insights?.money.target_progress ?? 0);
  const pct = target ? Math.min((progress / target) * 100, 100) : 0;

  const save = async () => {
    const amount = value.trim() === "" ? null : Number(value);
    if (amount !== null && (!Number.isFinite(amount) || amount < 0)) {
      setError("Type an amount, or leave it empty to remove the target.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await api("/api/company/finance/monthly-target", { method: "PUT", json: { monthly_target: amount } });
      setEditing(false);
      onSaved();
    } catch (requestError) {
      setError(errorText(requestError, "Unable to save the target."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <article className="company-dashboard-panel production-dash-panel">
      <PanelHead
        eyebrow="MONTHLY TARGET"
        title={target ? `${money(progress, currency)} of ${money(target, currency)}` : "No target set"}
        aside={
          !editing && !hidden && insights ? (
            <button
              type="button"
              className="production-dash-link production-dash-link-button"
              onClick={() => {
                setValue(target ? String(target) : "");
                setError("");
                setEditing(true);
              }}
            >
              {target ? "Change" : "Set target"}
            </button>
          ) : undefined
        }
      />
      <div className="production-dash-panel-body">
        {editing ? (
          <form
            className="production-dash-target-form"
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <label>
              <span>Money in this month ({currency})</span>
              <input
                className="management-input"
                inputMode="decimal"
                value={value}
                onChange={(event) => setValue(event.target.value.replace(/[^\d.]/g, ""))}
                placeholder="Empty = no target"
                autoFocus
              />
            </label>
            {error && <p className="production-dash-error">{error}</p>}
            <div>
              <button type="button" className="management-secondary-action" onClick={() => setEditing(false)}>
                Cancel
              </button>
              <button type="submit" className="management-primary-action" disabled={saving}>
                {saving ? "Saving…" : "Save"}
              </button>
            </div>
          </form>
        ) : (
          <div className="production-dash-target">
            <svg viewBox="0 0 36 36" role="img" aria-label={target ? "Target progress" : "No target"}>
              <circle className="track" cx="18" cy="18" r="15" />
              {target ? (
                <circle
                  className="done"
                  cx="18"
                  cy="18"
                  r="15"
                  strokeDasharray={`${hidden ? 0 : (pct / 100) * 94.25} 94.25`}
                  transform="rotate(-90 18 18)"
                />
              ) : null}
            </svg>
            <p className="production-dash-footnote">
              {target
                ? `${hidden ? "••" : Math.round(pct)}% of this month's target received from clients.`
                : "Set a money-in goal for the month and watch it fill up here."}
            </p>
          </div>
        )}
      </div>
    </article>
  );
}

function TopClientPanel({ insights, currency }: { insights: Insights | null; currency: string }) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const top = insights?.top_client;
  const risky = top ? top.share_pct > 40 : false;
  return (
    <article className="company-dashboard-panel production-dash-panel">
      <PanelHead eyebrow="TOP CLIENT SHARE" title={top ? `${hidden ? "••" : top.share_pct.toFixed(0)}%` : "–"} />
      <div className="production-dash-panel-body">
        <p className={`production-dash-footnote${risky && !hidden ? " warn" : ""}`}>
          {top
            ? `${top.client.name}: ${money(top.received, currency)} of the money received in this period.${
                risky && !hidden ? " Over 40% from one client is a risk." : ""
              }`
            : "No client payments in this period."}
        </p>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ aging, profit, services */

function AgingPanel({ insights }: { insights: Insights }) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const rows = [
    { label: "0–30 days", value: Number(insights.aging.days_0_30), tone: "" },
    { label: "31–60 days", value: Number(insights.aging.days_31_60), tone: "near" },
    { label: "60+ days", value: Number(insights.aging.days_60_plus), tone: "over" },
  ];
  const total = rows.reduce((sum, row) => sum + row.value, 0);
  return (
    <article className="company-dashboard-panel production-dash-panel production-dash-budgets">
      <PanelHead
        eyebrow="TO COLLECT · BY AGE"
        title={total > 0 ? `${money(total, insights.currency)} due` : "Nothing to collect"}
        aside={
          <Link href="/payments" className="production-dash-link">
            Record payment
          </Link>
        }
      />
      <div className="production-dash-panel-body">
        <ul className="production-dash-meters">
          {rows.map((row) => (
            <li key={row.label}>
              <div>
                <strong>{row.label}</strong>
                <span className={row.value > 0 && row.tone ? row.tone : undefined}>
                  {money(row.value, insights.currency)}
                </span>
              </div>
              <span className={`meter${row.tone ? ` ${row.tone}` : ""}`} aria-hidden="true">
                <i style={{ width: `${total > 0 && !hidden ? (row.value / total) * 100 : 0}%` }} />
              </span>
            </li>
          ))}
        </ul>
        <p className="production-dash-footnote">How long the unpaid work has waited. Chase the oldest first.</p>
      </div>
    </article>
  );
}

function ClientProfitPanel({ insights }: { insights: Insights }) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const rows = insights.clients
    .filter((row) => Number(row.delivered) > 0)
    .sort((a, b) => Number(b.profit) - Number(a.profit))
    .slice(0, 6);
  const max = Math.max(1, ...rows.map((row) => Math.abs(Number(row.profit))));
  return (
    <article className="company-dashboard-panel production-dash-panel production-dash-budgets">
      <PanelHead eyebrow="PROFIT PER CLIENT" title="Work delivered in this period" />
      <div className="production-dash-panel-body">
        {rows.length === 0 ? (
          <p className="production-dash-empty">
            <UsersRound aria-hidden="true" />
            No work delivered in this period.
          </p>
        ) : (
          <ul
            className="production-dash-meters production-dash-insight-list"
            aria-label="Profit per client"
            tabIndex={rows.length > 3 ? 0 : undefined}
          >
            {rows.map((row) => (
              <li key={row.client.id}>
                <div>
                  <strong>{row.client.name}</strong>
                  <span className={Number(row.profit) < 0 ? "over" : undefined}>
                    {money(row.profit, insights.currency)}
                  </span>
                </div>
                <span className="meter" aria-hidden="true">
                  <i style={{ width: `${hidden ? 0 : (Math.abs(Number(row.profit)) / max) * 100}%` }} />
                </span>
                <small>
                  {money(row.delivered, insights.currency)} delivered
                  {Number(row.commission) > 0 ? ` · ${money(row.commission, insights.currency)} commission` : ""}
                </small>
              </li>
            ))}
          </ul>
        )}
        <p className="production-dash-footnote">
          Client price minus manager commission. Salaries are not split per client.
        </p>
      </div>
    </article>
  );
}

function ServiceMarginPanel({ insights }: { insights: Insights }) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const rows = insights.services.slice(0, 6);
  const total = rows.reduce((sum, row) => sum + Number(row.delivered), 0);
  return (
    <article className="company-dashboard-panel production-dash-panel production-dash-budgets">
      <PanelHead eyebrow="MARGIN BY SERVICE" title="Which work earns most" />
      <div className="production-dash-panel-body">
        {rows.length === 0 ? (
          <p className="production-dash-empty">
            <PiggyBank aria-hidden="true" />
            No work delivered in this period.
          </p>
        ) : (
          <ul
            className="production-dash-meters production-dash-insight-list"
            aria-label="Margin by service"
            tabIndex={rows.length > 3 ? 0 : undefined}
          >
            {rows.map((row) => (
              <li key={`${row.service.id}-${row.service.name}`}>
                <div>
                  <strong>{row.service.name}</strong>
                  <span>{row.margin_pct === null ? "–" : `${hidden ? "••" : row.margin_pct.toFixed(0)}% margin`}</span>
                </div>
                <span className="meter" aria-hidden="true">
                  <i style={{ width: `${total > 0 && !hidden ? (Number(row.delivered) / total) * 100 : 0}%` }} />
                </span>
                <small>
                  {row.items} {row.items === 1 ? "item" : "items"} · {money(row.delivered, insights.currency)} ·{" "}
                  {money(row.margin, insights.currency)} after commission
                </small>
              </li>
            ))}
          </ul>
        )}
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ clients table */

/** Budget, billing and payments of every client in one table (owner request 2026-12-05).
 * Replaces Budget watch, Client payments and the client half of the sheet alerts. */
function ClientsPanel({ insights, sheets }: { insights: Insights; sheets: SheetsOverview | null }) {
  const money = usePrivateMoney(formatMoney);
  const { hidden } = useMoneyPrivacy();
  const [showAll, setShowAll] = useState(false);
  const sheetOf = useMemo(() => new Map((sheets?.clients ?? []).map((owner) => [owner.id, owner])), [sheets]);
  const rows = showAll ? insights.clients : insights.clients.slice(0, 8);
  const totalDue = insights.clients.reduce((sum, row) => sum + Number(row.due), 0);
  return (
    <article className="company-dashboard-panel production-dash-panel">
      <PanelHead
        eyebrow="CLIENTS"
        title={totalDue > 0 ? `${money(totalDue, insights.currency)} to collect` : "All clients paid up"}
        aside={
          <Link href="/sheets?tab=clients" className="production-dash-link">
            All sheets
          </Link>
        }
      />
      <div className="production-dash-panel-body">
        {insights.clients.length === 0 ? (
          <p className="production-dash-empty">
            <Wallet aria-hidden="true" />
            Nothing billed or paid yet. Approved work and client payments show up here.
          </p>
        ) : (
          <>
            <div className="production-dash-table-wrap">
              <table className="production-dash-table production-dash-clients">
                <thead>
                  <tr>
                    <th scope="col">Client</th>
                    <th scope="col">Budget used</th>
                    <th scope="col">Billed</th>
                    <th scope="col">Received</th>
                    <th scope="col">Due</th>
                    <th scope="col">Unpaid for</th>
                    <th scope="col">Last payment</th>
                    <th scope="col">Invoices</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row) => {
                    const sheet = sheetOf.get(row.client.id);
                    const used = row.budget_percent_used;
                    const tone = used === null ? "" : used > 100 ? " over" : used >= 80 ? " near" : "";
                    return (
                      <tr key={row.client.id}>
                        <th scope="row">
                          <Link
                            href={`/sheets?tab=clients&owner=${row.client.id}`}
                            className="production-dash-sheet-link"
                          >
                            {row.client.name}
                          </Link>
                          {sheet && sheet.status !== "OK" && (
                            <small className={sheet.status === "NEAR" ? "near" : "over"}>
                              {STATUS_TEXT[sheet.status]}
                            </small>
                          )}
                        </th>
                        <td>
                          {used === null ? (
                            "No payment yet"
                          ) : (
                            <span className="production-dash-cell-meter">
                              <span className={`meter${tone}`} aria-hidden="true">
                                <i style={{ width: `${hidden ? 0 : Math.min(used, 100)}%` }} />
                              </span>
                              {hidden ? "••" : Math.round(used)}%
                            </span>
                          )}
                        </td>
                        <td>{money(row.billed, insights.currency)}</td>
                        <td>{money(row.received, insights.currency)}</td>
                        <td className={Number(row.due) > 0 ? "strong" : undefined}>
                          {Number(row.due) > 0 ? money(row.due, insights.currency) : "Paid up"}
                        </td>
                        <td className={(row.oldest_due_days ?? 0) > 60 ? "negative" : undefined}>
                          {row.oldest_due_days === null ? "–" : `${row.oldest_due_days} d`}
                        </td>
                        <td>{row.last_payment_on ? formatDate(row.last_payment_on) : "–"}</td>
                        <td className={row.overdue_invoices > 0 ? "negative" : undefined}>
                          {row.overdue_invoices > 0
                            ? `${row.overdue_invoices} overdue`
                            : row.unpaid_invoices > 0
                              ? `${row.unpaid_invoices} sent`
                              : "–"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {insights.clients.length > rows.length && (
              <button type="button" className="earn-more" onClick={() => setShowAll(true)}>
                Show all {insights.clients.length}
              </button>
            )}
          </>
        )}
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ manager sheets */

/** Managers whose current sheet is running low or used up (2026-11-14). Clients are in the
 * Clients table now (2026-12-05). */
function ManagerSheetsPanel({ sheets, currency }: { sheets: SheetsOverview | null; currency: string }) {
  const money = usePrivateMoney(formatMoney);
  const owners = sheets?.managers ?? [];
  const alerts = owners.filter((owner) => owner.status !== "OK");
  return (
    <article className="company-dashboard-panel production-dash-panel production-dash-budgets">
      <PanelHead
        eyebrow="MANAGER SHEETS"
        title={
          !sheets
            ? "Payment sheets"
            : alerts.length === 0
              ? owners.length
                ? "Every manager has money left"
                : "No manager sheets yet"
              : `${alerts.length} ${alerts.length === 1 ? "needs" : "need"} a top-up soon`
        }
        aside={
          <Link href="/sheets?tab=managers" className="production-dash-link">
            All sheets
          </Link>
        }
      />
      <div className="production-dash-panel-body">
        {alerts.length === 0 ? (
          <p className="production-dash-empty">
            <PiggyBank aria-hidden="true" />
            {!sheets
              ? "Loading sheets…"
              : owners.length
                ? `${owners.length} open ${owners.length === 1 ? "sheet" : "sheets"}, none running low.`
                : "A sheet opens when you send a manager top-up."}
          </p>
        ) : (
          <ul className="production-dash-meters">
            {alerts.map((owner) => {
              const tone = owner.status === "NEAR" ? "near" : "over";
              return (
                <li key={`${owner.kind}-${owner.id}`}>
                  <div>
                    <strong>
                      <Link href={`/sheets?tab=managers&owner=${owner.id}`} className="production-dash-sheet-link">
                        {owner.name}
                      </Link>
                    </strong>
                    <span className={tone}>{STATUS_TEXT[owner.status]}</span>
                  </div>
                  <span
                    className={`meter ${tone}`}
                    role="meter"
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={Math.round(owner.percent_used)}
                    aria-label={`${owner.name} sheet used`}
                  >
                    <i style={{ width: `${Math.min(owner.percent_used, 100)}%` }} />
                  </span>
                  <small>
                    Sheet {owner.sheets.length} · {ownerLine(owner, money, currency)}
                    {owner.ran_out_on ? ` · ran out ${formatDate(owner.ran_out_on)}` : ""}
                  </small>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ payments by date */

/** Every payment of a month, day by day (owner request 2026-11-28): client payments in,
 * salaries and manager top-ups out. Closed until asked for (2026-12-05). */
function AdminPaymentsPanel({ currency }: { currency: string }) {
  const [open, setOpen] = useState(false);
  if (open) return <PaymentsByDate currency={currency} />;
  return (
    <article className="company-dashboard-panel production-dash-panel">
      <PanelHead
        eyebrow="PAYMENTS BY DATE"
        title="Every payment in and out"
        aside={
          <button
            type="button"
            className="production-dash-link production-dash-link-button"
            onClick={() => setOpen(true)}
          >
            Show
          </button>
        }
      />
      <div className="production-dash-panel-body">
        <p className="production-dash-footnote">
          Client payments in, salaries and manager top-ups out, day by day for any month.
        </p>
      </div>
    </article>
  );
}

function PaymentsByDate({ currency }: { currency: string }) {
  const money = usePrivateMoney(formatMoney);
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  });
  const [rows, setRows] = useState<DatedPayment[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    const range = query({ ...monthRange(month), page_size: 100 });
    try {
      const [received, salaries, payouts] = await Promise.all([
        api<PaymentList<ClientPayment>>(`/api/company/finance/client-payments${range}`),
        api<PaymentList<SalaryPayment>>(`/api/company/finance/salary-payments${range}`),
        api<PaymentList<ManagerPayout>>(`/api/company/finance/manager-payouts${range}`),
      ]);
      const note = (method: ClientPayment["method"], reference: string) =>
        `${methodLabel(method)}${reference ? ` · ${reference}` : ""}`;
      setRows([
        ...received.items.map((item) => ({
          id: `c-${item.id}`,
          day: item.received_on,
          title: item.client.name,
          detail: `Client payment · ${note(item.method, item.reference)}`,
          amount: Number(item.amount),
          direction: "IN" as const,
        })),
        ...salaries.items.map((item) => ({
          id: `s-${item.id}`,
          day: item.paid_on,
          title: item.employee_name,
          detail: `Salary for ${new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric" }).format(
            new Date(`${item.period_month.slice(0, 10)}T00:00:00`),
          )} · ${note(item.method, item.reference)}`,
          amount: Number(item.amount),
          direction: "OUT" as const,
        })),
        ...payouts.items.map((item) => ({
          id: `p-${item.id}`,
          day: item.paid_on,
          title: item.manager_name,
          detail: `Manager top-up · ${note(item.method, item.reference)}`,
          amount: Number(item.amount),
          direction: "OUT" as const,
        })),
      ]);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load payments."));
    } finally {
      setLoading(false);
    }
  }, [month]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);
  useLiveRefresh(["payment.", "payout.", "salary."], () => void load());

  return (
    <PaymentsByDatePanel
      rows={rows}
      month={month}
      onMonth={setMonth}
      money={(amount) => money(amount, currency)}
      loading={loading}
      error={error}
      inLabel="Received from clients"
      outLabel="Paid to the team"
    />
  );
}

/* ------------------------------------------------------------------ work by status */

function StatusPanel({ data, insights }: { data: AdminDashboard; insights: Insights | null }) {
  const stages = new Map((insights?.stages ?? []).map((stage) => [stage.status, stage]));
  const rows = WORKFLOW.map((status) => ({ status, count: data.status_counts[status] ?? 0 }));
  const max = Math.max(...rows.map((row) => row.count), 1);
  return (
    <article className="company-dashboard-panel production-dash-panel">
      <PanelHead eyebrow="WORK" title={`${data.open_tasks} open ${data.open_tasks === 1 ? "task" : "tasks"}`} />
      <div className="production-dash-panel-body">
        <ul className="production-dash-bars production-dash-stages" aria-label="Tasks by status">
          {rows.map((row) => {
            const stage = stages.get(row.status);
            const slowest = insights?.bottleneck === row.status;
            return (
              <li key={row.status}>
                <Link href={`/tasks?status=${row.status}`}>
                  <span>{STATUS_LABELS[row.status]}</span>
                  <span className="track" aria-hidden="true">
                    {row.count > 0 && <i style={{ width: `${(row.count / max) * 100}%` }} />}
                  </span>
                  <b>{row.count}</b>
                  <em className={slowest ? "slowest" : undefined} title="Average time work stays in this status">
                    {stage && stage.moves > 0 ? duration(stage.avg_hours) : ""}
                  </em>
                </Link>
              </li>
            );
          })}
        </ul>
        <p className="production-dash-footnote">
          {data.overdue_tasks > 0 ? `${data.overdue_tasks} overdue · ` : ""}
          Average turnaround {days(insights?.avg_turnaround_days ?? null)}
          {insights?.bottleneck ? ` · work waits longest in ${STATUS_LABELS[insights.bottleneck]}` : ""}
        </p>
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------ team */

function TeamPanel({ data, insights }: { data: AdminDashboard; insights: Insights | null }) {
  const money = usePrivateMoney(formatMoney);
  const pending = new Map(data.team.map((row) => [row.person.id, row.pending]));
  // The insights list every active manager and employee; until they load, show the workload.
  const people: Insights["people"] =
    insights?.people ??
    data.team.map((row) => ({
      person: row.person,
      open_tasks: row.open_tasks,
      delivered: row.completed_tasks,
      with_due: 0,
      on_time: 0,
      on_time_pct: null,
      revisions: 0,
      avg_turnaround_days: null,
    }));
  const max = Math.max(...people.map((row) => row.delivered), 1);
  return (
    <article className="company-dashboard-panel production-dash-panel">
      <PanelHead
        eyebrow="TEAM"
        title="Performance"
        aside={
          <Link href="/payments" className="production-dash-link">
            Payouts
          </Link>
        }
      />
      <div className="production-dash-panel-body">
        {people.length === 0 ? (
          <p className="production-dash-empty">
            <UsersRound aria-hidden="true" />
            No managers or employees yet.
          </p>
        ) : (
          <ul className="production-dash-team">
            {people.map((row) => {
              const owed = Number(pending.get(row.person.id) ?? 0);
              return (
                <li key={row.person.id}>
                  <b aria-hidden="true" style={row.person.image_url ? { overflow: "hidden" } : undefined}>
                    <PersonPhoto name={row.person.name} image={row.person.image_url} />
                  </b>
                  <span>
                    <strong>{row.person.name}</strong>
                    <small>
                      {row.person.role === "MANAGER" ? "Manager" : "Employee"} · {row.delivered} delivered ·{" "}
                      {row.open_tasks} open
                      {row.on_time_pct !== null ? ` · ${Math.round(row.on_time_pct)}% on time` : ""}
                      {row.revisions > 0 ? ` · ${row.revisions} sent back` : ""}
                      {row.avg_turnaround_days !== null ? ` · ${days(row.avg_turnaround_days)} per task` : ""}
                      {owed > 0 ? ` · ${money(owed, data.currency)} to pay` : ""}
                    </small>
                    <span className="track" aria-hidden="true">
                      {row.delivered > 0 && <i style={{ width: `${(row.delivered / max) * 100}%` }} />}
                    </span>
                  </span>
                </li>
              );
            })}
          </ul>
        )}
        <p className="production-dash-footnote">
          On time = handed in on or before the due date. Sent back = changes asked for after handing in.
        </p>
      </div>
    </article>
  );
}
