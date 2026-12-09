"use client";

import { useState, type FormEvent } from "react";
import { ArrowLeft, BriefcaseBusiness, LoaderCircle } from "lucide-react";
import { LooplessSelect } from "@/components/foundation/loopless-select";

export type OpeningFields = {
  title: string;
  location: string;
  employment_type: string;
  description: string;
  positions: number;
  is_open: boolean;
};

export type Opening = OpeningFields & {
  id: string;
  application_form: "standard" | "video_editor";
  application_count: number;
};

const textFields = [
  { name: "title", label: "Job title", max: 160 },
  { name: "location", label: "Location", max: 160 },
  { name: "employment_type", label: "Employment type", max: 80 },
  { name: "description", label: "Description", max: 12000 },
] as const;

const statuses = [
  { value: "open", label: "Open" },
  { value: "closed", label: "Closed" },
];

type TextField = (typeof textFields)[number]["name"];
type RequiredField = TextField | "positions";
type Fields = Record<RequiredField, string> & { is_open: boolean };

function fieldError(name: RequiredField, value: string): string {
  if (name === "positions") {
    return /^\d+$/.test(value) && Number(value) >= 1 && Number(value) <= 9999 ? "" : "Enter a number from 1 to 9,999.";
  }
  return value.trim().length >= 2 ? "" : "Enter at least two characters.";
}

export function OpeningEditor({
  opening,
  saving,
  error,
  onCancel,
  onSave,
}: {
  opening?: Opening;
  saving: boolean;
  error: string;
  onCancel: () => void;
  onSave: (fields: OpeningFields) => void;
}) {
  const [fields, setFields] = useState<Fields>(() => ({
    title: opening?.title ?? "",
    location: opening?.location ?? "",
    employment_type: opening?.employment_type ?? "",
    description: opening?.description ?? "",
    positions: String(opening?.positions ?? 1),
    is_open: opening?.is_open ?? true,
  }));
  const [touched, setTouched] = useState<Partial<Record<RequiredField, boolean>>>({});
  const [submitted, setSubmitted] = useState(false);

  function update(name: RequiredField, value: string) {
    setFields((previous) => ({ ...previous, [name]: value }));
  }

  function touch(name: RequiredField) {
    setTouched((previous) => ({ ...previous, [name]: true }));
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
    if (
      saving ||
      [...textFields.map((field) => field.name), "positions" as const].some((name) => fieldError(name, fields[name]))
    )
      return;
    onSave({
      title: fields.title.trim(),
      location: fields.location.trim(),
      employment_type: fields.employment_type.trim(),
      description: fields.description.trim(),
      positions: Number(fields.positions),
      is_open: fields.is_open,
    });
  }

  function inputProps(name: RequiredField) {
    const error = (submitted || touched[name]) && fieldError(name, fields[name]);
    return {
      id: `opening-${name}`,
      value: fields[name],
      onBlur: () => touch(name),
      "aria-invalid": Boolean(error),
      "aria-describedby": error ? `opening-${name}-error` : undefined,
      "aria-required": true,
      disabled: saving,
    } as const;
  }

  function renderError(name: RequiredField) {
    const message = (submitted || touched[name]) && fieldError(name, fields[name]);
    return message ? <small id={`opening-${name}-error`}>{message}</small> : null;
  }

  return (
    <>
      <button
        type="button"
        className="management-secondary-action careers-opening-back"
        disabled={saving}
        onClick={onCancel}
      >
        <ArrowLeft aria-hidden="true" /> Back to openings
      </button>
      <section className="management-editor">
        <header>
          <i aria-hidden="true">
            <BriefcaseBusiness />
          </i>
          <div>
            <h2>{opening ? "Edit opening" : "New opening"}</h2>
          </div>
        </header>
        <form className="management-form" noValidate onSubmit={save}>
          {textFields.map(({ name, label, max }) => (
            <div key={name} className={`management-field${name === "description" ? " wide" : ""}`}>
              <label htmlFor={`opening-${name}`}>{label}</label>
              <span className="management-input">
                {name === "description" ? (
                  <textarea
                    {...inputProps(name)}
                    maxLength={max}
                    onChange={(event) => update(name, event.target.value)}
                  />
                ) : (
                  <input {...inputProps(name)} maxLength={max} onChange={(event) => update(name, event.target.value)} />
                )}
              </span>
              {renderError(name)}
            </div>
          ))}
          <div className="management-field">
            <label htmlFor="opening-positions">Positions</label>
            <span className="management-input">
              <input
                {...inputProps("positions")}
                inputMode="numeric"
                maxLength={4}
                onChange={(event) => update("positions", event.target.value)}
              />
            </span>
            {renderError("positions")}
          </div>
          <div className="management-field">
            <span aria-hidden="true">Status</span>
            <LooplessSelect
              ariaLabel="Opening status"
              value={fields.is_open ? "open" : "closed"}
              options={statuses}
              disabled={saving}
              onValueChange={(value) => setFields((previous) => ({ ...previous, is_open: value === "open" }))}
            />
          </div>
          {error && (
            <div className="management-form-message" role="alert">
              {error}
            </div>
          )}
          <div className="management-form-footer">
            <button type="button" className="management-secondary-action" disabled={saving} onClick={onCancel}>
              Cancel
            </button>
            <button type="submit" className="management-primary-action" disabled={saving}>
              {saving && <LoaderCircle aria-hidden="true" className="crud-action-spinner" />}
              {saving ? "Saving…" : opening ? "Save opening" : "Create opening"}
            </button>
          </div>
        </form>
      </section>
    </>
  );
}
