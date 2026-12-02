/* Copy of frontend/shared/feedback/toast.tsx (the Client app cannot import shared/). Keep in sync. */
"use client";

/*
 * One look for every alert in the app (owner request 2026-12-02): "Saved", "Deleted", "Could not
 * save" and the like all show as the same small card in the top-right corner (top of the screen on
 * phones), with a tick, a warning sign or an info sign. A success goes away by itself after a few
 * seconds, a problem stays longer; pointing at a card keeps it open; the × closes it at once.
 *
 * Pages keep their own `notice` state and render <Toast message={notice} onClose={() => setNotice("")} />
 * where they used to render a banner, so nothing else about the page changes.
 */
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import "@/styles/alerts.css";

export type ToastTone = "success" | "error" | "info";

const PROBLEM =
  /\b(could ?n[o']t|cannot|can't|failed|unable|error|did not work|went wrong|not allowed|invalid|wrong|denied|expired|missing|required)\b/i;

/** Guess the tone from the words when the page did not say. */
export function toneOf(text: string): ToastTone {
  const value = text.trim();
  if (/^[✓✔]/.test(value)) return "success";
  if (/^[✗✕⚠!]/.test(value) || PROBLEM.test(value)) return "error";
  return "success";
}

function clean(text: string): string {
  return text.replace(/^[✓✔✗✕⚠]️?\s*/, "");
}

const STACK_ID = "app-toasts";

function noSubscribe(): () => void {
  return () => undefined;
}

function stack(): HTMLElement | null {
  if (typeof document === "undefined") return null;
  let element = document.getElementById(STACK_ID);
  if (!element) {
    element = document.createElement("div");
    element.id = STACK_ID;
    element.className = "app-toasts";
    element.setAttribute("aria-live", "polite");
    document.body.appendChild(element);
  }
  return element;
}

export function Toast({
  message,
  tone,
  onClose,
  duration,
  children,
}: {
  message?: string | null;
  tone?: ToastTone;
  onClose?: () => void;
  /** Milliseconds before it closes by itself; 0 keeps it until closed. */
  duration?: number;
  /** Extra content under the message (a button, a link). */
  children?: ReactNode;
}) {
  const mounted = useSyncExternalStore(
    noSubscribe,
    () => true,
    () => false,
  );
  const [paused, setPaused] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [round, setRound] = useState(0);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  const text = (message ?? "").trim();
  const kind = tone ?? toneOf(text);
  const wait = duration ?? (kind === "error" ? 9000 : 4500);

  useEffect(() => {
    if (!text || paused || wait <= 0) return;
    const fade = window.setTimeout(() => setLeaving(true), wait);
    const done = window.setTimeout(() => {
      setLeaving(false);
      close.current?.();
    }, wait + 220);
    return () => {
      window.clearTimeout(fade);
      window.clearTimeout(done);
    };
  }, [text, paused, wait, round]);

  const host = mounted ? stack() : null;
  if (!text || !host) return null;
  const Icon = kind === "error" ? CircleAlert : kind === "info" ? Info : CircleCheck;
  return createPortal(
    <div
      key={text}
      className={`app-toast ${kind}${leaving ? " leaving" : ""}`}
      role={kind === "error" ? "alert" : "status"}
      onMouseEnter={() => {
        setLeaving(false);
        setPaused(true);
      }}
      onMouseLeave={() => {
        setPaused(false);
        setRound((value) => value + 1);
      }}
    >
      <span className="app-toast-icon" aria-hidden="true">
        <Icon />
      </span>
      <div className="app-toast-body">
        <p>{clean(text)}</p>
        {children}
      </div>
      {onClose && (
        <button type="button" className="app-toast-close" aria-label="Dismiss" onClick={() => close.current?.()}>
          <X aria-hidden="true" />
        </button>
      )}
      {wait > 0 && onClose && !paused && (
        <i key={round} className="app-toast-timer" style={{ animationDuration: `${wait}ms` }} />
      )}
    </div>,
    host,
  );
}
