"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, BriefcaseBusiness, FileSearch, Plus, RefreshCw } from "lucide-react";
import { DashboardHero } from "@/components/dashboard/dashboard-hero";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { CrudActionButtons } from "@/components/foundation/crud-action-buttons";
import { Toast } from "../feedback/toast";
import { ApplicationsPage } from "./applications-page";
import type { CareersQuery } from "./careers-query";
import { OpeningEditor, type Opening, type OpeningFields } from "./opening-editor";

const openingIdPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

type CareersProps = { query: CareersQuery; staff?: boolean; canDeleteApplications?: boolean };

export function CareersPage({ query, staff = false, canDeleteApplications = true }: CareersProps) {
  const router = useRouter();
  const openingId = typeof query.opening === "string" && openingIdPattern.test(query.opening) ? query.opening : "";
  const search = typeof query.search === "string" ? query.search.trim().slice(0, 160) : "";
  const applications = query.tab === "applications" || Boolean(search);
  const scope = staff ? "/api/workspace" : "/api/company";
  const endpoint = `${scope}/careers/openings`;
  const [openings, setOpenings] = useState<Opening[] | null>(null);
  const [revision, setRevision] = useState(0);
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [editor, setEditor] = useState<{ opening?: Opening } | null>(null);
  const [deleting, setDeleting] = useState<Opening | null>(null);
  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState("");
  const savingRef = useRef(false);
  const confirmation = useRef<HTMLDivElement>(null);
  const confirmationTrigger = useRef<HTMLElement>(null);
  const showOpenings = !applications || Boolean(openingId);
  const selected = openings?.find((opening) => opening.id === openingId);

  useEffect(() => {
    if (!showOpenings) return;
    const controller = new AbortController();
    let pending = false;

    async function refresh() {
      if (pending || controller.signal.aborted) return;
      pending = true;
      try {
        const response = await fetch(endpoint, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error(await responseDetail(response, "Unable to load openings."));
        const data = (await response.json()) as Opening[];
        if (!controller.signal.aborted) {
          setOpenings(data);
          setLoadError("");
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setLoadError(reason instanceof Error ? reason.message : "Unable to load openings.");
        }
      } finally {
        pending = false;
      }
    }

    function refreshVisible() {
      if (document.visibilityState === "visible") void refresh();
    }

    void refresh();
    const timer = window.setInterval(refreshVisible, 15_000);
    document.addEventListener("visibilitychange", refreshVisible);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refreshVisible);
    };
  }, [endpoint, revision, showOpenings]);

  useEffect(() => {
    if (deleting) confirmation.current?.querySelector<HTMLButtonElement>("footer button")?.focus();
  }, [deleting]);

  function openEditor(opening?: Opening) {
    setActionError("");
    setEditor({ opening });
  }

  async function saveOpening(fields: OpeningFields) {
    if (!editor || savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    setActionError("");
    const id = editor.opening?.id;
    try {
      const response = await fetch(id ? `${endpoint}/${id}` : endpoint, {
        method: id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(fields),
      });
      if (!response.ok) throw new Error(await responseDetail(response, "Unable to save the opening."));
      setEditor(null);
      setRevision((value) => value + 1);
      setNotice(id ? "Opening updated." : "Opening created.");
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Unable to save the opening.");
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  function requestDelete(opening: Opening) {
    setActionError("");
    confirmationTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setDeleting(opening);
  }

  function cancelDelete() {
    if (savingRef.current) return;
    setDeleting(null);
    window.requestAnimationFrame(() => confirmationTrigger.current?.focus());
  }

  async function deleteOpening() {
    if (!deleting || savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    try {
      const response = await fetch(`${endpoint}/${deleting.id}`, { method: "DELETE" });
      if (!response.ok && response.status !== 404) {
        throw new Error(await responseDetail(response, "Unable to delete the opening."));
      }
      setRevision((value) => value + 1);
      setNotice("Opening deleted.");
    } catch (reason) {
      setActionError(reason instanceof Error ? reason.message : "Unable to delete the opening.");
      window.requestAnimationFrame(() => confirmationTrigger.current?.focus());
    } finally {
      setDeleting(null);
      savingRef.current = false;
      setSaving(false);
    }
  }

  function showApplications(opening: Opening) {
    router.push(`/careers?opening=${opening.id}`);
  }

  return (
    <>
      <DashboardHero
        title=""
        highlight="Careers"
        description={
          staff ? "View job openings and review applications." : "Manage job openings and review applications."
        }
        compact
      />
      <div className="dash-content employee-directory-page" inert={Boolean(deleting)}>
        <Toast message={notice} onClose={() => setNotice("")} />
        {!editor && (
          <nav className="employee-directory-shell careers-nav" aria-label="Careers sections">
            <Link
              href="/careers"
              className={applications ? "management-secondary-action" : "management-primary-action"}
              aria-current={applications ? undefined : "page"}
            >
              <BriefcaseBusiness aria-hidden="true" /> Openings
            </Link>
            <Link
              href="/careers?tab=applications"
              className={applications ? "management-primary-action" : "management-secondary-action"}
              aria-current={applications ? "page" : undefined}
            >
              <FileSearch aria-hidden="true" /> Applications
            </Link>
          </nav>
        )}
        {editor ? (
          <div className="employee-directory-shell">
            <OpeningEditor
              opening={editor.opening}
              error={actionError}
              saving={saving}
              onCancel={() => setEditor(null)}
              onSave={saveOpening}
            />
          </div>
        ) : selected ? (
          <>
            <div className="employee-directory-shell careers-opening-back">
              <Link href="/careers" className="management-secondary-action">
                <ArrowLeft aria-hidden="true" /> Back to openings
              </Link>
            </div>
            <ApplicationsPage
              key={selected.id}
              opening={selected}
              apiBase={`${scope}/applications`}
              canDelete={canDeleteApplications}
            />
          </>
        ) : applications && !openingId ? (
          <ApplicationsPage
            key={search}
            initialSearch={search}
            apiBase={`${scope}/applications`}
            canDelete={canDeleteApplications}
          />
        ) : (
          <section className="employee-directory-shell" aria-label="Job openings">
            <div className="management-toolbar">
              <div>
                <strong>Job openings</strong>
                {openings && (
                  <span>
                    {openings.length} {openings.length === 1 ? "opening" : "openings"}
                  </span>
                )}
              </div>
              {!staff && (
                <button type="button" className="management-primary-action" onClick={() => openEditor()}>
                  <Plus aria-hidden="true" /> New opening
                </button>
              )}
            </div>
            {actionError && (
              <div className="management-form-message application-delete-message" role="alert">
                {actionError}
              </div>
            )}
            {loadError ? (
              <div className="employee-directory-state">
                <BriefcaseBusiness aria-hidden="true" />
                <p role="alert">{loadError}</p>
                <button type="button" onClick={() => setRevision((value) => value + 1)}>
                  <RefreshCw aria-hidden="true" /> Retry
                </button>
              </div>
            ) : !openings ? (
              <div className="employee-directory-loading" role="status" aria-label="Loading openings">
                {[0, 1, 2].map((item) => (
                  <i key={item} />
                ))}
              </div>
            ) : openingId ? (
              <div className="employee-directory-state">
                <BriefcaseBusiness aria-hidden="true" />
                <strong>Opening unavailable</strong>
                <Link href="/careers">Back to openings</Link>
              </div>
            ) : openings.length ? (
              <div className="employee-directory-table careers-openings-table" role="table" aria-label="Job openings">
                <div className="employee-directory-head" role="row">
                  {["Opening", "Location", "Positions", "Status", "Applications", "Actions"].map((label) => (
                    <span key={label} role="columnheader">
                      {label}
                    </span>
                  ))}
                </div>
                {openings.map((opening) => (
                  <article key={opening.id} role="row">
                    <div className="employee-directory-identity" role="cell">
                      <span>
                        <Link
                          className="careers-opening-title"
                          href={`/careers?opening=${opening.id}`}
                          title={opening.title}
                        >
                          {opening.title}
                        </Link>
                        <small>{opening.employment_type}</small>
                      </span>
                    </div>
                    <span role="cell" data-label="Location">
                      {opening.location}
                    </span>
                    <span role="cell" data-label="Positions">
                      {opening.positions}
                    </span>
                    <span role="cell" data-label="Status">
                      <em className={`employee-status ${opening.is_open ? "active" : "inactive"}`}>
                        {opening.is_open ? "Open" : "Closed"}
                      </em>
                    </span>
                    <span role="cell" data-label="Applications">
                      <Link
                        href={`/careers?opening=${opening.id}`}
                        aria-label={`View ${opening.application_count} applications for ${opening.title}`}
                      >
                        {opening.application_count}
                      </Link>
                    </span>
                    <div role="cell">
                      <CrudActionButtons
                        view={{
                          label: `View applications for ${opening.title}`,
                          onClick: () => showApplications(opening),
                        }}
                        edit={
                          staff ? undefined : { label: `Edit ${opening.title}`, onClick: () => openEditor(opening) }
                        }
                        remove={
                          staff
                            ? undefined
                            : { label: `Delete ${opening.title}`, onClick: () => requestDelete(opening) }
                        }
                      />
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <div className="employee-directory-state">
                <BriefcaseBusiness aria-hidden="true" />
                <strong>No job openings yet</strong>
              </div>
            )}
          </section>
        )}
      </div>
      <div
        ref={confirmation}
        onKeyDown={(event) => {
          if (event.key === "Escape") cancelDelete();
        }}
      >
        <ConfirmationDialog
          open={Boolean(deleting)}
          title={`Delete ${deleting?.title ?? "this opening"}?`}
          description="The opening will be removed from the website. Its applications will remain available under All applications."
          confirmLabel="Delete opening"
          tone="danger"
          loading={saving}
          onCancel={cancelDelete}
          onConfirm={() => void deleteOpening()}
        />
      </div>
    </>
  );
}

async function responseDetail(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null);
  return typeof body?.detail === "string" ? body.detail : fallback;
}
