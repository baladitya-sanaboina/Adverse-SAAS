"use client";

// Videos & changes (owner request 2026-12-11): every version of the video (V1, V2, ...) with the
// changes asked on it, and the one next step for this person (send the next version, approve, or
// ask for changes). The same panel in every status, for the Admin, managers and employees, so the
// task box no longer changes shape from one status to the next.

import { useEffect, useRef, useState } from "react";
import { Check, Play, RefreshCw, Save, Send, Undo2, Video } from "lucide-react";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { ChangeNote, ChangeRequestForm } from "./changes-panel";
import { api, errorText, formatDateTime } from "./client";
import { Panel } from "./production-ui";
import "../styles/video-versions.css";
import { checkSubmissionLink, SubmissionLinkField } from "./task-board-ui";
import type { TaskChange, TaskStatus, TaskSubmissionVersion } from "./types";

const WAITING_FOR_REVIEW: TaskStatus[] = ["SUBMITTED", "REVIEW"];
const CLOSED: TaskStatus[] = ["APPROVED", "COMPLETED", "CANCELLED"];

const isWebLink = (value: string | null | undefined) => /^https?:\/\//i.test((value ?? "").trim());

/** Versions oldest first, each with the notes asked on it. Notes from before versions were
 *  numbered belong to the latest version. */
export function versionTimeline(versions: TaskSubmissionVersion[], changes: TaskChange[]) {
  const sorted = [...versions].sort((a, b) => a.version - b.version);
  const latest = sorted.at(-1)?.version ?? 0;
  return sorted.map((item) => ({
    ...item,
    changes: changes.filter((change) => (change.submission_version || latest) === item.version),
  }));
}

