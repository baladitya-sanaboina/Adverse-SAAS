"use client";

/*
 * Reviews (owner decisions 2026-12-08, layout 2026-12-11): every video the team submits comes
 * here straight away. The page opens on a short list in three tabs (To review, With the team,
 * Approved); opening one shows only that video: the latest version to watch, Approve or Request
 * changes (where in the video and what to change), and the earlier versions with the changes
 * asked on each. Approving closes the review. Mail and WhatsApp links (?task=<id>) open that
 * review directly. No prices and no editor names are shown. The list is cards under three count
 * tiles (owner 2026-12-11: the plain text list was hard to read, worst on a phone).
 */

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Check, ChevronRight, ExternalLink, Film, Play, Undo2 } from "lucide-react";
import { DashLoading, Panel, PanelHead } from "@/components/dashboard/role-dashboard-ui";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { useLiveRefresh } from "@/lib/realtime";
import { useMyAccess } from "@/lib/use-my-access";
import { ChangeNote, ChangeRequestForm, api, errorText, type TaskChange } from "./changes-panel";
import { DeliveryLink, WeeklyDeliveryPanel } from "./weekly-delivery-panel";
import "@/styles/client-portal.css";
import "@/styles/production.css";
import "@/styles/reviews.css";

type ReviewVersion = { version: number; url: string | null; submitted_at?: string | null; approved_at: string | null };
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
type Tab = "review" | "team" | "approved";

const BASE = "/api/client-portal/reviews";
const TABS: { key: Tab; label: string; empty: string }[] = [
  { key: "review", label: "To review", empty: "Nothing to review right now. New videos show up here." },
  { key: "team", label: "With the team", empty: "No videos are being changed right now." },
  { key: "approved", label: "Approved", empty: "No approved videos yet." },
];

const TONE: Record<Tab, string> = { review: "waiting", team: "changing", approved: "done" };
const CHIP: Record<Tab, string> = { review: "Waiting for you", team: "With the team", approved: "Approved" };

const isWebLink = (url: string | null | undefined) => /^https?:\/\//i.test((url ?? "").trim());

function tabOf(item: ReviewItem): Tab {
  if (item.status === "APPROVED" || item.status === "COMPLETED") return "approved";
  if (item.status === "REVIEW" || item.changes_open) return "team";
  return "review";
}

