"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Archive, ArrowLeft, Download, ExternalLink, LoaderCircle, Plus, Upload } from "lucide-react";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { CrudActionButtons } from "@/components/foundation/crud-action-buttons";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { Toast } from "../feedback/toast";
import { api, errorText, fileSize, formatDate } from "../production/client";
import { Field, Panel, TableSkeleton } from "../production/production-ui";
import type { NamedRef } from "../production/types";
import "../styles/organization.css";
import "../styles/production.css";

const KINDS = [
  { value: "LOGO", label: "Logo" },
  { value: "FONT", label: "Font" },
  { value: "GUIDELINES", label: "Brand guidelines" },
  { value: "REFERENCE_VIDEO", label: "Reference video" },
  { value: "LICENSED_AUDIO", label: "Licensed audio" },
  { value: "OTHER", label: "Other" },
];

type Asset = {
  id: string;
  name: string;
  kind: string;
  notes: string;
  url: string | null;
  file_name: string | null;
  size_bytes: number | null;
  license_expires_on: string | null;
};

type Library = { client: NamedRef; items: Asset[] };
type LibraryResult = { id: string; library: Library | null; error?: string };

export function BrandLibraryPage({ canManage = false, clientId }: { canManage?: boolean; clientId?: string }) {
  const base = canManage ? "/api/company/brand-library" : "/api/workspace/brand-library";
  const [clientResult, setClientResult] = useState<{ items: NamedRef[]; error?: string } | null>(null);
  const [choice, setChoice] = useState<{ from?: string; id: string }>();
  const [result, setResult] = useState<LibraryResult | null>(null);
  const [kind, setKind] = useState("");
  const [editor, setEditor] = useState<{ asset?: Asset } | null>(null);
  const [removing, setRemoving] = useState<Asset | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState<{ message: string; tone: "success" | "error" }>();

  const selected = (choice?.from === clientId ? choice?.id : undefined) ?? clientId ?? clientResult?.items[0]?.id;
  const chosen = clientResult?.items.some((client) => client.id === selected) ? selected : undefined;
  const endpoint = chosen ? `${base}/${chosen}` : null;

  useEffect(() => {
    const controller = new AbortController();
    api<{ items: NamedRef[] }>(base, { signal: controller.signal })
      .then((data) => !controller.signal.aborted && setClientResult(data))
      .catch((problem) => {
        if (!controller.signal.aborted) {
          setClientResult({ items: [], error: errorText(problem, "Could not load clients.") });
        }
      });
    return () => controller.abort();
  }, [base]);

  useEffect(() => {
    if (!chosen || !endpoint) return;
    const controller = new AbortController();
    api<Library>(endpoint, { signal: controller.signal })
      .then((library) => {
        if (!controller.signal.aborted) setResult({ id: chosen, library });
      })
      .catch((problem) => {
        if (!controller.signal.aborted) {
          setResult({ id: chosen, library: null, error: errorText(problem, "Could not load this brand library.") });
        }
      });
    return () => controller.abort();
  }, [chosen, endpoint]);

  const isCurrent = chosen !== undefined && result?.id === chosen;
  const library = isCurrent ? result.library : null;
  const error = clientResult?.error || (isCurrent ? result.error : undefined);
  const visible = library?.items.filter((asset) => !kind || asset.kind === kind) ?? [];

  function applyAsset(asset: Asset) {
    setResult((current) => {
      if (!current?.library || current.id !== chosen) return current;
      const items = current.library.items.filter((item) => item.id !== asset.id);
      items.push(asset);
      items.sort((first, second) => first.kind.localeCompare(second.kind) || first.name.localeCompare(second.name));
      return { ...current, library: { ...current.library, items } };
    });
    setKind("");
    setEditor(null);
    setNotice({ message: "Brand asset saved.", tone: "success" });
  }

  async function removeAsset() {
    if (!endpoint || !removing) return;
    setDeleting(true);
    try {
      await api(`${endpoint}/assets/${removing.id}`, { method: "DELETE" });
      setResult((current) => {
        if (!current?.library || current.id !== chosen) return current;
        const items = current.library.items.filter((item) => item.id !== removing.id);
        return { ...current, library: { ...current.library, items } };
      });
      setNotice({ message: "Brand asset deleted.", tone: "success" });
    } catch (problem) {
      setNotice({ message: errorText(problem, "Could not delete the asset."), tone: "error" });
    } finally {
      setRemoving(null);
      setDeleting(false);
    }
  }

  return (
    <div className="dash-content">
      <section className="organization-workspace production-workspace" aria-label="Brand Library">
        <Toast message={notice?.message} tone={notice?.tone} onClose={() => setNotice(undefined)} />
        {editor && library && endpoint ? (
          <AssetEditor
            key={`${library.client.id}:${editor.asset?.id ?? "new"}`}
            asset={editor.asset}
            endpoint={endpoint}
            client={library.client.name}
            onCancel={() => setEditor(null)}
            onSaved={applyAsset}
          />
        ) : (
          <Panel icon={<Archive />} eyebrow="CLIENT ASSETS" title="Brand Library">
            <div className="production-panel-body">
              {clientResult && clientResult.items.length > 0 && (
                <div className="production-inline-actions">
                  <LooplessSelect
                    ariaLabel="Client brand library"
                    value={chosen ?? ""}
                    options={[
                      ...(!chosen ? [{ value: "", label: "Choose a client" }] : []),
                      ...clientResult.items.map((client) => ({ value: client.id, label: client.name })),
                    ]}
                    disabled={deleting}
                    onValueChange={(id) => {
                      if (id === (chosen ?? "")) return;
                      setChoice({ from: clientId, id });
                      setResult(null);
                      setKind("");
                    }}
                  />
                  {library && (
                    <LooplessSelect
                      ariaLabel="Asset type"
                      value={kind}
                      options={[{ value: "", label: "All asset types" }, ...KINDS]}
                      onValueChange={setKind}
                    />
                  )}
                  {canManage && library && (
                    <button type="button" className="management-primary-action" onClick={() => setEditor({})}>
                      <Plus /> Add asset
                    </button>
                  )}
                </div>
              )}
              {error ? (
                <p className="management-form-message" role="alert">
                  {error}
                </p>
              ) : !clientResult || (chosen && !isCurrent) ? (
                <TableSkeleton />
              ) : !chosen ? (
                <p className="production-muted">
                  {selected
                    ? "This client’s brand library is unavailable to you."
                    : "No client libraries are available."}
                </p>
              ) : !visible.length ? (
                <p className="production-muted">
                  {kind ? "There are no assets of this type." : "This client’s library has no assets yet."}
                </p>
              ) : (
                <ul className="production-list" aria-label={`${library?.client.name ?? "Client"} brand assets`}>
                  {visible.map((asset) => (
                    <li key={asset.id}>
                      <div>
                        <strong>{asset.name}</strong>
                        <p className="production-muted">
                          {KINDS.find((item) => item.value === asset.kind)?.label}
                          {asset.file_name && ` · ${asset.file_name}`}
                          {asset.size_bytes && ` · ${fileSize(asset.size_bytes)}`}
                        </p>
                        {asset.notes && <p className="production-description">{asset.notes}</p>}
                        {asset.license_expires_on && (
                          <p className="production-muted">Licence expiry {formatDate(asset.license_expires_on)}</p>
                        )}
                      </div>
                      <div className="production-inline-actions">
                        {asset.url ? (
                          <a className="production-upload" href={asset.url} target="_blank" rel="noreferrer">
                            <ExternalLink /> Open link
                          </a>
                        ) : (
                          <a className="production-upload" href={`${endpoint}/assets/${asset.id}/file`}>
                            <Download /> Download
                          </a>
                        )}
                        {canManage && (
                          <CrudActionButtons
                            edit={{ label: `Edit ${asset.name}`, onClick: () => setEditor({ asset }) }}
                            remove={{ label: `Delete ${asset.name}`, onClick: () => setRemoving(asset) }}
                          />
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </Panel>
        )}
        <ConfirmationDialog
          open={Boolean(removing)}
          title="Delete this brand asset?"
          description={removing ? `“${removing.name}” will be removed from this client’s library.` : ""}
          confirmLabel="Delete asset"
          tone="danger"
          loading={deleting}
          onCancel={() => setRemoving(null)}
          onConfirm={() => void removeAsset()}
        />
      </section>
    </div>
  );
}

function validLink(value: string): boolean {
  try {
    const url = new URL(value.trim());
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password;
  } catch {
    return false;
  }
}

function AssetEditor({
  asset,
  client,
  endpoint,
  onCancel,
  onSaved,
}: {
  asset?: Asset;
  client: string;
  endpoint: string;
  onCancel: () => void;
  onSaved: (asset: Asset) => void;
}) {
  const [name, setName] = useState(asset?.name ?? "");
  const [kind, setKind] = useState(asset?.kind ?? KINDS[0].value);
  const [notes, setNotes] = useState(asset?.notes ?? "");
  const [expiry, setExpiry] = useState(asset?.license_expires_on ?? "");
  const [source, setSource] = useState(asset?.file_name ? "keep" : "link");
  const [url, setUrl] = useState(asset?.url ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [touched, setTouched] = useState({ name: false, source: false });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  const nameProblem = name.trim() ? "" : "Enter the asset name.";
  const sourceProblem =
    source === "link" && !validLink(url)
      ? "Enter a valid HTTP or HTTPS link."
      : source === "file" && !file
        ? "Choose a file to upload."
        : "";

  async function save(event: FormEvent) {
    event.preventDefault();
    setTouched({ name: true, source: true });
    if (saving || nameProblem || sourceProblem) return;
    setSaving(true);
    setError("");
    const body = new FormData();
    body.set("name", name.trim());
    body.set("kind", kind);
    body.set("notes", notes.trim());
    if (expiry) body.set("license_expires_on", expiry);
    if (source === "link") body.set("url", url.trim());
    if (source === "file" && file) body.set("file", file);
    try {
      const saved = await api<Asset>(`${endpoint}/assets${asset ? `/${asset.id}` : ""}`, {
        method: asset ? "PATCH" : "POST",
        body,
      });
      onSaved(saved);
    } catch (problem) {
      setError(errorText(problem, "Could not save the brand asset."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Panel icon={<Archive />} eyebrow={client} title={asset ? "Edit brand asset" : "Add brand asset"}>
      <form className="management-form" onSubmit={(event) => void save(event)} noValidate>
        <Field label="Asset name" error={touched.name ? nameProblem : undefined}>
          <input
            className={`management-input${touched.name && nameProblem ? " invalid" : ""}`}
            value={name}
            maxLength={160}
            aria-required="true"
            aria-invalid={Boolean(touched.name && nameProblem)}
            onChange={(event) => setName(event.target.value)}
            onBlur={() => setTouched((current) => ({ ...current, name: true }))}
            disabled={saving}
          />
        </Field>
        <Field label="Asset type">
          <LooplessSelect
            value={kind}
            options={KINDS}
            ariaLabel="Asset type"
            onValueChange={setKind}
            disabled={saving}
          />
        </Field>
        <Field label="Source">
          <LooplessSelect
            value={source}
            options={[
              ...(asset?.file_name ? [{ value: "keep", label: "Keep existing file" }] : []),
              { value: "link", label: "External link" },
              { value: "file", label: "File upload" },
            ]}
            ariaLabel="Asset source"
            onValueChange={(value) => {
              setSource(value);
              setTouched((current) => ({ ...current, source: false }));
            }}
            disabled={saving}
          />
        </Field>
        <Field label="Licence expiry (optional)">
          <input
            type="date"
            className="management-input"
            value={expiry}
            onChange={(event) => setExpiry(event.target.value)}
            disabled={saving}
          />
        </Field>
        {source === "link" ? (
          <Field label="Link" error={touched.source ? sourceProblem : undefined} wide>
            <input
              type="url"
              className={`management-input${touched.source && sourceProblem ? " invalid" : ""}`}
              value={url}
              maxLength={2000}
              aria-required="true"
              aria-invalid={Boolean(touched.source && sourceProblem)}
              onChange={(event) => setUrl(event.target.value)}
              onBlur={() => setTouched((current) => ({ ...current, source: true }))}
              disabled={saving}
              placeholder="https://"
            />
          </Field>
        ) : source === "file" ? (
          <Field label="File" error={touched.source ? sourceProblem : undefined} wide>
            <span className={`production-upload${saving ? " disabled" : ""}`}>
              <Upload /> {file?.name ?? "Choose file"}
              <input
                type="file"
                aria-label="Brand asset file"
                aria-invalid={Boolean(touched.source && sourceProblem)}
                onChange={(event) => setFile(event.target.files?.[0] ?? null)}
                disabled={saving}
              />
            </span>
          </Field>
        ) : null}
        <Field label="Notes (optional)" wide>
          <textarea
            className="management-input"
            value={notes}
            maxLength={4000}
            rows={3}
            onChange={(event) => setNotes(event.target.value)}
            disabled={saving}
          />
        </Field>
        {error && (
          <div className="management-form-message wide" role="alert">
            {error}
          </div>
        )}
        <div className="production-inline-actions wide">
          <button type="button" className="management-secondary-action" onClick={onCancel} disabled={saving}>
            <ArrowLeft /> Back
          </button>
          <button type="submit" className="management-primary-action" disabled={saving}>
            {saving && <LoaderCircle className="crud-action-spinner" />}
            {saving ? "Saving…" : "Save asset"}
          </button>
        </div>
      </form>
    </Panel>
  );
}
