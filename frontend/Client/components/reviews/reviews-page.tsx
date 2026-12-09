"use client";

/*
 * Reviews (owner decisions 2026-12-08): every video the team submits comes here straight away.
 * The client watches it and either approves it or asks for changes (text, where in the video,
 * a voice note, a screenshot). Asking for changes sends the video back to the team (Review);
 * they fix it and it comes back here as "Updated". No prices and no editor names are shown.
 * WhatsApp and mail links open this page with ?task=<id>.
 */

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCheck, ClipboardCheck, ExternalLink, RefreshCw, Undo2 } from "lucide-react";
import { DashLoading, Panel, PanelHead } from "@/components/dashboard/role-dashboard-ui";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { useLiveRefresh } from "@/lib/realtime";
import { useMyAccess } from "@/lib/use-my-access";
import { ChangeRequestForm, ChangeRounds, api, errorText, type TaskChange } from "./changes-panel";
import { DeliveryLink, WeeklyDeliveryPanel } from "./weekly-delivery-panel";
import "@/styles/client-portal.css";
import "@/styles/production.css";
import "@/styles/reviews.css";

type ReviewVersion = { version: number; url: string | null; approved_at: string | null };
type ReviewItem = {
  id: string;
  code: string;
  title: string;
  service_name: string;
  status: "SUBMITTED" | "REVIEW" | "APPROVED" | "COMPLETED";
  submission_url: string | null;
  submission_version?: number;
  submission_versions?: ReviewVersion[];
  submitted_at: string | null;
  change_round: number;
  changes_open: boolean;
  can_approve: boolean;
  changes: TaskChange[];
  handoff?: {
    entry_id: string;
    caption: string;
    thumbnail_url: string;
    instagram_post_url: string;
    youtube_post_url: string;
  } | null;
};
type ReviewList = { items: ReviewItem[] };

const BASE = "/api/client-portal/reviews";

function videoLink(url: string | null): string | null {
  const link = (url ?? "").trim();
  return /^https?:\/\//i.test(link) ? link : null;
}

