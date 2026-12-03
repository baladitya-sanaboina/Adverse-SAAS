"use client";

/*
 * Campaigns (owner request 2026-12-03): a creator's own brand deals on a board like Tasks.
 * Lead -> Confirmed -> Pitched to Brand -> Brand Approved -> Recording -> Video Approval -> Posted
 * -> Payment Done, or Lost. Each deal has an amount (+ GST), the payments that came in and a
 * creator invoice (PDF in the creator's own name, no Adverse branding).
 *
 * Private to this client: the Admin cannot see it, and the page only exists for clients the
 * Admin turned it on for in Access Control (the server refuses everyone else).
 */
import {
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type DragEvent,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  CalendarDays,
  Download,
  IdCard,
  IndianRupee,
  LayoutGrid,
  List,
  LockKeyhole,
  Megaphone,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Wallet,
  X,
} from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { OrbitLoader } from "@/components/loader/orbit-loader";
import { Toast } from "@/components/feedback/toast";
import "@/styles/campaigns.css";

type Stage =
  | "LEAD"
  | "CONFIRMED"
  | "PITCHED"
  | "BRAND_APPROVED"
  | "RECORDING"
  | "VIDEO_APPROVAL"
  | "POSTED"
  | "PAID"
  | "LOST";
type PaymentState = "UNPAID" | "PARTLY_PAID" | "PAID";
type Payment = { id: string; amount: string; paid_on: string; note: string | null };
type Campaign = {
  id: string;
  code: string | null;
  brand: string;
  title: string | null;
  platform: string;
  deliverables: string | null;
  agency_name: string | null;
  agency_gstin: string | null;
  agency_address: string | null;
  amount: string;
  gst_percent: string | null;
  gst_amount: string;
  total: string;
  received: string;
  pending: string;
  payment_state: PaymentState;
  stage: Stage;
  posting_date: string | null;
  invoice_date: string | null;
  notes: string | null;
  brief_url: string | null;
  video_url: string | null;
  post_url: string | null;
  created_at: string;
  stage_changed_at: string;
  payments: Payment[];
};
type Profile = {
  name: string | null;
  title: string | null;
  instagram: string | null;
  email: string | null;
  phone: string | null;
  pan: string | null;
  account_holder: string | null;
  account_number: string | null;
  ifsc: string | null;
  bank_name: string | null;
};
type Board = {
  summary: { campaigns: number; active: number; value: string; received: string; pending: string };
  campaigns: Campaign[];
  profile: Profile;
  client_name: string;
};

const STAGES: { value: Stage; label: string; hint: string }[] = [
  { value: "LEAD", label: "Lead", hint: "A brand reached out; not fixed yet." },
  { value: "CONFIRMED", label: "Confirmed", hint: "Fixed. To do." },
  { value: "PITCHED", label: "Pitched to Brand", hint: "The idea and budget went to the brand." },
  { value: "BRAND_APPROVED", label: "Brand Approved", hint: "The brand said yes." },
  { value: "RECORDING", label: "Recording", hint: "Shooting the video." },
  { value: "VIDEO_APPROVAL", label: "Video Approval", hint: "Video sent; waiting for approval." },
  { value: "POSTED", label: "Posted", hint: "Live. Waiting for payment." },
  { value: "PAID", label: "Payment Done", hint: "Paid in full." },
  { value: "LOST", label: "Lost", hint: "The brand said no or it fell through." },
];
const STAGE_LABEL = Object.fromEntries(STAGES.map((item) => [item.value, item.label])) as Record<Stage, string>;
const PAYMENT_LABEL: Record<PaymentState, string> = {
  UNPAID: "Not paid",
  PARTLY_PAID: "Part paid",
  PAID: "Paid",
};
const PLATFORMS = ["Instagram", "YouTube", "Instagram + YouTube", "Facebook", "LinkedIn", "X (Twitter)", "Other"];
const BASE = "/api/client-portal/campaigns";