/** "Watch V2" button: the same look for every version, the latest marked. */
export function WatchVersionButton({
  version,
  url,
  latest = false,
}: {
  version: number;
  url: string | null;
  latest?: boolean;
}) {
  if (!isWebLink(url)) return <span className="production-version-nolink">No link (N/A)</span>;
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

/** The Admin may approve over open changes (owner decision 2026-12-11): said before it happens. */
export function openChangesWarning(version: number | null | undefined): string {
  return `Changes asked on V${version ?? ""} are still open. They will close with this, without a new version. `;
}

type Approve = { endpoint: string; description: string; confirmLabel?: string };

export function VideoVersionsPanel<T>({
  status,
  versions,
  submissionVersion,
  changes,
  changesOpen,
  fileBase,
  draftUrl,
  draftEndpoint,
  sendEndpoint,
  changesUrl,
  approve,
  focusSend = false,
  onSaved,
}: {
  status: TaskStatus;
  versions: TaskSubmissionVersion[];
  submissionVersion: number;
  changes: TaskChange[];
  changesOpen: boolean;
  /** Base URL of the voice notes and screenshots. */
  fileBase: string;
  draftUrl?: string | null;
  /** Given when this person may save the link before sending it. */
  draftEndpoint?: string | null;
  /** The status endpoint, given when this person may send the next version. */
  sendEndpoint?: string | null;
  /** Given when this person may ask for changes. */
  changesUrl?: string | null;
  /** Given when this person may approve the latest version. */
  approve?: Approve | null;
  /** Opened from a drop on Submitted: the link box gets the focus. */
  focusSend?: boolean;
  onSaved: (result: T, message: string) => void;
}) {
  const timeline = versionTimeline(versions, changes);
  const latest = timeline.at(-1);
  const nextVersion = (latest?.version ?? 0) + 1;
  const closed = CLOSED.includes(status);
  const waiting = WAITING_FOR_REVIEW.includes(status) && !changesOpen && Boolean(latest);
  // The next version can be sent before the first submission and after changes were asked.
  const canSend = Boolean(sendEndpoint) && !closed && !waiting;
  const unversioned = versions.length === 0 ? changes : [];

  const [link, setLink] = useState<string>(draftUrl ?? "");
  const [linkProblem, setLinkProblem] = useState("");
  const [busy, setBusy] = useState<"" | "draft" | "send" | "approve">("");
  const [error, setError] = useState("");
  const [asking, setAsking] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const sendRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (focusSend) sendRef.current?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [focusSend]);

  async function saveDraft() {
    if (!draftEndpoint || busy) return;
    const value = link.trim();
    if (value && !isWebLink(value)) {
      setLinkProblem("Paste the full link, starting with https://.");
      return;
    }
    setBusy("draft");
    setError("");
    try {
      const result = await api<T>(draftEndpoint, {
        method: "PATCH",
        json: { url: value || null, expected_url: draftUrl ?? null, expected_submission_version: submissionVersion },
      });
      onSaved(result, value ? "Link saved. Send it when the video is ready." : "Saved link removed.");
    } catch (problem) {
      setError(errorText(problem, "Could not save the link."));
    } finally {
      setBusy("");
    }
  }

  async function send() {
    if (!sendEndpoint || busy) return;
    const problem = checkSubmissionLink(link);
    setLinkProblem(problem);
    if (problem) return;
    setBusy("send");
    setError("");
    try {
      const result = await api<T>(sendEndpoint, {
        method: "POST",
        json: {
          status: "SUBMITTED",
          note: "",
          expected_submission_version: submissionVersion,
          submission_url: link.trim(),
        },
      });
      onSaved(
        result,
        nextVersion > 1
          ? `V${nextVersion} sent. The client has been told the changes are done.`
          : "V1 sent. The client has been asked to review it.",
      );
    } catch (requestError) {
      setError(errorText(requestError, `Unable to send V${nextVersion}.`));
    } finally {
      setBusy("");
    }
  }

  async function approveLatest() {
    if (!approve || busy) return;
    setBusy("approve");
    setError("");
    try {
      const result = await api<T>(approve.endpoint, {
        method: "POST",
        json: { status: "APPROVED", note: "", expected_submission_version: submissionVersion },
      });
      setConfirming(false);
      onSaved(result, `V${latest?.version ?? ""} approved.`);
    } catch (requestError) {
      setConfirming(false);
      setError(errorText(requestError, "Unable to approve the video."));
    } finally {
      setBusy("");
    }
  }

  const title = closed
    ? status === "CANCELLED"
      ? "Cancelled"
      : latest
        ? `V${latest.version} approved`
        : "Closed"
    : !latest
      ? "No video yet"
      : changesOpen
        ? `Changes asked on V${latest.version}`
        : waiting
          ? `V${latest.version} waiting for review`
          : `V${latest.version}`;

  return (
    <Panel icon={<Video />} eyebrow="VIDEOS & CHANGES" title={title}>
      <div className="production-panel-body">
        {error && <div className="management-form-message">{error}</div>}
        {timeline.length === 0 && unversioned.length === 0 && !canSend && (
          <p className="production-muted">No video sent yet.</p>
        )}
        <ol className="production-versions">
          {timeline.map((item) => {
            const isLatest = item.version === latest?.version;
            return (
              <li key={item.version} className={isLatest ? "latest" : undefined}>
                <div className="production-version-head">
                  <strong>V{item.version}</strong>
                  <small>
                    Sent {formatDateTime(item.submitted_at)}
                    {item.approved_at ? ` · Approved ${formatDateTime(item.approved_at)}` : ""}
                  </small>
                  <WatchVersionButton version={item.version} url={item.url} latest={isLatest} />
                </div>
                {item.changes.length > 0 && (
                  <div className="production-version-changes">
                    <span>Changes on V{item.version}</span>
                    <ul className="production-list">
                      {item.changes.map((change) => (
                        <ChangeNote
                          key={change.id}
                          change={change}
                          fileBase={fileBase}
                          showDone
                          closedWithoutVersion={isLatest && closed}
                        />
                      ))}
                    </ul>
                  </div>
                )}
              </li>
            );
          })}
          {unversioned.length > 0 && (
            <li>
              <div className="production-version-changes">
                <span>Changes</span>
                <ul className="production-list">
                  {unversioned.map((change) => (
                    <ChangeNote key={change.id} change={change} fileBase={fileBase} showDone />
                  ))}
                </ul>
              </div>
            </li>
          )}
          {canSend && (
            <li className="next">
              <div className="production-version-head">
                <strong>V{nextVersion}</strong>
                <small>{changesOpen ? "Make the changes above, then send it." : "Not sent yet"}</small>
              </div>
              <div className="production-version-send" ref={sendRef}>
                <SubmissionLinkField
                  value={link}
                  autoFocus={focusSend}
                  problem={linkProblem}
                  onChange={(value) => {
                    setLink(value);
                    setLinkProblem("");
                  }}
                />
                <div className="production-inline-actions">
                  {draftEndpoint && (
                    <button
                      type="button"
                      className="production-upload"
                      disabled={Boolean(busy)}
                      onClick={() => void saveDraft()}
                    >
                      {busy === "draft" ? <RefreshCw className="spin" /> : <Save />}
                      Save link
                    </button>
                  )}
                  <button
                    type="button"
                    className="management-primary-action"
                    disabled={Boolean(busy)}
                    onClick={() => void send()}
                  >
                    {busy === "send" ? <RefreshCw className="spin" /> : <Send />}
                    {busy === "send" ? "Sending…" : `Send V${nextVersion}`}
                  </button>
                </div>
              </div>
            </li>
          )}
          {!canSend && changesOpen && latest && !closed && (
            <li className="next">
              <div className="production-version-head">
                <strong>V{nextVersion}</strong>
                <small>Waiting for the editor to send it</small>
              </div>
            </li>
          )}
        </ol>

        {latest && !closed && (approve || changesUrl) && (
          <div className="production-version-review">
            {asking && changesUrl ? (
              <ChangeRequestForm<T>
                postUrl={changesUrl}
                submissionVersion={submissionVersion}
                submitLabel="Send changes"
                onCancel={() => setAsking(false)}
                onSaved={(result) => {
                  setAsking(false);
                  onSaved(result, "Changes sent. The person doing the work has been told.");
                }}
              />
            ) : (
              <div className="production-inline-actions">
                {approve && WAITING_FOR_REVIEW.includes(status) && (
                  <button
                    type="button"
                    className={changesOpen ? "management-secondary-action" : "management-primary-action"}
                    disabled={Boolean(busy)}
                    onClick={() => setConfirming(true)}
                  >
                    <Check /> Approve V{latest.version}
                    {changesOpen ? " anyway" : ""}
                  </button>
                )}
                {changesUrl && (
                  <button type="button" className="management-secondary-action" onClick={() => setAsking(true)}>
                    <Undo2 /> {changesOpen ? `Add a change on V${latest.version}` : "Request changes"}
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
      {approve && (
        <ConfirmationDialog
          open={confirming}
          title={`Approve V${latest?.version ?? ""}?`}
          description={`${changesOpen ? openChangesWarning(latest?.version) : ""}${approve.description}`}
          confirmLabel={approve.confirmLabel ?? "Approve"}
          loading={busy === "approve"}
          onCancel={() => setConfirming(false)}
          onConfirm={() => void approveLatest()}
        />
      )}
    </Panel>
  );
}
