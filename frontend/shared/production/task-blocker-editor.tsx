"use client";

import { useState, type FormEvent } from "react";
import { Flag } from "lucide-react";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { api, errorText, formatDateTime } from "./client";
import { Field, Panel } from "./production-ui";

const OWNERS = [
  { value: "", label: "Choose who needs to act" },
  { value: "CLIENT", label: "Client" },
  { value: "ADMIN", label: "Admin" },
  { value: "ASSIGNEE", label: "Editor" },
  { value: "MONITOR", label: "Monitor" },
];

export type TaskBlocker = {
  reason: string;
  waiting_on: "CLIENT" | "ADMIN" | "ASSIGNEE" | "MONITOR";
  since: string;
};

export function TaskBlockerEditor({
  blocker,
  canEdit,
  endpoint,
  onSaved,
}: {
  blocker: TaskBlocker | null | undefined;
  canEdit: boolean;
  endpoint: string;
  onSaved: (message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [reason, setReason] = useState(blocker?.reason ?? "");
  const [owner, setOwner] = useState<string>(blocker?.waiting_on ?? "");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  function edit() {
    setReason(blocker?.reason ?? "");
    setOwner(blocker?.waiting_on ?? "");
    setError("");
    setEditing(true);
  }

  async function save(clear = false) {
    setError("");
    if (!clear && (!reason.trim() || !owner)) return setError("Add a reason and choose who needs to act.");
    setSaving(true);
    try {
      await api(endpoint, {
        method: "PATCH",
        json: { reason: clear ? "" : reason.trim(), waiting_on: clear ? null : owner },
      });
      setEditing(false);
      onSaved(clear ? "Blocker cleared." : "Blocker saved.");
    } catch (problem) {
      setError(errorText(problem, "Could not update the blocker."));
    } finally {
      setSaving(false);
    }
  }

  if (!blocker && !canEdit) return null;
  if (!blocker && !editing)
    return (
      <button type="button" className="management-secondary-action" onClick={edit}>
        <Flag /> Add blocker
      </button>
    );

  return (
    <Panel icon={<Flag />} eyebrow="NEEDS ACTION" title="Task blocker">
      <div className="production-panel-body">
        {blocker && !editing && (
          <>
            <p>{blocker.reason}</p>
            <p className="production-muted">
              Waiting on {OWNERS.find((item) => item.value === blocker.waiting_on)?.label} · since{" "}
              {formatDateTime(blocker.since)}
            </p>
            {canEdit && (
              <button type="button" className="management-secondary-action" onClick={edit}>
                Edit blocker
              </button>
            )}
          </>
        )}
        {editing && (
          <form
            className="management-form"
            onSubmit={(event: FormEvent) => {
              event.preventDefault();
              void save();
            }}
          >
            <Field label="What is blocking this task?" wide>
              <textarea
                className="management-input"
                value={reason}
                maxLength={500}
                onChange={(event) => setReason(event.target.value)}
                required
              />
            </Field>
            <Field label="Waiting on">
              <LooplessSelect
                ariaLabel="Waiting on"
                value={owner}
                options={OWNERS}
                onValueChange={setOwner}
                disabled={saving}
              />
            </Field>
            {error && (
              <p className="organization-form-error" role="alert">
                {error}
              </p>
            )}
            <div className="production-inline-actions">
              <button type="submit" className="management-primary-action" disabled={saving}>
                Save blocker
              </button>
              {blocker && (
                <button
                  type="button"
                  className="management-secondary-action"
                  onClick={() => void save(true)}
                  disabled={saving}
                >
                  Clear blocker
                </button>
              )}
              <button
                type="button"
                className="management-secondary-action"
                onClick={() => setEditing(false)}
                disabled={saving}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </div>
    </Panel>
  );
}