function ReviewVersions({ item }: { item: ReviewItem }) {
  if (!item.submission_versions?.length) return null;
  return (
    <details className="client-review-versions">
      <summary>Version history</summary>
      <ul className="production-list">
        {item.submission_versions.map((version) => (
          <li key={version.version}>
            <div>
              <strong>
                V{version.version}
                {version.approved_at ? " · Approved" : ""}
              </strong>
              {videoLink(version.url) ? (
                <DeliveryLink href={version.url}>{`Watch V${version.version}`}</DeliveryLink>
              ) : (
                <p className="production-muted">No video link</p>
              )}
            </div>
          </li>
        ))}
      </ul>
    </details>
  );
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
  const access = useMyAccess();
  const canEditPublishing =
    access["feature.content_calendar"] === "CREATE" || access["feature.content_calendar"] === "EDIT";
  const [data, setData] = useState<ReviewList | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [asking, setAsking] = useState<{ id: string; version: number } | null>(null);
  const [approving, setApproving] = useState<ReviewItem | null>(null);
  const [saving, setSaving] = useState(false);
  const [focus, setFocus] = useState<string | null>(null);
  const loadRequest = useRef(0);

  const load = useCallback(async () => {
    const request = ++loadRequest.current;
    setError("");
    try {
      const next = await api<ReviewList>(BASE);
      if (request === loadRequest.current) setData(next);
    } catch (requestError) {
      if (request === loadRequest.current) setError(errorText(requestError, "Unable to load your videos."));
    }
  }, []);

  function applyReviewUpdate(next: ReviewList) {
    loadRequest.current += 1;
    setData(next);
  }

  useEffect(() => {
    const task = new URLSearchParams(window.location.search).get("task");
    const timer = window.setTimeout(() => {
      if (task) setFocus(task);
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // A new submission or a resubmission shows up without reloading.
  useLiveRefresh(["task.", "calendar."], () => void load());

  useEffect(() => {
    if (!focus || !data) return;
    document.getElementById(`review-${focus}`)?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [focus, data]);

  async function approve(item: ReviewItem) {
    setSaving(true);
    setError("");
    try {
      applyReviewUpdate(
        await api<ReviewList>(`${BASE}/${item.id}/approve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ expected_submission_version: item.submission_version ?? 0 }),
        }),
      );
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

  const waiting = data.items.filter((item) => item.status === "SUBMITTED" && !item.changes_open);
  const changing = data.items.filter((item) => item.status === "REVIEW" || item.changes_open);
  const approved = data.items.filter(
    (item) => !item.changes_open && (item.status === "APPROVED" || item.status === "COMPLETED"),
  );
  const approval =
    approving &&
    waiting.find(
      (item) =>
        item.can_approve && item.id === approving.id && item.submission_version === approving.submission_version,
    );
  const startChanges = (item: ReviewItem) => setAsking({ id: item.id, version: item.submission_version ?? 0 });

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
                      {item.submission_version ? ` · V${item.submission_version}` : ""}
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
                    <span className="production-muted">
                      {item.submission_url === "N/A" ? "No video link (N/A)" : "Waiting for a video link."}
                    </span>
                  )}
                  <button
                    type="button"
                    className="production-upload"
                    onClick={() => (asking?.id === item.id ? setAsking(null) : startChanges(item))}
                    disabled={saving}
                  >
                    <Undo2 /> Request changes
                  </button>
                  {item.can_approve && (
                    <button
                      type="button"
                      className="management-primary-action"
                      onClick={() => setApproving(item)}
                      disabled={saving}
                    >
                      {saving && approval?.id === item.id ? <RefreshCw className="spin" /> : <CheckCheck />}
                      Approve
                    </button>
                  )}
                </div>
                <ReviewVersions item={item} />
                {item.changes.length > 0 && (
                  <ChangeRounds changes={item.changes} fileBase={`${BASE}/${item.id}/changes`} />
                )}
                {asking?.id === item.id && (
                  <ChangeRequestForm<ReviewList>
                    postUrl={`${BASE}/${item.id}/changes`}
                    submissionVersion={asking.version}
                    onCancel={() => setAsking(null)}
                    onSaved={(next) => {
                      applyReviewUpdate(next);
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
              <ReviewVersions item={item} />
              <ChangeRounds changes={item.changes} fileBase={`${BASE}/${item.id}/changes`} />
              {asking?.id === item.id ? (
                <ChangeRequestForm<ReviewList>
                  postUrl={`${BASE}/${item.id}/changes`}
                  submissionVersion={asking.version}
                  submitLabel="Add to these changes"
                  onCancel={() => setAsking(null)}
                  onSaved={(next) => {
                    applyReviewUpdate(next);
                    setAsking(null);
                    setNotice("Added. The team has been told.");
                  }}
                />
              ) : (
                <div className="production-inline-actions">
                  <button type="button" className="production-upload" onClick={() => startChanges(item)}>
                    <Undo2 /> Add more changes
                  </button>
                </div>
              )}
            </article>
          ))}
        </Panel>
      )}

      <WeeklyDeliveryPanel />

      {approved.length > 0 && (
        <Panel>
          <PanelHead eyebrow="FINAL VIDEOS" title="Recently approved" />
          {approved.map((item) => (
            <article key={item.id} id={`review-${item.id}`} className="client-review">
              <div className="client-review-head">
                <div>
                  <h3>{item.title}</h3>
                  <p>
                    {item.service_name}
                    {item.submission_version ? ` · V${item.submission_version}` : ""}
                  </p>
                </div>
                <em className="client-review-state">Approved</em>
              </div>
              <div className="production-inline-actions">
                <DeliveryLink href={item.submission_url}>Final video</DeliveryLink>
                <DeliveryLink href={item.handoff?.thumbnail_url}>Thumbnail</DeliveryLink>
                <DeliveryLink href={item.handoff?.instagram_post_url}>Instagram post</DeliveryLink>
                <DeliveryLink href={item.handoff?.youtube_post_url}>YouTube post</DeliveryLink>
                {item.handoff && canEditPublishing && (
                  <Link href={`/calendar?entry=${item.handoff.entry_id}`} className="production-upload">
                    <ExternalLink /> Publishing details
                  </Link>
                )}
              </div>
              {item.handoff?.caption && <p className="client-review-caption">{item.handoff.caption}</p>}
              <ReviewVersions item={item} />
              {item.changes.length > 0 && (
                <ChangeRounds changes={item.changes} fileBase={`${BASE}/${item.id}/changes`} />
              )}
            </article>
          ))}
        </Panel>
      )}

      <ConfirmationDialog
        open={Boolean(approval)}
        title="Approve this video?"
        description={
          approval
            ? `“${approval.title}”${approval.submission_version ? ` V${approval.submission_version}` : ""} will be marked as approved and delivered.`
            : ""
        }
        confirmLabel="Approve"
        loading={saving}
        onCancel={() => setApproving(null)}
        onConfirm={() => {
          if (approval) void approve(approval);
        }}
      />
    </div>
  );
}
