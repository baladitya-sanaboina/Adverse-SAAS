// Copy of frontend/shared/production/changes-panel.tsx without its staff Panel (the Client app
// has no shared alias). Keep in sync.
"use client";

// Changes asked on submitted work (owner request 2026-12-08): the rounds of notes on a task
// (text, where in the video, voice note, screenshot) and the form to ask for changes. Used on
// the Admin's and the team's task pages and on the client's Reviews page.

import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Clock, ImagePlus, Mic, RefreshCw, Send, Square, Trash2, Undo2 } from "lucide-react";
import type { ReactNode } from "react";

export type TaskChange = {
  id: string;
  round: number;
  submission_version?: number | null;
  requested_by_name: string;
  requested_by_role: "CLIENT" | "ADMIN" | "MANAGER";
  body: string;
  video_timestamp: string | null;
  has_voice: boolean;
  voice_expires_at?: string | null;
  voice_seconds: number | null;
  voice_transcript: string | null;
  has_image: boolean;
  image_name: string | null;
  created_at: string;
  resolved_at: string | null;
};

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="management-field">
      <span>{label}</span>
      {children}
      {hint ? <span className="production-hint">{hint}</span> : null}
    </label>
  );
}

export async function api<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { cache: "no-store", ...init });
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = (data as { detail?: unknown } | null)?.detail;
    throw new Error(typeof detail === "string" ? detail : "Something went wrong. Please try again.");
  }
  return data as T;
}

export function errorText(error: unknown, fallback: string): string {
  return error instanceof Error && error.message ? error.message : fallback;
}

