"use client";

/*
 * Expenses (owner request 2026-12-11): the Admin's own spending notebook. A cause, an amount, a
 * date and up to 5 bill photos or PDFs (10 MB each). Clear totals for the month, the year and
 * all time. Strictly apart from payments, earnings, budgets and invoices: nothing here reads or
 * changes them. A manager or employee sees it only when the Admin gives it in Access Control.
 */

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { CalendarRange, FileText, Plus, ReceiptText, RefreshCw, Search, Upload, Wallet, X } from "lucide-react";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { CrudActionButtons } from "@/components/foundation/crud-action-buttons";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { DashLoading, Tile } from "../dashboard/role-dashboard-ui";
import { Toast } from "../feedback/toast";
import { Field, TableSkeleton } from "../production/production-ui";
import { SheetHeader, TaskSheet } from "../production/task-board-ui";
import { api, errorText, fileSize, formatDate, formatMonth, money, today } from "../production/client";
import "../styles/organization.css";
import "../styles/management-surfaces.css";
import "../styles/production.css";
import "../styles/task-board.css";
import "../styles/expenses.css";

type Who = "ADMIN" | "STAFF";
type ExpenseImage = {
  id: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  is_image: boolean;
  created_at: string;
};
type Expense = {
  id: string;
  spent_on: string;
  cause: string;
  amount: string;
  currency: string;
  added_by: string;
  created_at: string;
  updated_at: string;
  images: ExpenseImage[];
};
type ExpenseList = {
  items: Expense[];
  shown_total: string;
  summary: {
    month: string;
    month_total: string;
    month_count: number;
    year_total: string;
    all_total: string;
    currency: string;
  };
  can_edit: boolean;
  max_images: number;
};

const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = "image/jpeg,image/png,image/webp,image/heic,image/heif,application/pdf,.heic,.heif";
const AMOUNT = /^\d{1,10}(\.\d{1,2})?$/;

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function monthLabel(month: string) {
  return formatMonth(`${month}-01`);
}

/** Thumbnails of the bills; each opens full size (a PDF opens in the browser's viewer). */
function Bills({ base, expense }: { base: string; expense: Expense }) {
  if (expense.images.length === 0) return <span className="expense-no-bills">—</span>;
  return (
    <div className="expense-bills">
      {expense.images.map((image) => {
        const url = `${base}/${expense.id}/images/${image.id}`;
        return (
          <a
            key={image.id}
            href={url}
            target="_blank"
            rel="noreferrer"
            title={`${image.file_name} · ${fileSize(image.size_bytes)}`}
            aria-label={`Open ${image.file_name}`}
          >
            {image.is_image && image.mime_type !== "image/heic" ? (
              // eslint-disable-next-line @next/next/no-img-element -- private file behind the API.
              <img src={url} alt="" loading="lazy" />
            ) : (
              <FileText aria-hidden="true" />
            )}
          </a>
        );
      })}
    </div>
  );
}

