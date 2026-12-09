"use client";

import { useEffect, useId, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, type LucideIcon } from "lucide-react";
import "./first-workspace-tour.css";

type NavigationItem = { href: string; label: string; icon: LucideIcon };

const HEADINGS = ["Find your way around", "Work in your workspace", "Keep in touch", "Find account details"];

const NAVIGATION_GROUPS = [
  ["/dashboard"],
  ["/tasks", "/calendar", "/content-calendar", "/reviews", "/campaigns", "/employees"],
  ["/chat", "/mail", "/agenda", "/clients", "/crm", "/careers"],
  ["/billing", "/earnings", "/sheets", "/salary", "/profile"],
];

const INSTRUCTIONS: Record<string, string> = {
  "/dashboard": "Start here for your latest updates and items that need attention.",
  "/tasks": "Open a task to read the brief. Use the Board or List to track work and submit completed tasks.",
  "/calendar": "See your upcoming tasks by date and open a day to plan your work.",
  "/content-calendar": "Plan or check client content, recording status, and publishing dates.",
  "/reviews": "Watch the submitted video, approve the current version, or request changes.",
  "/campaigns": "Plan campaign deliverables and follow their progress.",
  "/employees": "Open Team to find people in your workspace.",
  "/chat": "Message the team about ongoing work and share relevant details.",
  "/mail": "Open Mail to read and reply to messages in its own tab.",
  "/agenda": "Check upcoming meetings and events.",
  "/clients": "Find the clients you have access to and their details.",
  "/crm": "Track your leads, opportunities, and due follow-ups.",
  "/careers": "Review applications and follow each candidate’s hiring stage.",
  "/billing": "Find your invoices and payment history.",
  "/earnings": "See your own earnings and their status.",
  "/sheets": "Open a payment sheet to see its details.",
  "/salary": "Find your salary information and payslips.",
  "/profile": "Update your personal information and notification preferences.",
};

export function FirstWorkspaceTour({ items, isClient }: { items: readonly NavigationItem[]; isClient: boolean }) {
  const [open, setOpen] = useState(false);
  // An interrupted request can retry the same claim even if the server has already recorded it.
  const claimId = useRef<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let claimed = false;
    let requesting = false;
    let failures = 0;

    async function claim() {
      if (controller.signal.aborted || claimed || requesting || document.hidden || !navigator.onLine) return;
      requesting = true;
      try {
        claimId.current ??= crypto.randomUUID();
        const response = await fetch("/api/auth/first-tour", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ claim_id: claimId.current }),
          signal: controller.signal,
        });
        if (response.ok) {
          const result = (await response.json()) as { show: boolean };
          claimed = true;
          if (result.show && !controller.signal.aborted) setOpen(true);
        } else if (response.status < 500 && response.status !== 429) {
          claimed = true;
        }
      } catch {
        // Keep the workspace usable if the optional guide request fails.
      } finally {
        requesting = false;
        if (!claimed && !controller.signal.aborted && ++failures < 3) {
          timer = window.setTimeout(checkVisibility, 1000 * failures);
        }
      }
    }

    function checkVisibility() {
      window.clearTimeout(timer);
      void claim();
    }

    timer = window.setTimeout(checkVisibility, 0);
    document.addEventListener("visibilitychange", checkVisibility);
    window.addEventListener("online", checkVisibility);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", checkVisibility);
      window.removeEventListener("online", checkVisibility);
    };
  }, []);

  if (!open) return null;

  const steps = NAVIGATION_GROUPS.map((group, index) => ({
    title: HEADINGS[index],
    items: items.filter((item) => group.includes(item.href)),
    intro: index === 0,
  })).filter((step) => step.intro || step.items.length > 0);

  return <TourDialog steps={steps} isClient={isClient} onClose={() => setOpen(false)} />;
}

function TourDialog({
  steps,
  isClient,
  onClose,
}: {
  steps: { title: string; items: NavigationItem[]; intro: boolean }[];
  isClient: boolean;
  onClose: () => void;
}) {
  const [index, setIndex] = useState(0);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const titleId = useId();
  const step = steps[index];
  const last = index === steps.length - 1;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  useEffect(() => {
    headingRef.current?.focus();
  }, [index]);

  return (
    <dialog
      className="first-workspace-tour"
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <p className="first-workspace-tour-progress">
        Workspace tour{" "}
        <span>
          {index + 1} of {steps.length}
        </span>
      </p>
      <h2 id={titleId} ref={headingRef} tabIndex={-1}>
        {step.title}
      </h2>
      {step.intro && (
        <p>
          Use the sidebar to open any page, or tap the menu button on your phone. The bell shows your notifications.
        </p>
      )}
      <ul>
        {step.items.map(({ href, label, icon: Icon }) => (
          <li key={href}>
            <Icon aria-hidden="true" />
            <div>
              <strong>{label}</strong>
              <p>
                {isClient && href === "/calendar"
                  ? "Plan upcoming content and check recording, editing, and publishing progress."
                  : INSTRUCTIONS[href]}
              </p>
            </div>
          </li>
        ))}
      </ul>
      <footer>
        <button type="button" onClick={onClose}>
          Skip tour
        </button>
        <div>
          {index > 0 && (
            <button type="button" onClick={() => setIndex(index - 1)}>
              <ArrowLeft aria-hidden="true" /> Back
            </button>
          )}
          <button type="button" className="ui-button" onClick={last ? onClose : () => setIndex(index + 1)}>
            {last ? "Get started" : "Next"}
            {!last && <ArrowRight aria-hidden="true" />}
          </button>
        </div>
      </footer>
    </dialog>
  );
}