function formatDateTime(value: string): string {
  return new Date(value).toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

const ROLE_TEXT: Record<TaskChange["requested_by_role"], string> = {
  CLIENT: "Client",
  ADMIN: "Admin",
  MANAGER: "Team",
};
const MAX_SECONDS = 300;

/** The rounds of notes, oldest first, each round under its own heading. */
export function ChangeRounds({ changes, fileBase }: { changes: TaskChange[]; fileBase: string }) {
  if (changes.length === 0) return <p className="production-muted">No changes asked yet.</p>;
  const rounds = [...new Set(changes.map((change) => change.round))];
  return (
    <div className="production-change-rounds">
      {rounds.map((round) => {
        const notes = changes.filter((change) => change.round === round);
        const done = notes.every((change) => change.resolved_at);
        return (
          <div key={round} className="production-change-round">
            <h3>
              Round {round}
              <em className={done ? "active" : "overdue"}>{done ? "Done" : "Open"}</em>
            </h3>
            <ul className="production-list">
              {notes.map((change) => (
                <li key={change.id}>
                  <div>
                    <strong>
                      {change.requested_by_name} · {ROLE_TEXT[change.requested_by_role]}
                      {change.submission_version ? ` · V${change.submission_version}` : ""}
                    </strong>
                    {change.video_timestamp && (
                      <small className="production-change-stamp">
                        <Clock aria-hidden="true" /> At {change.video_timestamp}
                      </small>
                    )}
                    {change.body && <p>{change.body}</p>}
                    {change.has_voice && (
                      <audio controls preload="none" src={`${fileBase}/${change.id}/voice`}>
                        <a href={`${fileBase}/${change.id}/voice`}>Download the voice note</a>
                      </audio>
                    )}
                    {!change.has_voice && change.voice_expires_at && <small>Voice note expired after 7 days</small>}
                    {change.voice_transcript && <p className="production-muted">“{change.voice_transcript}”</p>}
                    {change.has_image && (
                      <a href={`${fileBase}/${change.id}/image`} target="_blank" rel="noreferrer">
                        {/* eslint-disable-next-line @next/next/no-img-element -- private file behind the app's own API */}
                        <img
                          className="production-change-image"
                          src={`${fileBase}/${change.id}/image`}
                          alt={change.image_name ?? "Screenshot"}
                        />
                      </a>
                    )}
                    <small>{formatDateTime(change.created_at)}</small>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </div>
  );
}

function pickMime(): string {
  const options = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  if (typeof MediaRecorder === "undefined") return "";
  return options.find((type) => MediaRecorder.isTypeSupported(type)) ?? "";
}

type Voice = { file: File; seconds: number };

/** Record a voice note in the browser (MediaRecorder); up to 5 minutes. */
function VoiceRecorder({ value, onChange }: { value: Voice | null; onChange: (value: Voice | null) => void }) {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<number | null>(null);
  const preview = useMemo(() => (value ? URL.createObjectURL(value.file) : ""), [value]);

  useEffect(() => () => (preview ? URL.revokeObjectURL(preview) : undefined), [preview]);
  useEffect(
    () => () => {
      if (timer.current) window.clearInterval(timer.current);
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
    },
    [],
  );

  async function start() {
    setError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mime = pickMime();
      const media = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const chunks: Blob[] = [];
      const started = Date.now();
      media.ondataavailable = (event) => {
        if (event.data.size > 0) chunks.push(event.data);
      };
      media.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        if (timer.current) window.clearInterval(timer.current);
        setRecording(false);
        const type = media.mimeType || "audio/webm";
        const extension = type.includes("mp4") ? "m4a" : type.includes("ogg") ? "ogg" : "webm";
        const blob = new Blob(chunks, { type });
        if (blob.size === 0) return;
        onChange({
          file: new File([blob], `voice-note.${extension}`, { type }),
          seconds: Math.max(1, Math.round((Date.now() - started) / 1000)),
        });
      };
      recorder.current = media;
      media.start();
      setSeconds(0);
      setRecording(true);
      timer.current = window.setInterval(() => {
        setSeconds((current) => {
          if (current + 1 >= MAX_SECONDS && media.state === "recording") media.stop();
          return current + 1;
        });
      }, 1000);
    } catch {
      setError("Allow the microphone in your browser to record a voice note.");
    }
  }

  const clock = (total: number) => `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;

  return (
    <div className="production-voice">
      {error && <div className="management-form-message">{error}</div>}
      {value && !recording ? (
        <div className="production-inline-actions">
          <audio controls src={preview} />
          <button type="button" className="production-upload" onClick={() => onChange(null)}>
            <Trash2 /> Remove
          </button>
        </div>
      ) : recording ? (
        <button type="button" className="production-upload" onClick={() => recorder.current?.stop()}>
          <Square /> Stop · {clock(seconds)}
        </button>
      ) : (
        <button type="button" className="production-upload" onClick={() => void start()}>
          <Mic /> Record a voice note
        </button>
      )}
    </div>
  );
}

/** The form to ask for changes: posts multipart to `postUrl` and hands back the reply. */
export function ChangeRequestForm<T>({
  postUrl,
  submissionVersion,
  submitLabel = "Request changes",
  onSaved,
  onCancel,
}: {
  postUrl: string;
  submissionVersion?: number;
  submitLabel?: string;
  onSaved: (result: T) => void;
  onCancel?: () => void;
}) {
  const [body, setBody] = useState("");
  const [stamp, setStamp] = useState("");
  const [voice, setVoice] = useState<Voice | null>(null);
  const [image, setImage] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const empty = !body.trim() && !voice && !image;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (empty) return;
    setSaving(true);
    setError("");
    try {
      const form = new FormData();
      form.append("body", body.trim());
      form.append("video_timestamp", stamp.trim());
      if (submissionVersion !== undefined) form.append("submission_version", String(submissionVersion));
      if (voice) {
        form.append("voice", voice.file);
        form.append("voice_seconds", String(voice.seconds));
      }
      if (image) form.append("image", image);
      const result = await api<T>(postUrl, { method: "POST", body: form });
      setBody("");
      setStamp("");
      setVoice(null);
      setImage(null);
      onSaved(result);
    } catch (requestError) {
      setError(errorText(requestError, "Unable to send the changes."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="production-comment-form" onSubmit={submit}>
      {error && <div className="management-form-message">{error}</div>}
      <Field label="What should change?">
        <span className="management-input organization-textarea-shell">
          <Undo2 aria-hidden="true" />
          <textarea
            value={body}
            onChange={(event) => setBody(event.target.value)}
            placeholder="For example: make the opening text bigger, use the second song"
            maxLength={5000}
          />
        </span>
      </Field>
      <Field label="Where in the video (optional)" hint="Minute and second, like 0:42">
        <span className="management-input">
          <Clock aria-hidden="true" />
          <input value={stamp} onChange={(event) => setStamp(event.target.value)} maxLength={20} placeholder="0:42" />
        </span>
      </Field>
      <VoiceRecorder value={voice} onChange={setVoice} />
      <div className="production-inline-actions">
        <label className="production-upload">
          <ImagePlus />
          {image ? image.name : "Add a screenshot"}
          <input
            type="file"
            accept="image/*"
            onChange={(event) => {
              setImage(event.target.files?.[0] ?? null);
              event.target.value = "";
            }}
          />
        </label>
        {image && (
          <button type="button" className="production-upload" onClick={() => setImage(null)}>
            <Trash2 /> Remove
          </button>
        )}
      </div>
      <div className="production-inline-actions">
        {onCancel && (
          <button type="button" className="production-upload" onClick={onCancel} disabled={saving}>
            Cancel
          </button>
        )}
        <button type="submit" className="management-primary-action" disabled={saving || empty}>
          {saving ? <RefreshCw className="spin" /> : <Send />}
          {saving ? "Sending…" : submitLabel}
        </button>
      </div>
    </form>
  );
}
