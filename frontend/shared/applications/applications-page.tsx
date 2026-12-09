"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Eye, FileSearch, RefreshCw } from "lucide-react";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { CrudActionButtons } from "@/components/foundation/crud-action-buttons";
import {
  ApplicationDetails,
  applicationStageLabels,
  formatApplicationDate,
  type Application,
} from "./application-details";
import { ApplicationFilters, emptyApplicationFilters, type ApplicationFilter } from "./application-filters";
import { ApplicationWorkflow } from "./application-workflow";
import "@/styles/employee-directory.css";
import "../styles/applications.css";
import { Toast } from "../feedback/toast";

type ApplicationsResponse = { items: Application[]; total: number; page: number; page_size: number };
type ListResult = { key: string; data: ApplicationsResponse | null; error: string };

const pageSize = 25;
const refreshInterval = 15_000;

/**
 * Video Editor applications. The Admin's page, and the same page for a manager or employee the
 * Admin gave Applications to in Access Control (owner request 2026-12-08): `apiBase` is their
 * API and `canDelete` is the Manage level. The server checks both again.
 */
export function ApplicationsPage({
  initialSearch = "",
  apiBase = "/api/company/applications",
  canDelete = true,
  opening,
}: {
  initialSearch?: string;
  apiBase?: string;
  canDelete?: boolean;
  opening?: { id: string; title: string; application_form: "standard" | "video_editor" };
}) {
  const [filters, setFilters] = useState(() => ({ ...emptyApplicationFilters, search: initialSearch }));
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<ListResult | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>();
  const [deleteTarget, setDeleteTarget] = useState<Application | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [notice, setNotice] = useState("");
  const deleteInProgress = useRef(false);
  const dialog = useRef<HTMLDivElement>(null);
  const deleteTrigger = useRef<HTMLElement | null>(null);
  const listTitle = useRef<HTMLElement>(null);

  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  if (opening) query.set("opening_id", opening.id);
  for (const [name, value] of Object.entries(filters)) {
    if (value.trim()) query.set(name, value.trim());
  }
  const salaryRangeInvalid = Boolean(
    filters.salary_min && filters.salary_max && Number(filters.salary_min) > Number(filters.salary_max),
  );
  const requestUrl = salaryRangeInvalid ? null : `${apiBase}?${query}`;
  const resultKey = `${revision}:${requestUrl}`;
  const current = result?.key === resultKey ? result : null;
  const data = current?.data;
  // The full application opens in the side sheet, like Tasks and Invoices (owner request 2026-12-02).
  const openId = expandedId ?? null;
  const openApplication = data?.items.find((item) => item.id === openId) ?? null;
  const start = data?.total ? (data.page - 1) * data.page_size + 1 : 0;
  const end = data ? Math.min(data.page * data.page_size, data.total) : 0;
  const hasFilters = Object.entries(filters).some(([key, value]) => key !== "sort" && value.trim());
  const showEditorFields = opening?.application_form !== "standard";

  useEffect(() => {
    if (!requestUrl) return;
    const url = requestUrl;
    const controller = new AbortController();
    let pending = false;

    async function load(background = false) {
      if (pending || controller.signal.aborted) return;
      pending = true;
      try {
        const response = await fetch(url, { cache: "no-store", signal: controller.signal });
        if ((response.status === 401 || response.status === 403) && !controller.signal.aborted) {
          const error =
            response.status === 401
              ? "Your session has ended. Please sign in again."
              : "Your account cannot view hiring applications.";
          setExpandedId(null);
          setResult({ key: resultKey, data: null, error });
          return;
        }
        if (!response.ok) {
          // 502-504 only happen while a new version starts (about a minute); the list retries itself.
          throw new Error(
            response.status >= 502 && response.status <= 504
              ? "Adverse is updating. The list comes back by itself in a minute."
              : "Please try again.",
          );
        }
        const data = (await response.json()) as ApplicationsResponse;
        if (!controller.signal.aborted) setResult({ key: resultKey, data, error: "" });
      } catch (reason) {
        if (!controller.signal.aborted) {
          const error = reason instanceof Error ? reason.message : "Please try again.";
          setResult((previous) =>
            background && previous?.key === resultKey && previous.data
              ? previous
              : { key: resultKey, data: null, error },
          );
        }
      } finally {
        pending = false;
      }
    }

    function refreshWhileVisible() {
      if (document.visibilityState === "visible") void load(true);
    }

    const timer = window.setTimeout(() => void load(), 250);
    const interval = window.setInterval(refreshWhileVisible, refreshInterval);
    document.addEventListener("visibilitychange", refreshWhileVisible);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      window.clearInterval(interval);
      document.removeEventListener("visibilitychange", refreshWhileVisible);
    };
  }, [requestUrl, resultKey]);

  useEffect(() => {
    if (deleteTarget) dialog.current?.querySelector<HTMLButtonElement>("footer button")?.focus();
  }, [deleteTarget]);

  function updateFilter(name: ApplicationFilter, value: string) {
    setFilters((previous) => ({ ...previous, [name]: value }));
    changePage(1);
  }

  function resetFilters() {
    setFilters(emptyApplicationFilters);
    changePage(1);
  }

  function changePage(next: number) {
    setExpandedId(undefined);
    setPage(next);
  }

  const refresh = () => setRevision((value) => value + 1);

  function showDeletion(application: Application) {
    deleteTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setDeleteError("");
    setNotice("");
    setDeleteTarget(application);
  }

  function cancelDeletion() {
    if (deleteInProgress.current) return;
    setDeleteTarget(null);
    window.requestAnimationFrame(() => deleteTrigger.current?.focus());
  }

  async function removeApplication() {
    if (!deleteTarget || deleteInProgress.current) return;
    deleteInProgress.current = true;
    setDeleting(true);
    try {
      const response = await fetch(`${apiBase}/${encodeURIComponent(deleteTarget.id)}`, {
        method: "DELETE",
        cache: "no-store",
      });
      if (response.status === 401) throw new Error("Your session has ended. Please sign in again.");
      if (response.status === 403) throw new Error("Your account cannot delete hiring applications.");
      if (!response.ok && response.status !== 404) throw new Error("Unable to delete the application. Try again.");
      if (data && data.page > 1 && data.items.length === 1 && data.items[0].id === deleteTarget.id) {
        changePage(data.page - 1);
      } else if (openId === deleteTarget.id) {
        setExpandedId(undefined);
      }
      refresh();
      setNotice(
        response.status === 404
          ? "This application has already been removed."
          : `Application from ${deleteTarget.name} deleted.`,
      );
      window.requestAnimationFrame(() => listTitle.current?.focus());
    } catch (reason) {
      setDeleteError(reason instanceof Error ? reason.message : "Unable to delete the application. Try again.");
      window.requestAnimationFrame(() => deleteTrigger.current?.focus());
    } finally {
      setDeleteTarget(null);
      setDeleting(false);
      deleteInProgress.current = false;
    }
  }

  return (
    <>
      <div inert={Boolean(deleteTarget)}>
        {openApplication ? (
          // One application opens as its own page with a Back button, like the app's other
          // detail pages (owner request 2026-12-03).
          <section
            className="employee-directory-shell application-page"
            aria-label={`Application from ${openApplication.name}`}
          >
            <div className="management-toolbar applications-toolbar">
              <button type="button" className="management-back" onClick={() => setExpandedId(null)}>
                <ArrowLeft aria-hidden="true" /> Back to applications
              </button>
              <div className="application-page-title">
                <span>
                  {openApplication.opening_title} · {openApplication.reference}
                </span>
                <strong>{openApplication.name}</strong>
              </div>
              {canDelete && (
                <CrudActionButtons
                  remove={{
                    label: `Delete application from ${openApplication.name}`,
                    onClick: () => showDeletion(openApplication),
                  }}
                />
              )}
            </div>
            <div className="application-page-body">
              <ApplicationWorkflow
                key={openApplication.id}
                application={openApplication}
                apiBase={apiBase}
                canManage={canDelete}
                canInvite={apiBase === "/api/company/applications"}
                onSaved={(saved) => {
                  setNotice(`Hiring stage updated to ${applicationStageLabels[saved.stage]}.`);
                  if (filters.stage && filters.stage !== saved.stage) {
                    if (data && data.items.length === 1 && page > 1) changePage(page - 1);
                    else setExpandedId(null);
                    refresh();
                    return;
                  }
                  setResult((previous) =>
                    previous?.key === resultKey && previous.data
                      ? {
                          ...previous,
                          data: {
                            ...previous.data,
                            items: previous.data.items.map((item) => (item.id === saved.id ? saved : item)),
                          },
                        }
                      : previous,
                  );
                }}
              />
              <ApplicationDetails application={openApplication} />
            </div>
          </section>
        ) : (
          <section
            className="employee-directory-shell"
            aria-label={opening ? `${opening.title} applications` : "Applications"}
          >
            <div className="management-toolbar applications-toolbar">
              <div>
                <strong ref={listTitle} tabIndex={-1}>
                  {opening ? opening.title : "All applications"}
                </strong>
                {data && (
                  <span role="status">
                    {data.total} {data.total === 1 ? "application" : "applications"}
                  </span>
                )}
              </div>
              <button type="button" className="management-back" onClick={refresh} disabled={!current}>
                <RefreshCw aria-hidden="true" /> Refresh
              </button>
            </div>
            {deleteError && (
              <div role="alert" className="management-form-message application-delete-message">
                {deleteError}
              </div>
            )}
            <Toast message={notice} onClose={() => setNotice("")} />
            <ApplicationFilters
              filters={filters}
              onChange={updateFilter}
              onReset={resetFilters}
              salaryRangeInvalid={salaryRangeInvalid}
              showEditorFields={showEditorFields}
            />
            {!salaryRangeInvalid && (
              <div aria-busy={!current}>
                {!current ? (
                  <div className="employee-directory-loading" role="status" aria-label="Loading applications">
                    {[0, 1, 2, 3].map((item) => (
                      <i key={item} />
                    ))}
                  </div>
                ) : current.error ? (
                  <div className="employee-directory-state">
                    <FileSearch aria-hidden="true" />
                    <strong>Unable to load applications</strong>
                    <p role="alert">{current.error}</p>
                    <button type="button" onClick={refresh}>
                      <RefreshCw aria-hidden="true" /> Retry
                    </button>
                  </div>
                ) : !data?.items.length ? (
                  <div className="employee-directory-state">
                    <FileSearch aria-hidden="true" />
                    <strong>
                      {data?.total
                        ? "This page is empty"
                        : hasFilters
                          ? "No matching applications"
                          : "No applications yet"}
                    </strong>
                    <p>
                      {data?.total
                        ? "Go to the first page to see applications."
                        : hasFilters
                          ? "Try another search or clear your filters."
                          : "New submissions will appear here automatically."}
                    </p>
                    {data?.total ? (
                      <button type="button" onClick={() => changePage(1)}>
                        <ArrowLeft aria-hidden="true" /> First page
                      </button>
                    ) : hasFilters ? (
                      <button type="button" onClick={resetFilters}>
                        Clear filters
                      </button>
                    ) : null}
                  </div>
                ) : (
                  <div
                    className={`employee-directory-table applications-table${showEditorFields ? "" : " careers-standard-applications"}`}
                    role="table"
                    aria-label="Submitted applications"
                  >
                    <div className="employee-directory-head" role="row">
                      {[
                        "Candidate",
                        "Town or village",
                        ...(showEditorFields ? ["Experience & availability", "Expected salary"] : []),
                        "Submitted (IST)",
                        "Action",
                      ].map((heading) => (
                        <span key={heading} role="columnheader">
                          {heading}
                        </span>
                      ))}
                    </div>
                    {data.items.map((application) => {
                      const isOpen = application.id === openId;
                      return (
                        <div key={application.id} className="application-result" role="rowgroup">
                          <article role="row">
                            <div className="employee-directory-identity" role="cell">
                              <b aria-hidden="true">{application.name.charAt(0).toUpperCase()}</b>
                              <span>
                                <strong title={application.name}>{application.name}</strong>
                                <small title={application.email}>{application.email}</small>
                                <small>{application.phone}</small>
                                <small className="application-stage-label">
                                  {applicationStageLabels[application.stage]}
                                </small>
                                {!opening && <small>{application.opening_title}</small>}
                              </span>
                            </div>
                            <span role="cell" data-label="Town or village">
                              {application.city}
                            </span>
                            {showEditorFields && (
                              <>
                                <span
                                  role="cell"
                                  data-label="Experience & availability"
                                  className="application-summary-pair"
                                >
                                  <span>
                                    {application.application_form === "video_editor" ? application.level : "—"}
                                  </span>
                                  {application.application_form === "video_editor" && (
                                    <small>{application.start}</small>
                                  )}
                                </span>
                                <span role="cell" data-label="Expected salary">
                                  {application.application_form === "video_editor" ? application.rate : "—"}
                                </span>
                              </>
                            )}
                            <span role="cell" data-label="Submitted (IST)" className="application-summary-pair">
                              <time dateTime={application.submitted_at}>
                                {formatApplicationDate(application.submitted_at)}
                              </time>
                              <small>{application.reference}</small>
                            </span>
                            <div role="cell" className="application-result-actions">
                              <button
                                type="button"
                                className="management-secondary-action application-details-toggle"
                                aria-expanded={isOpen}
                                aria-label={`View full application for ${application.name}`}
                                title="View application"
                                onClick={() => setExpandedId(application.id)}
                              >
                                <Eye aria-hidden="true" />
                              </button>
                              {canDelete && (
                                <CrudActionButtons
                                  remove={{
                                    label: `Delete application from ${application.name}`,
                                    onClick: () => showDeletion(application),
                                  }}
                                />
                              )}
                            </div>
                          </article>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            )}
            {data && data.items.length > 0 && (
              <footer>
                <span>
                  Showing {start}–{end} of {data.total}
                </span>
                <div>
                  <button type="button" disabled={data.page <= 1} onClick={() => changePage(data.page - 1)}>
                    <ArrowLeft aria-hidden="true" /> Previous
                  </button>
                  <button type="button" disabled={end >= data.total} onClick={() => changePage(data.page + 1)}>
                    Next <ArrowRight aria-hidden="true" />
                  </button>
                </div>
              </footer>
            )}
          </section>
        )}
      </div>
      <div
        ref={dialog}
        onKeyDown={(event) => {
          if (event.key === "Escape") cancelDeletion();
        }}
      >
        <ConfirmationDialog
          open={Boolean(deleteTarget)}
          title={`Delete application from ${deleteTarget?.name ?? "this candidate"}?`}
          description="This permanently removes the application and all its answers."
          confirmLabel="Delete application"
          tone="danger"
          loading={deleting}
          onCancel={cancelDeletion}
          onConfirm={() => void removeApplication()}
        />
      </div>
    </>
  );
}
