"use client";

import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, FileSearch, RefreshCw } from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { CrudActionButtons } from "@/components/foundation/crud-action-buttons";
import { ApplicationDetails, formatApplicationDate, type Application } from "./application-details";
import { ApplicationFilters, emptyApplicationFilters, type ApplicationFilter } from "./application-filters";
import "@/styles/employee-directory.css";
import "@/styles/applications.css";

type ApplicationsResponse = { items: Application[]; total: number; page: number; page_size: number };
type ListResult = { key: string; data: ApplicationsResponse | null; error: string };

const pageSize = 25;
const refreshInterval = 15_000;

export function ApplicationsPage() {
  const [filters, setFilters] = useState(emptyApplicationFilters);
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<ListResult | null>(null);
  const [selected, setSelected] = useState<Application | null>(null);

  const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
  for (const [name, value] of Object.entries(filters)) {
    if (value.trim()) query.set(name, value.trim());
  }
  const requestUrl = `/api/company/applications?${query}`;
  const resultKey = `${revision}:${requestUrl}`;
  const current = result?.key === resultKey ? result : null;
  const data = current?.data;
  const start = data?.total ? (data.page - 1) * data.page_size + 1 : 0;
  const end = data ? Math.min(data.page * data.page_size, data.total) : 0;
  const hasFilters = Object.entries(filters).some(([key, value]) => key !== "sort" && value.trim());

  useEffect(() => {
    const controller = new AbortController();
    let pending = false;

    async function load(background = false) {
      if (pending || controller.signal.aborted) return;
      pending = true;
      try {
        const response = await fetch(requestUrl, { cache: "no-store", signal: controller.signal });
        if ((response.status === 401 || response.status === 403) && !controller.signal.aborted) {
          const error =
            response.status === 401
              ? "Your session has ended. Please sign in again."
              : "Your account cannot view hiring applications.";
          setSelected(null);
          setResult({ key: resultKey, data: null, error });
          return;
        }
        if (!response.ok) {
          throw new Error("Please try again.");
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

  function updateFilter(name: ApplicationFilter, value: string) {
    setFilters((previous) => ({ ...previous, [name]: value }));
    setPage(1);
  }

  function resetFilters() {
    setFilters(emptyApplicationFilters);
    setPage(1);
  }

  function closeDetails() {
    setSelected(null);
    window.requestAnimationFrame(() => document.getElementById("application-search")?.focus());
  }

  const refresh = () => setRevision((value) => value + 1);

  return (
    <>
      <DashboardHero
        title=""
        highlight="Applications"
        description="Review candidates for the Video Editor position."
        compact
      />
      <div className="dash-content employee-directory-page">
        <section className="employee-directory-shell" aria-label="Video Editor applications">
          {selected ? (
            <ApplicationDetails application={selected} onBack={closeDetails} />
          ) : (
            <>
              <div className="management-toolbar applications-toolbar">
                <div>
                  <strong>Video Editor</strong>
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
              <ApplicationFilters filters={filters} onChange={updateFilter} onReset={resetFilters} />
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
                      <button type="button" onClick={() => setPage(1)}>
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
                    className="employee-directory-table applications-table"
                    role="table"
                    aria-label="Submitted applications"
                  >
                    <div className="employee-directory-head" role="row">
                      {[
                        "Candidate",
                        "Town or village",
                        "Experience",
                        "Expected salary",
                        "Submitted (IST)",
                        "Action",
                      ].map((heading) => (
                        <span key={heading} role="columnheader">
                          {heading}
                        </span>
                      ))}
                    </div>
                    {data.items.map((application) => (
                      <article key={application.id} role="row">
                        <div className="employee-directory-identity" role="cell">
                          <b aria-hidden="true">{application.name.charAt(0).toUpperCase()}</b>
                          <span>
                            <strong title={application.name}>{application.name}</strong>
                            <small title={application.email}>{application.email}</small>
                          </span>
                        </div>
                        <span role="cell" data-label="Town or village">
                          {application.city}
                        </span>
                        <span role="cell" data-label="Experience">
                          {application.level}
                        </span>
                        <span role="cell" data-label="Expected salary">
                          {application.rate}
                        </span>
                        <span role="cell" data-label="Submitted (IST)">
                          <time dateTime={application.submitted_at}>
                            {formatApplicationDate(application.submitted_at)}
                          </time>
                        </span>
                        <div role="cell" className="employee-directory-row-actions">
                          <CrudActionButtons
                            view={{
                              label: `View application from ${application.name}`,
                              onClick: () => setSelected(application),
                            }}
                          />
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </div>
              {data && data.items.length > 0 && (
                <footer>
                  <span>
                    Showing {start}–{end} of {data.total}
                  </span>
                  <div>
                    <button type="button" disabled={data.page <= 1} onClick={() => setPage(data.page - 1)}>
                      <ArrowLeft aria-hidden="true" /> Previous
                    </button>
                    <button type="button" disabled={end >= data.total} onClick={() => setPage(data.page + 1)}>
                      Next <ArrowRight aria-hidden="true" />
                    </button>
                  </div>
                </footer>
              )}
            </>
          )}
        </section>
      </div>
    </>
  );
}
