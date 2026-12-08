"use client";

/*
 * Reviews (owner decisions 2026-12-08): every video the team submits comes here straight away.
 * The client watches it and either approves it or asks for changes (text, where in the video,
 * a voice note, a screenshot). Asking for changes sends the video back to the team (Review);
 * they fix it and it comes back here as "Updated". No prices and no editor names are shown.
 * WhatsApp and mail links open this page with ?task=<id>.
 */

import { useCallback, useEffect, useState } from "react";
import { CheckCheck, ClipboardCheck, ExternalLink, RefreshCw, Undo2 } from "lucide-react";
import { DashLoading, Panel, PanelHead } from "@/components/dashboard/role-dashboard-ui";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { useLiveRefresh } from "@/lib/realtime";
import { ChangeRequestForm, ChangeRounds, api, errorText, type TaskChange } from "./changes-panel";
import "@/styles/client-portal.css";
import "@/styles/production.css";
import "@/styles/reviews.css";

type ReviewItem = {
  id: string;
  code: string;
  title: string;
  service_name: string;
  status: "SUBMITTED" | "REVIEW";
  submission_url: string | null;
  submitted_at: string | null;
  change_round: number;
  changes_open: boolean;
  changes: TaskChange[];
};
type ReviewList = { items: ReviewItem[] };

const BASE = "/api/client-portal/reviews";

function videoLink(url: string | null): string | null {
  const link = (url ?? "").trim();
  return /^https?:\/\//i.test(link) ? link : null;
}

function ReviewsHeader() {
  return (
    <header className="production-dash-header">
      <div>
        <h1>Reviews</h1>
        <p>Watch your finished videos, then approve them or tell us what to change</p>
      </div>
    </header>
  );
}

export function ReviewsPage() {
  const [data, setData] = useState<ReviewList | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [asking, setAsking] = useState<string | null>(null);
  const [approving, setApproving] = useState<ReviewItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [focus, setFocus] = useState<string | null>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      setData(await api<ReviewList>(BASE));
    } catch (requestError) {
      setError(errorText(requestError, "Unable to load your videos."));
    }
  }, []);

  useEffect(() => {
    const task = new URLSearchParams(window.location.search).get("task");
    const timer = window.setTimeout(() => {
      if (task) setFocus(task);
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // A new submission or a resubmission shows up without reloading.
  useLiveRefresh(["task."], () => void load());

  useEffect(() => {
    if (!focus || !data) return;
    document.getElementById(`review-${focus}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focus, data]);

  async function approve(item: ReviewItem) {
    setSaving(true);
    setError("");
    try {
      setData(await api<ReviewList>(`${BASE}/${item.id}/approve`, { method: "POST" }));
      setNotice(`Thank you! “${item.title}” is approved.`);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to approve the video."));
    } finally {
      setSaving(false);
      setApproving(null);
    }
  }

  if (!data) {
    return (
      <div className="dash-content production-dashboard client-reviews">
        <ReviewsHeader />
        {error ? (
          <div className="organization-state">
            <h3>{error}</h3>
            <button type="button" onClick={() => void load()}>
              Retry
            </button>
          </div>
        ) : (
          <DashLoading />
        )}
      </div>
    );
  }

  const waiting = data.items.filter((item) => item.status === "SUBMITTED");
  const changing = data.items.filter((item) => item.status === "REVIEW");

  return (
    <div className="dash-content production-dashboard client-reviews">
      <ReviewsHeader />
      {notice && (
        <div className="client-review-state" role="status">
          {notice}
        </div>
      )}
      {error && <div className="management-form-message">{error}</div>}

      <Panel>
        <PanelHead
          eyebrow="WAITING FOR YOU"
          title={waiting.length ? `${waiting.length} to review` : "Nothing to review"}
          aside={<ClipboardCheck aria-hidden="true" />}
        />
        {waiting.length === 0 ? (
          <p className="production-muted">When the team finishes a video, it appears here for you to check.</p>
        ) : (
          waiting.map((item) => {
            const link = videoLink(item.submission_url);
            return (
              <article
                key={item.id}
                id={`review-${item.id}`}
                className={`client-review${focus === item.id ? " focused" : ""}`}
              >
                <div className="client-review-head">
                  <div>
                    <h3>{item.title}</h3>
                    <p>
                      {item.service_name}
                      {item.change_round > 0 ? ` · Updated after round ${item.change_round}` : ""}
                    </p>
                  </div>
                  <em className="client-review-state">{item.change_round > 0 ? "Updated" : "Ready"}</em>
                </div>
                <div className="production-inline-actions">
                  {link ? (
                    <a className="production-upload" href={link} target="_blank" rel="noreferrer">
                      <ExternalLink /> Watch the video
                    </a>
                  ) : (
                    <span className="production-muted">The video link will be shared with you.</span>
                  )}
                  <button
                    type="button"
                    className="production-upload"
                    onClick={() => setAsking(asking === item.id ? null : item.id)}
                    disabled={saving}
                  >
                    <Undo2 /> Request changes
                  </button>
                  <button
                    type="button"
                    className="management-primary-action"
                    onClick={() => setApproving(item)}
                    disabled={saving}
                  >
                    {saving && approving?.id === item.id ? <RefreshCw className="spin" /> : <CheckCheck />}
                    Approve
                  </button>
                </div>
                {item.changes.length > 0 && (
                  <ChangeRounds changes={item.changes} fileBase={`${BASE}/${item.id}/changes`} />
                )}
                {asking === item.id && (
                  <ChangeRequestForm<ReviewList>
                    postUrl={`${BASE}/${item.id}/changes`}
                    onCancel={() => setAsking(null)}
                    onSaved={(next) => {
                      setData(next);
                      setAsking(null);
                      setNotice("Thank you! Your changes were sent to the team.");
                    }}
                  />
                )}
              </article>
            );
          })
        )}
      </Panel>

      {changing.length > 0 && (
        <Panel>
          <PanelHead eyebrow="BEING CHANGED" title={`${changing.length} with the team`} />
          {changing.map((item) => (
            <article
              key={item.id}
              id={`review-${item.id}`}
              className={`client-review${focus === item.id ? " focused" : ""}`}
            >
              <div className="client-review-head">
                <div>
                  <h3>{item.title}</h3>
                  <p>{item.service_name} · the team is making your changes</p>
                </div>
                <em className="client-review-state changing">Round {item.change_round || 1}</em>
              </div>
              <ChangeRounds changes={item.changes} fileBase={`${BASE}/${item.id}/changes`} />
              {asking === item.id ? (
                <ChangeRequestForm<ReviewList>
                  postUrl={`${BASE}/${item.id}/changes`}
                  submitLabel="Add to these changes"
                  onCancel={() => setAsking(null)}
                  onSaved={(next) => {
                    setData(next);
                    setAsking(null);
                    setNotice("Added. The team has been told.");
                  }}
                />
              ) : (
                <div className="production-inline-actions">
                  <button type="button" className="production-upload" onClick={() => setAsking(item.id)}>
                    <Undo2 /> Add more changes
                  </button>
                </div>
              )}
            </article>
          ))}
        </Panel>
      )}

      <ConfirmationDialog
        open={approving !== null}
        title="Approve this video?"
        description={approving ? `“${approving.title}” will be marked as approved and delivered.` : ""}
        confirmLabel="Approve"
        loading={saving}
        onCancel={() => setApproving(null)}
        onConfirm={() => {
          if (approving) void approve(approving);
        }}
      />
    </div>
  );
}