function ExpenseSheet({
  base,
  expense,
  maxImages,
  onClose,
  onSaved,
}: {
  base: string;
  expense: Expense | null;
  maxImages: number;
  onClose: () => void;
  onSaved: (message: string, keepOpen?: boolean) => void;
}) {
  const [spentOn, setSpentOn] = useState(expense?.spent_on ?? today());
  const [cause, setCause] = useState(expense?.cause ?? "");
  const [amount, setAmount] = useState(expense ? String(Number(expense.amount)) : "");
  const [files, setFiles] = useState<File[]>([]);
  const [images, setImages] = useState<ExpenseImage[]>(expense?.images ?? []);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [removing, setRemoving] = useState<ExpenseImage | null>(null);
  const [busy, setBusy] = useState(false);
  const room = maxImages - images.length - files.length;

  function pick(list: FileList | null) {
    const chosen = Array.from(list ?? []);
    const big = chosen.find((file) => file.size > MAX_BYTES);
    if (big) {
      setMessage(`${big.name} is larger than 10 MB.`);
      return;
    }
    if (chosen.length > room) {
      setMessage(`An expense can have at most ${maxImages} images.`);
      return;
    }
    setMessage("");
    setFiles((current) => [...current, ...chosen]);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const found: Record<string, string> = {};
    const text = cause.trim();
    const cleanAmount = amount.replace(/,/g, "").trim();
    if (!spentOn) found.spent_on = "Pick the date.";
    if (!text) found.cause = "Write what the money was spent on.";
    if (!AMOUNT.test(cleanAmount) || Number(cleanAmount) <= 0) found.amount = "Enter an amount above 0.";
    setErrors(found);
    if (Object.keys(found).length > 0) return;
    setSaving(true);
    setMessage("");
    try {
      if (!expense) {
        const form = new FormData();
        form.set("spent_on", spentOn);
        form.set("cause", text);
        form.set("amount", cleanAmount);
        for (const file of files) form.append("files", file);
        await api<Expense>(base, { method: "POST", body: form });
        onSaved("Expense added.");
        return;
      }
      await api<Expense>(`${base}/${expense.id}`, {
        method: "PATCH",
        json: { spent_on: spentOn, cause: text, amount: cleanAmount },
      });
      if (files.length > 0) {
        const form = new FormData();
        for (const file of files) form.append("files", file);
        await api<Expense>(`${base}/${expense.id}/images`, { method: "POST", body: form });
      }
      onSaved("Expense saved.");
    } catch (problem) {
      setMessage(errorText(problem, "Unable to save the expense."));
    } finally {
      setSaving(false);
    }
  }

  async function removeImage() {
    if (!expense || !removing) return;
    setBusy(true);
    try {
      const updated = await api<Expense>(`${base}/${expense.id}/images/${removing.id}`, { method: "DELETE" });
      setImages(updated.images);
      onSaved("Bill removed.", true);
    } catch (problem) {
      setMessage(errorText(problem, "Unable to remove the bill."));
    } finally {
      setBusy(false);
      setRemoving(null);
    }
  }

  return (
    <>
      <SheetHeader eyebrow="Expenses" title={expense ? "Edit expense" : "Add expense"} onClose={onClose} />
      <form className="management-form expense-form" onSubmit={(event) => void submit(event)} noValidate>
        <Field label="Date" error={errors.spent_on}>
          <LooplessDate
            value={spentOn}
            onValueChange={setSpentOn}
            ariaLabel="Expense date"
            max={today()}
            clearable={false}
          />
        </Field>
        <Field label="Amount" error={errors.amount}>
          <span className="management-input">
            <Wallet aria-hidden="true" />
            <input
              value={amount}
              onChange={(event) => setAmount(event.target.value)}
              inputMode="decimal"
              placeholder="0.00"
              aria-label="Amount"
              aria-invalid={Boolean(errors.amount)}
            />
          </span>
        </Field>
        <Field label="Cause" error={errors.cause} wide hint="What the money was spent on.">
          <span className="management-input">
            <textarea
              value={cause}
              onChange={(event) => setCause(event.target.value)}
              maxLength={300}
              placeholder="e.g. Studio lights repair"
              aria-label="Cause"
              aria-invalid={Boolean(errors.cause)}
            />
          </span>
        </Field>
        <div className="management-field wide">
          <span>Bills (optional)</span>
          {(images.length > 0 || files.length > 0) && (
            <div className="expense-files">
              {images.map((image) => (
                <div key={image.id} className="expense-file">
                  <a href={`${base}/${expense?.id}/images/${image.id}`} target="_blank" rel="noreferrer">
                    {image.file_name}
                  </a>
                  <small>{fileSize(image.size_bytes)}</small>
                  <button
                    type="button"
                    onClick={() => setRemoving(image)}
                    aria-label={`Remove ${image.file_name}`}
                    title="Remove"
                  >
                    <X aria-hidden="true" />
                  </button>
                </div>
              ))}
              {files.map((file, index) => (
                <div key={`${file.name}-${index}`} className="expense-file">
                  <span>{file.name}</span>
                  <small>{fileSize(file.size)} · new</small>
                  <button
                    type="button"
                    onClick={() => setFiles((current) => current.filter((_, at) => at !== index))}
                    aria-label={`Remove ${file.name}`}
                    title="Remove"
                  >
                    <X aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
          {room > 0 && (
            <label className={`production-upload expense-upload${saving ? " disabled" : ""}`}>
              <Upload aria-hidden="true" />
              Add bill photos or PDF
              <input
                type="file"
                multiple
                accept={ACCEPT}
                disabled={saving}
                onChange={(event) => {
                  pick(event.target.files);
                  event.target.value = "";
                }}
              />
            </label>
          )}
          <span className="production-hint">Up to {maxImages} files, 10 MB each. JPG, PNG, WEBP, HEIC or PDF.</span>
        </div>
        {message && <div className="management-form-message">{message}</div>}
        <div className="management-form-footer">
          <button type="button" className="management-secondary-action" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="management-primary-action" disabled={saving}>
            {saving && <RefreshCw className="spin" />}
            {saving ? "Saving…" : expense ? "Save changes" : "Add expense"}
          </button>
        </div>
      </form>
      <ConfirmationDialog
        open={Boolean(removing)}
        title="Remove this bill?"
        description={`${removing?.file_name ?? ""} will be deleted from this expense.`}
        confirmLabel="Remove bill"
        tone="danger"
        loading={busy}
        onCancel={() => setRemoving(null)}
        onConfirm={() => void removeImage()}
      />
    </>
  );
}

export function ExpensesPage({ who }: { who: Who }) {
  const base = who === "ADMIN" ? "/api/company/expenses" : "/api/workspace/expenses";
  const [month, setMonth] = useState("");
  const [search, setSearch] = useState("");
  const [data, setData] = useState<ExpenseList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [sheet, setSheet] = useState<{ expense: Expense | null } | null>(null);
  const [deleting, setDeleting] = useState<Expense | null>(null);
  const [busy, setBusy] = useState(false);
  const request = useRef(0);

  const load = useCallback(async () => {
    const current = ++request.current;
    setLoading(true);
    const params = new URLSearchParams();
    if (month) params.set("month", month);
    if (search.trim()) params.set("search", search.trim());
    const text = params.toString();
    try {
      const result = await api<ExpenseList>(text ? `${base}?${text}` : base);
      if (current !== request.current) return;
      setData(result);
      setError("");
    } catch (problem) {
      if (current === request.current) setError(errorText(problem, "Unable to load expenses."));
    } finally {
      if (current === request.current) setLoading(false);
    }
  }, [base, month, search]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), search ? 250 : 0);
    return () => window.clearTimeout(timer);
  }, [load, search]);

  async function remove() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api(`${base}/${deleting.id}`, { method: "DELETE" });
      setNotice("Expense deleted.");
      void load();
    } catch (problem) {
      setError(errorText(problem, "Unable to delete the expense."));
    } finally {
      setBusy(false);
      setDeleting(null);
    }
  }

  const summary = data?.summary;
  const currency = summary?.currency ?? "INR";
  const allMonths = month === "all";
  const listTitle = useMemo(() => {
    if (!data) return "Expenses";
    const scope = allMonths ? "All months" : monthLabel(data.summary.month);
    return `${scope} · ${plural(data.items.length, "expense")} · ${money(data.shown_total, currency)}`;
  }, [allMonths, currency, data]);

  return (
    <div className="dash-content production-dashboard expenses-page">
      <header className="production-dash-header">
        <div>
          <h1>Expenses</h1>
          <p>
            {who === "ADMIN" ? "Your own spending" : "The company's spending"} with bills. Not part of payments,
            earnings or invoices.
          </p>
        </div>
        {data?.can_edit && (
          <div className="production-dash-actions">
            <button type="button" className="management-primary-action" onClick={() => setSheet({ expense: null })}>
              <Plus aria-hidden="true" /> Add expense
            </button>
          </div>
        )}
      </header>
      <Toast message={notice} onClose={() => setNotice("")} />

      {!data && !error ? (
        <DashLoading />
      ) : (
        <>
          {summary && (
            <section className="company-dashboard-kpis expenses-kpis" aria-label="Expense totals">
              <Tile
                title={allMonths ? "This month" : monthLabel(summary.month)}
                value={money(summary.month_total, currency)}
                icon={<ReceiptText />}
              >
                {plural(summary.month_count, "expense")}
              </Tile>
              <Tile
                title={`Year ${summary.month.slice(0, 4)}`}
                value={money(summary.year_total, currency)}
                icon={<CalendarRange />}
              >
                January to December
              </Tile>
              <Tile title="All time" value={money(summary.all_total, currency)} icon={<Wallet />}>
                Every expense recorded
              </Tile>
            </section>
          )}

          <section className="organization-workspace production-workspace">
            <header className="management-toolbar">
              <div>
                <span>Expenses</span>
                <strong>{listTitle}</strong>
              </div>
            </header>
            <div className="organization-tools production-tools expenses-tools">
              <label>
                <Search aria-hidden="true" />
                <input
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  maxLength={100}
                  placeholder="Search cause"
                  aria-label="Search expenses by cause"
                />
              </label>
              <LooplessDate
                mode="month"
                value={allMonths ? "" : month || (summary?.month ?? "")}
                onValueChange={(value) => setMonth(value || "all")}
                ariaLabel="Expense month"
                placeholder="All months"
              />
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
            ) : !data || data.items.length === 0 ? (
              <div className="organization-state">
                <ReceiptText />
                <h3>{search ? "No expenses match" : "No expenses here"}</h3>
                <p>
                  {data?.can_edit
                    ? "Add what you spend with the bill photos, and the totals add up here."
                    : "Expenses the Admin adds show up here."}
                </p>
                {data?.can_edit && !search && (
                  <button type="button" onClick={() => setSheet({ expense: null })}>
                    <Plus /> Add expense
                  </button>
                )}
              </div>
            ) : (
              <div className="organization-table production-expenses" role="table">
                <div className="organization-table-head">
                  <span>Date</span>
                  <span>Cause</span>
                  <span>Bills</span>
                  <span className="production-money">Amount</span>
                  <span>{data.can_edit ? "Actions" : ""}</span>
                </div>
                {data.items.map((item) => (
                  <article key={item.id}>
                    <span>{formatDate(item.spent_on)}</span>
                    <div className="production-cell">
                      <strong>{item.cause}</strong>
                      {item.added_by && <small>Added by {item.added_by}</small>}
                    </div>
                    <div data-label="Bills">
                      <Bills base={base} expense={item} />
                    </div>
                    <span className="production-money" data-label="Amount">
                      {money(item.amount, item.currency)}
                    </span>
                    {data.can_edit ? (
                      <CrudActionButtons
                        edit={{ label: `Edit ${item.cause}`, onClick: () => setSheet({ expense: item }) }}
                        remove={{ label: `Delete ${item.cause}`, onClick: () => setDeleting(item) }}
                      />
                    ) : (
                      <span />
                    )}
                  </article>
                ))}
                <article className="production-total">
                  <span />
                  <div className="production-cell">
                    <strong>Total</strong>
                  </div>
                  <span />
                  <span className="production-money">{money(data.shown_total, currency)}</span>
                  <span />
                </article>
              </div>
            )}
          </section>
        </>
      )}

      {sheet && data && (
        <TaskSheet label={sheet.expense ? "Edit expense" : "Add expense"} onClose={() => setSheet(null)}>
          <ExpenseSheet
            key={sheet.expense?.id ?? "new"}
            base={base}
            expense={sheet.expense}
            maxImages={data.max_images}
            onClose={() => setSheet(null)}
            onSaved={(message, keepOpen) => {
              setNotice(message);
              if (!keepOpen) setSheet(null);
              void load();
            }}
          />
        </TaskSheet>
      )}
      <ConfirmationDialog
        open={Boolean(deleting)}
        title="Delete this expense?"
        description={
          deleting
            ? `${money(deleting.amount, deleting.currency)} for "${deleting.cause}" and its ${plural(
                deleting.images.length,
                "bill",
              )} will be deleted.`
            : ""
        }
        confirmLabel="Delete expense"
        tone="danger"
        loading={busy}
        onCancel={() => setDeleting(null)}
        onConfirm={() => void remove()}
      />
    </div>
  );
}