function shortDate(value: string | null | undefined): string {
  if (!value) return "";
  return new Date(value).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

/** Versions oldest first, each with the client's notes on it. */
function timeline(item: ReviewItem) {
  const versions = [...(item.submission_versions ?? [])].sort((a, b) => a.version - b.version);
  const latest = versions.at(-1)?.version ?? 0;
  return versions.map((version) => ({
    ...version,
    changes: item.changes.filter((change) => (change.submission_version || latest) === version.version),
  }));
}

function WatchButton({ version, url, latest = false }: { version: number; url: string | null; latest?: boolean }) {
  if (!isWebLink(url)) return <span className="production-version-nolink">No video link</span>;
  return (
    <a
      className={latest ? "management-primary-action" : "management-secondary-action"}
      href={url ?? undefined}
      target="_blank"
      rel="noreferrer"
    >
      <Play aria-hidden="true" /> Watch V{version}
      {latest ? " · Latest" : ""}
    </a>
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

/** One card in the list: what it is, which version, and what is waiting. */
function ReviewCard({ item, onOpen }: { item: ReviewItem; onOpen: () => void }) {
  const tab = tabOf(item);
  const line =
    tab === "review"
      ? item.change_round > 0
        ? "Your changes are done. Please check."
        : "New video ready. Please check."
      : tab === "team"
        ? "The team is making your changes."
        : "Approved. This review is closed.";
  return (
    <button type="button" className="client-review-card" onClick={onOpen}>
      <span className="client-review-card-top">
        <span className="client-review-icon" aria-hidden="true">
          <Film />
        </span>
        <small>{item.service_name}</small>
        {item.submission_version ? <b className="client-review-version">V{item.submission_version}</b> : null}
      </span>
      <strong className="client-review-card-title">{item.title}</strong>
      <span className="client-review-card-line">{line}</span>
      <em className={`client-review-chip ${TONE[tab]}`}>{CHIP[tab]}</em>
      <span className="client-review-card-foot">
        {item.submitted_at && <small>Sent {shortDate(item.submitted_at)}</small>}
        <span className="client-review-open">
          {tab === "review" ? "Watch and review" : "Open"} <ChevronRight aria-hidden="true" />
        </span>
      </span>
    </button>
  );
}

function ReviewDetail({
  item,
  saving,
  canEditPublishing,
  onBack,
  onApprove,
  onChanged,
}: {
  item: ReviewItem;
  saving: boolean;
  canEditPublishing: boolean;
  onBack: () => void;
  onApprove: () => void;
  onChanged: (next: ReviewList, message: string) => void;
}) {
  const [asking, setAsking] = useState(false);
  const tab = tabOf(item);
  const versions = timeline(item);
  const latest = versions.at(-1);
  const earlier = versions.slice(0, -1);
  const latestUrl = latest?.url ?? item.submission_url;
  const state = tab === "review" ? "Waiting for you" : tab === "team" ? "With the team" : "Approved · Closed";
  const nextStep =
    tab === "review"
      ? `${latest ? `V${latest.version}` : "Your video"} is ready. Watch it, then approve it or tell us what to change.`
      : tab === "team"
        ? `The team is making your changes. You will get a mail when V${(latest?.version ?? 0) + 1} is ready.`
        : `Approved${latest?.approved_at ? ` on ${shortDate(latest.approved_at)}` : ""}. This review is closed.`;

  return (
    <>
      <div className="production-inline-actions">
        <button type="button" className="production-upload" onClick={onBack}>
          <ArrowLeft aria-hidden="true" /> Back to reviews
        </button>
      </div>
      <Panel>
        <div className="production-dash-panel-body">
          <div className="client-review-head">
            <div>
              <h3>{item.title}</h3>
              <p>{item.service_name}</p>
            </div>
            <em className={`client-review-chip ${TONE[tab]}`}>{state}</em>
          </div>
          <p className="client-review-next">{nextStep}</p>

          {latest && (
            <div className="client-review-latest">
              <WatchButton version={latest.version} url={latestUrl} latest />
            </div>
          )}

          {tab !== "approved" && (
            <div className="client-review-actions">
              {asking ? (
                <ChangeRequestForm<ReviewList>
                  postUrl={`${BASE}/${item.id}/changes`}
                  submissionVersion={item.submission_version ?? 0}
                  submitLabel={tab === "team" ? "Add to these changes" : "Send changes"}
                  onCancel={() => setAsking(false)}
                  onSaved={(next) => {
                    setAsking(false);
                    onChanged(next, "Thank you! Your changes were sent to the team.");
                  }}
                />
              ) : (
                <div className="production-inline-actions">
                  {tab === "review" && item.can_approve && (
                    <button type="button" className="management-primary-action" onClick={onApprove} disabled={saving}>
                      <Check /> Approve{latest ? ` V${latest.version}` : ""}
                    </button>
                  )}
                  <button
                    type="button"
                    className="management-secondary-action"
                    onClick={() => setAsking(true)}
                    disabled={saving}
                  >
                    <Undo2 /> {tab === "team" ? "Add more changes" : "Request changes"}
                  </button>
                </div>
              )}
            </div>
          )}

          {tab === "approved" && (
            <div className="production-inline-actions">
              <DeliveryLink href={item.handoff?.thumbnail_url}>Thumbnail</DeliveryLink>
              <DeliveryLink href={item.handoff?.instagram_post_url}>Instagram post</DeliveryLink>
              <DeliveryLink href={item.handoff?.youtube_post_url}>YouTube post</DeliveryLink>
              {item.handoff && canEditPublishing && (
                <Link href={`/calendar?entry=${item.handoff.entry_id}`} className="production-upload">
                  <ExternalLink /> Publishing details
                </Link>
              )}
            </div>
          )}
          {tab === "approved" && item.handoff?.caption && (
            <p className="client-review-caption">{item.handoff.caption}</p>
          )}

          {latest && latest.changes.length > 0 && (
            <div className="production-version-changes">
              <span>Your changes on V{latest.version}</span>
              <ul className="production-list">
                {latest.changes.map((change) => (
                  <ChangeNote
                    key={change.id}
                    change={change}
                    fileBase={`${BASE}/${item.id}/changes`}
                    showDone
                    closedWithoutVersion={tab === "approved"}
                  />
                ))}
              </ul>
            </div>
          )}
        </div>
      </Panel>

      {earlier.length > 0 && (
        <Panel>
          <PanelHead
            eyebrow="EARLIER VERSIONS"
            title={`${earlier.length} earlier version${earlier.length > 1 ? "s" : ""}`}
          />
          <div className="production-dash-panel-body">
            <ol className="production-versions">
              {[...earlier].reverse().map((version) => (
                <li key={version.version}>
                  <div className="production-version-head">
                    <strong>V{version.version}</strong>
                    <small>{version.submitted_at ? `Sent ${shortDate(version.submitted_at)}` : ""}</small>
                    <WatchButton version={version.version} url={version.url} />
                  </div>
                  {version.changes.length > 0 && (
                    <div className="production-version-changes">
                      <span>Your changes on V{version.version}</span>
                      <ul className="production-list">
                        {version.changes.map((change) => (
                          <ChangeNote
                            key={change.id}
                            change={change}
                            fileBase={`${BASE}/${item.id}/changes`}
                            showDone
                          />
                        ))}
                      </ul>
                    </div>
                  )}
                </li>
              ))}
            </ol>
          </div>
        </Panel>
      )}
    </>
  );
}

export function ReviewsPage() {
  const access = useMyAccess();
  const canEditPublishing =
    access["feature.content_calendar"] === "CREATE" || access["feature.content_calendar"] === "EDIT";
  const [data, setData] = useState<ReviewList | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState<Tab>("review");
  const [openId, setOpenId] = useState<string | null>(null);
  const [approving, setApproving] = useState(false);
  const [saving, setSaving] = useState(false);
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

  // A mail or WhatsApp link (?task=<id>) opens that review straight away.
  useEffect(() => {
    const task = new URLSearchParams(window.location.search).get("task");
    const timer = window.setTimeout(() => {
      if (task) setOpenId(task);
      void load();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // A new submission or a resubmission shows up without reloading.
  useLiveRefresh(["task.", "calendar."], () => void load());

  function open(id: string | null) {
    setOpenId(id);
    setNotice("");
    setError("");
    window.history.replaceState(null, "", id ? `/reviews?task=${id}` : "/reviews");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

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
      setNotice(`Thank you! “${item.title}” is approved. This review is now closed.`);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to approve the video."));
    } finally {
      setSaving(false);
      setApproving(false);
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

  const opened = openId ? data.items.find((item) => item.id === openId) : null;
  const counts = Object.fromEntries(
    TABS.map(({ key }) => [key, data.items.filter((item) => tabOf(item) === key).length]),
  ) as Record<Tab, number>;
  const shown = data.items.filter((item) => tabOf(item) === tab);
  const current = TABS.find((item) => item.key === tab) ?? TABS[0];

  return (
    <div className="dash-content production-dashboard client-reviews">
      <ReviewsHeader />
      {notice && (
        <div className="client-review-state" role="status">
          {notice}
        </div>
      )}
      {error && <div className="management-form-message">{error}</div>}

      {openId ? (
        opened ? (
          <ReviewDetail
            key={`${opened.id}:${opened.submission_version ?? 0}:${opened.status}`}
            item={opened}
            saving={saving}
            canEditPublishing={canEditPublishing}
            onBack={() => {
              setTab(tabOf(opened));
              open(null);
            }}
            onApprove={() => setApproving(true)}
            onChanged={(next, message) => {
              applyReviewUpdate(next);
              setNotice(message);
            }}
          />
        ) : (
          <Panel>
            <div className="production-dash-panel-body">
              <p className="production-muted">This video is no longer in your reviews.</p>
              <div className="production-inline-actions">
                <button type="button" className="production-upload" onClick={() => open(null)}>
                  <ArrowLeft aria-hidden="true" /> Back to reviews
                </button>
              </div>
            </div>
          </Panel>
        )
      ) : (
        <>
          <nav className="client-review-tabs" aria-label="Reviews">
            {TABS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={`${TONE[item.key]}${tab === item.key ? " active" : ""}`}
                aria-pressed={tab === item.key}
                onClick={() => setTab(item.key)}
              >
                <strong>{counts[item.key]}</strong>
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
          {shown.length === 0 ? (
            <Panel>
              <div className="production-dash-panel-body">
                <p className="production-muted">{current.empty}</p>
              </div>
            </Panel>
          ) : (
            <div className="client-review-list">
              {shown.map((item) => (
                <ReviewCard key={item.id} item={item} onOpen={() => open(item.id)} />
              ))}
            </div>
          )}
          {tab === "approved" && <WeeklyDeliveryPanel />}
        </>
      )}

      <ConfirmationDialog
        open={approving && Boolean(opened?.can_approve)}
        title="Approve this video?"
        description={
          opened
            ? `“${opened.title}”${opened.submission_version ? ` V${opened.submission_version}` : ""} will be approved and this review will close.`
            : ""
        }
        confirmLabel="Approve"
        loading={saving}
        onCancel={() => setApproving(false)}
        onConfirm={() => {
          if (opened) void approve(opened);
        }}
      />
    </div>
  );
}
