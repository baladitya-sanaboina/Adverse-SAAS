import Link from "next/link";
import { useRef, useState } from "react";
import { CalendarPlus, UserPlus } from "lucide-react";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { agendaInterviewLink } from "../agenda/interview-link";
import {
  applicationStageLabels,
  applicationStageOptions,
  type Application,
  type ApplicationStage,
} from "./application-details";

export function ApplicationWorkflow({
  application,
  apiBase,
  canManage,
  canInvite,
  onSaved,
}: {
  application: Application;
  apiBase: string;
  canManage: boolean;
  canInvite: boolean;
  onSaved: (application: Application) => void;
}) {
  const [draft, setDraft] = useState({ before: application.stage, stage: application.stage });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestInFlight = useRef(false);
  const stage = draft.before === application.stage ? draft.stage : application.stage;
  const canSchedule = canManage && (application.stage === "SHORTLISTED" || application.stage === "INTERVIEW");

  async function saveStage(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (requestInFlight.current || stage === application.stage) return;
    requestInFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${apiBase}/${encodeURIComponent(application.id)}`, {
        method: "PATCH",
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ stage, expected_stage: application.stage }),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok)
        throw new Error(typeof data?.detail === "string" ? data.detail : "Unable to save the hiring stage.");
      onSaved(data as Application);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to save the hiring stage.");
    } finally {
      setBusy(false);
      requestInFlight.current = false;
    }
  }

  return (
    <section className="application-workflow" aria-label="Hiring workflow">
      {canManage ? (
        <form className="application-stage-editor" onSubmit={saveStage}>
          <div className="management-field">
            <span aria-hidden="true">Hiring stage</span>
            <LooplessSelect
              value={stage}
              options={applicationStageOptions}
              ariaLabel="Hiring stage"
              disabled={busy}
              onValueChange={(value) => {
                setDraft({ before: application.stage, stage: value as ApplicationStage });
                setError("");
              }}
            />
          </div>
          <button className="management-primary-action" type="submit" disabled={busy || stage === application.stage}>
            {busy ? "Saving…" : "Save stage"}
          </button>
        </form>
      ) : (
        <p>Hiring stage · {applicationStageLabels[application.stage]}</p>
      )}
      {canSchedule && (
        <Link className="management-secondary-action" href={agendaInterviewLink(application.reference)}>
          <CalendarPlus aria-hidden="true" /> Schedule interview
        </Link>
      )}
      {canInvite && application.stage === "HIRED" && (
        <Link
          className="management-secondary-action"
          href={`/company/invitations?candidate=${encodeURIComponent(application.id)}`}
        >
          <UserPlus aria-hidden="true" /> Prepare employee invitation
        </Link>
      )}
      {error && (
        <p className="management-form-message" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