async function call<T>(path: string, init: { method?: string; json?: unknown } = {}): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    method: init.method ?? "GET",
    headers: init.json === undefined ? undefined : { "Content-Type": "application/json" },
    body: init.json === undefined ? undefined : JSON.stringify(init.json),
    cache: "no-store",
  });
  if (response.status === 204) return undefined as T;
  const body = (await response.json().catch(() => null)) as (T & { detail?: string | { msg?: string }[] }) | null;
  if (!response.ok) {
    const detail = body?.detail;
    const text = Array.isArray(detail) ? detail[0]?.msg : detail;
    throw new Error(typeof text === "string" ? text.replace(/^Value error, /, "") : "Something went wrong.");
  }
  return body as T;
}

function rupees(value: string | number | null | undefined): string {
  const amount = Number(value ?? 0);
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: amount % 1 ? 2 : 0,
  }).format(amount);
}

function shortDate(value: string | null): string {
  if (!value) return "";
  return new Date(`${value}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function today(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}

type Form = {
  code: string;
  brand: string;
  title: string;
  platform: string;
  deliverables: string;
  agency_name: string;
  agency_gstin: string;
  agency_address: string;
  amount: string;
  gst_percent: string;
  stage: Stage;
  posting_date: string;
  invoice_date: string;
  notes: string;
  brief_url: string;
  video_url: string;
  post_url: string;
};

function formOf(campaign: Campaign | null, stage: Stage = "LEAD"): Form {
  return {
    code: campaign?.code ?? "",
    brand: campaign?.brand ?? "",
    title: campaign?.title ?? "",
    platform: campaign?.platform ?? "Instagram",
    deliverables: campaign?.deliverables ?? "",
    agency_name: campaign?.agency_name ?? "",
    agency_gstin: campaign?.agency_gstin ?? "",
    agency_address: campaign?.agency_address ?? "",
    amount: campaign ? String(Number(campaign.amount)) : "",
    gst_percent: campaign?.gst_percent ? String(Number(campaign.gst_percent)) : "",
    stage: campaign?.stage ?? stage,
    posting_date: campaign?.posting_date ?? "",
    invoice_date: campaign?.invoice_date ?? "",
    notes: campaign?.notes ?? "",
    brief_url: campaign?.brief_url ?? "",
    video_url: campaign?.video_url ?? "",
    post_url: campaign?.post_url ?? "",
  };
}

function payload(form: Form) {
  const text = (value: string) => value.trim() || null;
  return {
    code: text(form.code),
    brand: form.brand.trim(),
    title: text(form.title),
    platform: form.platform.trim() || "Instagram",
    deliverables: text(form.deliverables),
    agency_name: text(form.agency_name),
    agency_gstin: text(form.agency_gstin),
    agency_address: text(form.agency_address),
    amount: form.amount.trim() ? form.amount.trim() : "0",
    gst_percent: text(form.gst_percent),
    stage: form.stage,
    posting_date: form.posting_date || null,
    invoice_date: form.invoice_date || null,
    notes: text(form.notes),
    brief_url: text(form.brief_url),
    video_url: text(form.video_url),
    post_url: text(form.post_url),
  };
}

export function CampaignsPage() {
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");
  const [view, setView] = useState<"board" | "list">("board");
  const [open, setOpen] = useState<{ id: string | null; stage?: Stage } | null>(null);
  const [profileOpen, setProfileOpen] = useState(false);
  const [dragging, setDragging] = useState<string | null>(null);
  const [hover, setHover] = useState<Stage | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setBoard(await call<Board>(""));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load your campaigns.");
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  const shown = useMemo(() => {
    const term = search.trim().toLowerCase();
    return (board?.campaigns ?? []).filter(
      (item) =>
        !term ||
        `${item.brand} ${item.title ?? ""} ${item.code ?? ""} ${item.agency_name ?? ""}`.toLowerCase().includes(term),
    );
  }, [board, search]);

  async function reloadQuietly() {
    try {
      setBoard(await call<Board>(""));
    } catch {
      // The card already shows the change; the totals catch up on the next load.
    }
  }

  function replace(next: Campaign) {
    setBoard((current) =>
      current ? { ...current, campaigns: [next, ...current.campaigns.filter((item) => item.id !== next.id)] } : current,
    );
    void reloadQuietly();
  }

  async function move(campaign: Campaign, stage: Stage) {
    if (campaign.stage === stage) return;
    setBoard((current) =>
      current
        ? {
            ...current,
            campaigns: current.campaigns.map((item) => (item.id === campaign.id ? { ...item, stage } : item)),
          }
        : current,
    );
    try {
      const next = await call<Campaign>(`/${campaign.id}/stage`, { method: "POST", json: { stage } });
      replace(next);
      setNotice(`${campaign.brand} moved to ${STAGE_LABEL[stage]}.`);
    } catch (reason) {
      setNotice(reason instanceof Error ? reason.message : "Could not move the campaign.");
      void load();
    }
  }

  async function refresh() {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  }

  const selected = open?.id ? (board?.campaigns.find((item) => item.id === open.id) ?? null) : null;

  return (
    <>
      <DashboardHero
        title=""
        highlight="Campaigns"
        description="Every brand deal from first contact to payment, on one board. Only you can see this page."
        compact
      />
      <div className="dash-content">
        <section className="cmp" aria-live="polite">
          <Toast message={notice} onClose={() => setNotice("")} />
          {error ? (
            <div className="cmp-state">
              <p>{error}</p>
              <button type="button" className="cmp-btn" onClick={() => void load()}>
                Retry
              </button>
            </div>
          ) : !board ? (
            <div className="cmp-state">
              <OrbitLoader size={56} label="Loading your campaigns" />
            </div>
          ) : (
            <>
              <p className="cmp-private">
                <LockKeyhole aria-hidden="true" />
                <span>
                  <strong>Private to you.</strong> Only your login can open your campaigns, payments and invoice
                  details. The Adverse team, including admins, cannot see them.
                </span>
              </p>
              <div className="cmp-cards">
                <article>
                  <span>
                    <Megaphone aria-hidden="true" />
                  </span>
                  <div>
                    <small>Active campaigns</small>
                    <strong>{board.summary.active}</strong>
                    <em>{board.summary.campaigns} in all</em>
                  </div>
                </article>
                <article>
                  <span>
                    <IndianRupee aria-hidden="true" />
                  </span>
                  <div>
                    <small>Deal value</small>
                    <strong>{rupees(board.summary.value)}</strong>
                    <em>Confirmed deals, with GST</em>
                  </div>
                </article>
                <article className="good">
                  <span>
                    <Wallet aria-hidden="true" />
                  </span>
                  <div>
                    <small>Received</small>
                    <strong>{rupees(board.summary.received)}</strong>
                    <em>Payments recorded</em>
                  </div>
                </article>
                <article className="wait">
                  <span>
                    <CalendarDays aria-hidden="true" />
                  </span>
                  <div>
                    <small>Pending</small>
                    <strong>{rupees(board.summary.pending)}</strong>
                    <em>Still to come in</em>
                  </div>
                </article>
              </div>

              <div className="cmp-toolbar">
                <label className="cmp-search">
                  <Search aria-hidden="true" />
                  <input
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                    placeholder="Search brand, code or agency"
                    aria-label="Search campaigns"
                  />
                </label>
                <div className="cmp-views" role="group" aria-label="View">
                  <button
                    type="button"
                    className={view === "board" ? "on" : undefined}
                    aria-pressed={view === "board"}
                    onClick={() => setView("board")}
                  >
                    <LayoutGrid aria-hidden="true" /> Board
                  </button>
                  <button
                    type="button"
                    className={view === "list" ? "on" : undefined}
                    aria-pressed={view === "list"}
                    onClick={() => setView("list")}
                  >
                    <List aria-hidden="true" /> List
                  </button>
                </div>
                <button
                  type="button"
                  className="cmp-btn ghost icon"
                  onClick={() => void refresh()}
                  disabled={refreshing}
                  aria-label="Refresh"
                  title="Refresh"
                >
                  <RefreshCw className={refreshing ? "spin" : undefined} aria-hidden="true" />
                </button>
                <button type="button" className="cmp-btn ghost" onClick={() => setProfileOpen(true)}>
                  <IdCard aria-hidden="true" /> Invoice details
                </button>
                <button type="button" className="cmp-btn primary" onClick={() => setOpen({ id: null })}>
                  <Plus aria-hidden="true" /> New campaign
                </button>
              </div>

              {!board.profile.name && (
                <p className="cmp-hint">
                  Add your{" "}
                  <button type="button" onClick={() => setProfileOpen(true)}>
                    invoice details
                  </button>{" "}
                  (name, PAN, bank) once, and every campaign can make its invoice.
                </p>
              )}

              {view === "board" ? (
                <div className="cmp-board">
                  {STAGES.map((stage) => {
                    const items = shown.filter((item) => item.stage === stage.value);
                    const value = items.reduce((sum, item) => sum + Number(item.total), 0);
                    return (
                      <section
                        key={stage.value}
                        className={`cmp-column${hover === stage.value && dragging ? " drop" : ""}${
                          stage.value === "LOST" ? " lost" : ""
                        }`}
                        aria-label={`${stage.label}, ${items.length} campaigns`}
                        onDragOver={(event: DragEvent) => {
                          if (!dragging) return;
                          event.preventDefault();
                          setHover(stage.value);
                        }}
                        onDragLeave={() => setHover((current) => (current === stage.value ? null : current))}
                        onDrop={(event: DragEvent) => {
                          event.preventDefault();
                          const campaign = board.campaigns.find((item) => item.id === dragging);
                          setDragging(null);
                          setHover(null);
                          if (campaign) void move(campaign, stage.value);
                        }}
                      >
                        <header title={stage.hint}>
                          <strong>{stage.label}</strong>
                          <span>{items.length}</span>
                          {value > 0 && <small>{rupees(value)}</small>}
                        </header>
                        <div className="cmp-cards-list">
                          {items.map((item) => (
                            <button
                              key={item.id}
                              type="button"
                              draggable
                              className={`cmp-card${dragging === item.id ? " dragging" : ""}`}
                              onClick={() => setOpen({ id: item.id })}
                              onDragStart={(event) => {
                                event.dataTransfer.effectAllowed = "move";
                                event.dataTransfer.setData("text/plain", item.id);
                                setDragging(item.id);
                              }}
                              onDragEnd={() => {
                                setDragging(null);
                                setHover(null);
                              }}
                            >
                              <span className="cmp-card-top">
                                <strong>{item.brand}</strong>
                                {item.code && <small>{item.code}</small>}
                              </span>
                              {item.title && <span className="cmp-card-title">{item.title}</span>}
                              <span className="cmp-card-meta">
                                <b>{Number(item.total) > 0 ? rupees(item.total) : "No amount yet"}</b>
                                {Number(item.total) > 0 &&
                                  (item.payment_state !== "UNPAID" || ["POSTED", "PAID"].includes(item.stage)) && (
                                    <em className={`cmp-pay ${item.payment_state.toLowerCase()}`}>
                                      {PAYMENT_LABEL[item.payment_state]}
                                    </em>
                                  )}
                              </span>
                              <span className="cmp-card-foot">
                                <span>{item.platform}</span>
                                {item.posting_date && (
                                  <span>
                                    <CalendarDays aria-hidden="true" /> {shortDate(item.posting_date)}
                                  </span>
                                )}
                              </span>
                            </button>
                          ))}
                          {stage.value === "LEAD" && (
                            <button
                              type="button"
                              className="cmp-add"
                              onClick={() => setOpen({ id: null, stage: stage.value })}
                            >
                              <Plus aria-hidden="true" /> Add a lead
                            </button>
                          )}
                          {items.length === 0 && stage.value !== "LEAD" && <p className="cmp-empty">Nothing here</p>}
                        </div>
                      </section>
                    );
                  })}
                </div>
              ) : (
                <div className="cmp-table-wrap">
                  <table className="cmp-table">
                    <thead>
                      <tr>
                        <th>Brand</th>
                        <th>Stage</th>
                        <th>Posting</th>
                        <th className="num">Total</th>
                        <th className="num">Received</th>
                        <th className="num">Pending</th>
                        <th>Payment</th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.length === 0 && (
                        <tr>
                          <td colSpan={7} className="cmp-empty">
                            No campaigns yet. Add your first one with New campaign.
                          </td>
                        </tr>
                      )}
                      {shown.map((item) => (
                        <tr key={item.id} onClick={() => setOpen({ id: item.id })}>
                          <td>
                            <strong>{item.brand}</strong>
                            <small>{item.code || item.title || item.platform}</small>
                          </td>
                          <td>{STAGE_LABEL[item.stage]}</td>
                          <td>{shortDate(item.posting_date) || "—"}</td>
                          <td className="num">{rupees(item.total)}</td>
                          <td className="num">{rupees(item.received)}</td>
                          <td className="num">{rupees(item.pending)}</td>
                          <td>
                            <em className={`cmp-pay ${item.payment_state.toLowerCase()}`}>
                              {PAYMENT_LABEL[item.payment_state]}
                            </em>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      </div>

      {open && (
        <CampaignSheet
          key={open.id ?? "new"}
          campaign={selected}
          startStage={open.stage}
          hasProfile={Boolean(board?.profile.name)}
          onClose={() => setOpen(null)}
          onSaved={(next, message, done) => {
            replace(next);
            setNotice(message);
            // Saving the campaign closes it (owner request 2026-12-03); a payment keeps it open.
            setOpen(done ? null : { id: next.id });
          }}
          onDeleted={(campaign) => {
            setBoard((current) =>
              current
                ? { ...current, campaigns: current.campaigns.filter((item) => item.id !== campaign.id) }
                : current,
            );
            void reloadQuietly();
            setNotice(`${campaign.brand} deleted.`);
            setOpen(null);
          }}
          onNeedProfile={() => setProfileOpen(true)}
          onNotice={setNotice}
        />
      )}
      {profileOpen && board && (
        <ProfileSheet
          profile={board.profile}
          onClose={() => setProfileOpen(false)}
          onSaved={(profile) => {
            setBoard((current) => (current ? { ...current, profile } : current));
            setNotice("Invoice details saved.");
            setProfileOpen(false);
          }}
        />
      )}
    </>
  );
}

function Sheet({
  title,
  eyebrow,
  onClose,
  children,
}: {
  title: string;
  eyebrow: string;
  onClose: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="cmp-sheet-layer" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" className="cmp-sheet-backdrop" aria-label="Close" onClick={onClose} />
      <aside className="cmp-sheet">
        <header>
          <div>
            <span>{eyebrow}</span>
            <h2>{title}</h2>
          </div>
          <button type="button" className="cmp-close" aria-label="Close" onClick={onClose}>
            <X aria-hidden="true" />
          </button>
        </header>
        {children}
      </aside>
    </div>
  );
}

function CampaignSheet({
  campaign,
  startStage,
  hasProfile,
  onClose,
  onSaved,
  onDeleted,
  onNeedProfile,
  onNotice,
}: {
  campaign: Campaign | null;
  startStage?: Stage;
  hasProfile: boolean;
  onClose: () => void;
  onSaved: (campaign: Campaign, message: string, done: boolean) => void;
  onDeleted: (campaign: Campaign) => void;
  onNeedProfile: () => void;
  onNotice: (message: string) => void;
}) {
  const [form, setForm] = useState<Form>(() => formOf(campaign, startStage));
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [payment, setPayment] = useState({ amount: "", paid_on: today(), note: "" });
  const set = (key: keyof Form) => (value: string) => setForm((current) => ({ ...current, [key]: value }));

  const amount = Number(form.amount || 0);
  const gst = (amount * Number(form.gst_percent || 0)) / 100;

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!form.brand.trim()) {
      setProblem("Add the brand name.");
      return;
    }
    setBusy(true);
    setProblem("");
    try {
      const next = campaign
        ? await call<Campaign>(`/${campaign.id}`, { method: "PUT", json: payload(form) })
        : await call<Campaign>("", { method: "POST", json: payload(form) });
      onSaved(next, campaign ? "Campaign saved." : `${next.brand} added to ${STAGE_LABEL[next.stage]}.`, true);
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : "Could not save the campaign.");
    } finally {
      setBusy(false);
    }
  }

  async function addPayment(event: FormEvent) {
    event.preventDefault();
    if (!campaign) return;
    if (!(Number(payment.amount) > 0)) {
      setProblem("Enter the amount that came in.");
      return;
    }
    setBusy(true);
    setProblem("");
    try {
      const next = await call<Campaign>(`/${campaign.id}/payments`, {
        method: "POST",
        json: { amount: payment.amount, paid_on: payment.paid_on, note: payment.note.trim() || null },
      });
      setPayment({ amount: "", paid_on: today(), note: "" });
      onSaved(next, `${rupees(payment.amount)} recorded for ${next.brand}.`, false);
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : "Could not record the payment.");
    } finally {
      setBusy(false);
    }
  }

  async function removePayment(item: Payment) {
    if (!campaign) return;
    setBusy(true);
    try {
      const next = await call<Campaign>(`/${campaign.id}/payments/${item.id}`, { method: "DELETE" });
      onSaved(next, "Payment removed.", false);
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : "Could not remove the payment.");
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!campaign) return;
    setBusy(true);
    try {
      await call(`/${campaign.id}`, { method: "DELETE" });
      onDeleted(campaign);
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : "Could not delete the campaign.");
      setBusy(false);
    }
  }

  async function invoice() {
    if (!campaign) return;
    if (!hasProfile) {
      onNotice("Add your invoice details first.");
      onNeedProfile();
      return;
    }
    const response = await fetch(`${BASE}/${campaign.id}/invoice.pdf`, { cache: "no-store" });
    if (!response.ok) {
      const body = (await response.json().catch(() => null)) as { detail?: string } | null;
      onNotice(body?.detail ?? "Could not make the invoice.");
      return;
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `Invoice-${(campaign.code || campaign.brand).replace(/[^A-Za-z0-9]+/g, "-")}.pdf`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Sheet
      eyebrow={
        campaign ? `${STAGE_LABEL[campaign.stage]}${campaign.code ? ` · ${campaign.code}` : ""}` : "New campaign"
      }
      title={campaign ? campaign.brand : "Add a campaign"}
      onClose={onClose}
    >
      {campaign && (
        <div className="cmp-sheet-money">
          <div>
            <small>Total</small>
            <strong>{rupees(campaign.total)}</strong>
          </div>
          <div className="good">
            <small>Received</small>
            <strong>{rupees(campaign.received)}</strong>
          </div>
          <div className="wait">
            <small>Pending</small>
            <strong>{rupees(campaign.pending)}</strong>
          </div>
          <button type="button" className="cmp-btn primary" onClick={() => void invoice()}>
            <Download aria-hidden="true" /> Invoice PDF
          </button>
        </div>
      )}

      <form className="cmp-form" onSubmit={(event) => void save(event)} noValidate>
        <label className="wide">
          <span>Stage</span>
          <LooplessSelect
            value={form.stage}
            onValueChange={(value) => set("stage")(value)}
            ariaLabel="Stage"
            options={STAGES.map((item) => ({ value: item.value, label: item.label }))}
          />
        </label>
        <label>
          <span>Brand *</span>
          <input value={form.brand} onChange={(event) => set("brand")(event.target.value)} placeholder="ICICI" />
        </label>
        <label>
          <span>Campaign code</span>
          <input value={form.code} onChange={(event) => set("code")(event.target.value)} placeholder="BRAND-2026-01" />
        </label>
        <label className="wide">
          <span>Campaign name</span>
          <input
            value={form.title}
            onChange={(event) => set("title")(event.target.value)}
            placeholder="Credit card reel"
          />
        </label>
        <label>
          <span>Platform</span>
          <LooplessSelect
            value={form.platform}
            onValueChange={(value) => set("platform")(value)}
            ariaLabel="Platform"
            options={(PLATFORMS.includes(form.platform) ? PLATFORMS : [form.platform, ...PLATFORMS]).map((item) => ({
              value: item,
              label: item,
            }))}
          />
        </label>
        <label>
          <span>Posting date</span>
          <LooplessDate value={form.posting_date} onValueChange={set("posting_date")} ariaLabel="Posting date" />
        </label>
        <label className="wide">
          <span>What you deliver (printed on the invoice)</span>
          <input
            value={form.deliverables}
            onChange={(event) => set("deliverables")(event.target.value)}
            placeholder="1 Instagram reel + 2 stories"
          />
        </label>

        <h3 className="wide">Money</h3>
        <label>
          <span>Amount (INR, before GST)</span>
          <input
            inputMode="decimal"
            value={form.amount}
            onChange={(event) => set("amount")(event.target.value.replace(/[^0-9.]/g, ""))}
            placeholder="85000"
          />
        </label>
        <label>
          <span>GST % (empty if not applicable)</span>
          <input
            inputMode="decimal"
            value={form.gst_percent}
            onChange={(event) => set("gst_percent")(event.target.value.replace(/[^0-9.]/g, ""))}
            placeholder="18"
          />
        </label>
        {amount > 0 && (
          <p className="wide cmp-total-line">
            Total {rupees(amount + gst)}
            {gst > 0 ? ` (${rupees(amount)} + GST ${rupees(gst)})` : " + GST if applicable"}
          </p>
        )}

        <h3 className="wide">Billed to (agency or brand)</h3>
        <label>
          <span>Agency name</span>
          <input
            value={form.agency_name}
            onChange={(event) => set("agency_name")(event.target.value)}
            placeholder="Agency or brand legal name"
          />
        </label>
        <label>
          <span>GSTIN</span>
          <input
            value={form.agency_gstin}
            onChange={(event) => set("agency_gstin")(event.target.value.toUpperCase())}
            placeholder="15-character GSTIN"
          />
        </label>
        <label className="wide">
          <span>Address</span>
          <textarea
            rows={3}
            value={form.agency_address}
            onChange={(event) => set("agency_address")(event.target.value)}
            placeholder={"Building, street,\nCity, State PIN"}
          />
        </label>
        <label>
          <span>Invoice date</span>
          <LooplessDate value={form.invoice_date} onValueChange={set("invoice_date")} ariaLabel="Invoice date" />
        </label>

        <h3 className="wide">Links and notes</h3>
        <label>
          <span>Brief link</span>
          <input
            value={form.brief_url}
            onChange={(event) => set("brief_url")(event.target.value)}
            placeholder="https://"
          />
        </label>
        <label>
          <span>Video link</span>
          <input
            value={form.video_url}
            onChange={(event) => set("video_url")(event.target.value)}
            placeholder="https://"
          />
        </label>
        <label className="wide">
          <span>Post link</span>
          <input
            value={form.post_url}
            onChange={(event) => set("post_url")(event.target.value)}
            placeholder="https://"
          />
        </label>
        <label className="wide">
          <span>Notes</span>
          <textarea rows={3} value={form.notes} onChange={(event) => set("notes")(event.target.value)} />
        </label>

        {problem && <p className="wide cmp-problem">{problem}</p>}
        <div className="wide cmp-form-actions">
          {campaign &&
            (confirmDelete ? (
              <span className="cmp-confirm">
                Delete {campaign.brand}?
                <button type="button" className="cmp-btn danger" disabled={busy} onClick={() => void remove()}>
                  Delete
                </button>
                <button type="button" className="cmp-btn ghost" onClick={() => setConfirmDelete(false)}>
                  Keep
                </button>
              </span>
            ) : (
              <button type="button" className="cmp-btn ghost danger-text" onClick={() => setConfirmDelete(true)}>
                <Trash2 aria-hidden="true" /> Delete
              </button>
            ))}
          <button type="submit" className="cmp-btn primary" disabled={busy}>
            {busy ? "Saving…" : campaign ? "Save changes" : "Add campaign"}
          </button>
        </div>
      </form>

      {campaign && (
        <section className="cmp-payments" aria-label="Payments">
          <h3>Payments received</h3>
          {campaign.payments.length === 0 ? (
            <p className="cmp-empty">No payment recorded yet.</p>
          ) : (
            <ul>
              {campaign.payments.map((item) => (
                <li key={item.id}>
                  <strong>{rupees(item.amount)}</strong>
                  <span>
                    {shortDate(item.paid_on)}
                    {item.note ? ` · ${item.note}` : ""}
                  </span>
                  <button
                    type="button"
                    aria-label={`Remove ${rupees(item.amount)}`}
                    disabled={busy}
                    onClick={() => void removePayment(item)}
                  >
                    <Trash2 aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form className="cmp-pay-form" onSubmit={(event) => void addPayment(event)} noValidate>
            <input
              inputMode="decimal"
              value={payment.amount}
              onChange={(event) =>
                setPayment((current) => ({ ...current, amount: event.target.value.replace(/[^0-9.]/g, "") }))
              }
              placeholder={Number(campaign.pending) > 0 ? `Amount (pending ${rupees(campaign.pending)})` : "Amount"}
              aria-label="Amount received"
            />
            <LooplessDate
              value={payment.paid_on}
              onValueChange={(value) => setPayment((current) => ({ ...current, paid_on: value || today() }))}
              ariaLabel="Date received"
              clearable={false}
            />
            <input
              value={payment.note}
              onChange={(event) => setPayment((current) => ({ ...current, note: event.target.value }))}
              placeholder="Note (UTR, part 1…)"
              aria-label="Note"
            />
            <button type="submit" className="cmp-btn primary" disabled={busy}>
              <Plus aria-hidden="true" /> Add payment
            </button>
          </form>
        </section>
      )}
    </Sheet>
  );
}

const PROFILE_FIELDS: { key: keyof Profile; label: string; placeholder: string }[] = [
  { key: "name", label: "Your name *", placeholder: "Your full name" },
  { key: "title", label: "What you do", placeholder: "Content Creator & Influencer" },
  { key: "instagram", label: "Instagram", placeholder: "@yourhandle" },
  { key: "email", label: "Email", placeholder: "you@gmail.com" },
  { key: "phone", label: "Phone", placeholder: "+91 98765 43210" },
  { key: "pan", label: "PAN", placeholder: "ABCDE1234F" },
  { key: "account_holder", label: "Account holder name", placeholder: "Name on the bank account" },
  { key: "account_number", label: "Account number", placeholder: "Bank account number" },
  { key: "ifsc", label: "IFSC code", placeholder: "11-character IFSC" },
  { key: "bank_name", label: "Bank name", placeholder: "Bank name" },
];

function ProfileSheet({
  profile,
  onClose,
  onSaved,
}: {
  profile: Profile;
  onClose: () => void;
  onSaved: (profile: Profile) => void;
}) {
  const [form, setForm] = useState<Record<keyof Profile, string>>(
    () =>
      Object.fromEntries(PROFILE_FIELDS.map((field) => [field.key, profile[field.key] ?? ""])) as Record<
        keyof Profile,
        string
      >,
  );
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!form.name.trim()) {
      setProblem("Add your name; it goes on every invoice.");
      return;
    }
    setBusy(true);
    setProblem("");
    try {
      const json = Object.fromEntries(
        Object.entries(form).map(([key, value]) => [
          key,
          key === "pan" || key === "ifsc" ? value.trim().toUpperCase() : value.trim(),
        ]),
      );
      onSaved(await call<Profile>("/profile", { method: "PUT", json }));
    } catch (reason) {
      setProblem(reason instanceof Error ? reason.message : "Could not save your details.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Sheet eyebrow="Your invoices" title="Invoice details" onClose={onClose}>
      <p className="cmp-sheet-intro">
        These go on every campaign invoice, in your own name. Nothing about Adverse is printed on them.
      </p>
      <form className="cmp-form" onSubmit={(event) => void save(event)} noValidate>
        {PROFILE_FIELDS.map((field, index) => (
          <Fragment key={field.key}>
            {index === 6 && <h3 className="wide">Bank (payment details)</h3>}
            <label>
              <span>{field.label}</span>
              <input
                value={form[field.key]}
                onChange={(event) => setForm((current) => ({ ...current, [field.key]: event.target.value }))}
                placeholder={field.placeholder}
              />
            </label>
          </Fragment>
        ))}
        {problem && <p className="wide cmp-problem">{problem}</p>}
        <div className="wide cmp-form-actions">
          <button type="submit" className="cmp-btn primary" disabled={busy}>
            {busy ? "Saving…" : "Save details"}
          </button>
        </div>
      </form>
    </Sheet>
  );
}
