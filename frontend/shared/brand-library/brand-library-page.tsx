"use client";

import { useEffect, useState, type FormEvent } from "react";
import {
  Archive,
  ArrowLeft,
  BookOpen,
  Check,
  Download,
  ExternalLink,
  FileText,
  Image as ImageIcon,
  LoaderCircle,
  Music,
  Plus,
  Search,
  Type,
  Upload,
  Video,
} from "lucide-react";
import { ConfirmationDialog } from "@/components/foundation/confirmation-dialog";
import { CrudActionButtons } from "@/components/foundation/crud-action-buttons";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { Toast } from "../feedback/toast";
import { PersonPhoto } from "../people/person-photo";
import { api, errorText, fileSize, formatDate } from "../production/client";
import { Field, Panel, TableSkeleton } from "../production/production-ui";
import type { NamedRef } from "../production/types";
import "../styles/organization.css";
import "../styles/production.css";
import "./brand-library.css";

const KINDS = [
  { value: "LOGO", label: "Logo", icon: ImageIcon },
  { value: "FONT", label: "Font", icon: Type },
  { value: "GUIDELINES", label: "Brand guidelines", icon: BookOpen },
  { value: "REFERENCE_VIDEO", label: "Reference video", icon: Video },
  { value: "LICENSED_AUDIO", label: "Licensed audio", icon: Music },
  { value: "OTHER", label: "Other", icon: FileText },
];
const PROFILE_PHOTO = "PROFILE_PHOTO";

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

type LibraryClient = NamedRef & { has_profile_photo: boolean };
type Library = { client: LibraryClient; items: Asset[] };
type LibraryResult = { id: string; library: Library | null; error?: string };

export function BrandLibraryPage({ canManage = false, clientId }: { canManage?: boolean; clientId?: string }) {
  const base = canManage ? "/api/company/brand-library" : "/api/workspace/brand-library";
  const [clientResult, setClientResult] = useState<{ items: LibraryClient[]; error?: string } | null>(null);
  const [search, setSearch] = useState("");
  const [choice, setChoice] = useState<{ from?: string; id: string }>();
  const [result, setResult] = useState<LibraryResult | null>(null);
  const [kind, setKind] = useState("");
  const [editor, setEditor] = useState<{ asset?: Asset } | null>(null);
  const [removing, setRemoving] = useState<Asset | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [notice, setNotice] = useState<{ message: string; tone: "success" | "error" }>();

  const selected = (choice?.from === clientId ? choice?.id : undefined) ?? clientId ?? clientResult?.items[0]?.id;
  const chosenClient = clientResult?.items.find((client) => client.id === selected);
  const chosen = chosenClient?.id;
  const endpoint = chosen ? `${base}/${chosen}` : null;

  useEffect(() => {
    const controller = new AbortController();
    api<{ items: LibraryClient[] }>(base, { signal: controller.signal })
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
  const currentClient = library?.client ?? chosenClient;
  const clients = clientResult?.items.filter((client) =>
    `${client.name} ${client.code}`.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const hasPhoto = Boolean(library?.client.has_profile_photo);
  const showPhoto = hasPhoto && (!kind || kind === PROFILE_PHOTO);
  const assetCount = (library?.items.length ?? 0) + Number(hasPhoto);

  function chooseClient(id: string) {
    if (id === chosen) return;
    setChoice({ from: clientId, id });
    setResult(null);
    setKind("");
  }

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
    <div className="dash-content brand-library-content">
      <section className="organization-workspace production-workspace brand-library-page" aria-label="Brand Library">
        <header className="production-dash-header brand-library-heading">
          <h1>Client Brand Library</h1>
        </header>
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
          <div className="brand-library-layout">
            <aside className="management-editor brand-library-picker" aria-label="Clients">
              <h2>Clients</h2>
              {Boolean(clientResult?.items.length) && (
                <label className="management-input brand-library-search">
                  <Search aria-hidden="true" />
                  <input
                    type="search"
                    aria-label="Search clients"
                    placeholder="Search clients"
                    value={search}
                    onChange={(event) => setSearch(event.target.value)}
                  />
                </label>
              )}
              {!clientResult ? (
                <TableSkeleton />
              ) : clients?.length ? (
                <ul className="brand-library-clients">
                  {clients.map((client) => (
                    <li key={client.id}>
                      <button
                        className="brand-library-client"
                        type="button"
                        aria-pressed={client.id === chosen}
                        disabled={deleting}
                        onClick={() => chooseClient(client.id)}
                      >
                        <ClientPhoto client={client} base={base} />
                        <span>{client.name}</span>
                        {client.id === chosen && <Check className="brand-library-client-check" aria-hidden="true" />}
                      </button>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="production-muted">
                  {search.trim() ? "No clients match your search." : "No clients to show."}
                </p>
              )}
            </aside>

            <section className="management-editor brand-library-collection" aria-label="Brand assets">
              <header>
                {currentClient && <ClientPhoto client={currentClient} base={base} />}
                <div className="brand-library-collection-title">
                  <h2>{currentClient?.name ?? "Brand assets"}</h2>
                  {library && <p>{`${assetCount} ${assetCount === 1 ? "asset" : "assets"}`}</p>}
                </div>
                {canManage && library && (
                  <button type="button" className="management-primary-action" onClick={() => setEditor({})}>
                    <Plus aria-hidden="true" /> Add asset
                  </button>
                )}
              </header>
              <div className="production-panel-body">
                {error ? (
                  <p className="management-form-message" role="alert">
                    {error}
                  </p>
                ) : !clientResult || (chosen && !isCurrent) ? (
                  <TableSkeleton />
                ) : !endpoint ? (
                  <p className="production-muted">
                    {selected
                      ? "This client’s brand library is unavailable to you."
                      : "No client libraries are available."}
                  </p>
                ) : (
                  <>
                    {assetCount > 0 && (
                      <div className="brand-library-filters">
                        <LooplessSelect
                          ariaLabel="Asset type"
                          value={kind}
                          options={[
                            { value: "", label: "All asset types" },
                            ...(hasPhoto ? [{ value: PROFILE_PHOTO, label: "Profile photo" }] : []),
                            ...KINDS,
                          ]}
                          onValueChange={setKind}
                        />
                      </div>
                    )}
                    {visible.length || showPhoto ? (
                      <ul
                        className="brand-library-assets"
                        aria-label={`${currentClient?.name ?? "Client"} brand assets`}
                      >
                        {showPhoto && currentClient && <ProfilePhotoAsset client={currentClient} base={base} />}
                        {visible.map((asset) => (
                          <AssetCard
                            key={asset.id}
                            asset={asset}
                            endpoint={endpoint}
                            onEdit={canManage ? () => setEditor({ asset }) : undefined}
                            onRemove={canManage ? () => setRemoving(asset) : undefined}
                          />
                        ))}
                      </ul>
                    ) : (
                      <p className="production-muted">
                        {kind ? "There are no assets of this type." : "This client’s library has no assets yet."}
                      </p>
                    )}
                  </>
                )}
              </div>
            </section>
          </div>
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

function profilePhotoUrl(base: string, client: LibraryClient) {
  return client.has_profile_photo ? `${base}/${client.id}/profile-photo` : null;
}

function ClientPhoto({ base, client }: { base: string; client: LibraryClient }) {
  return (
    <span className="brand-library-avatar" aria-hidden="true">
      <PersonPhoto name={client.name} image={profilePhotoUrl(base, client)} />
    </span>
  );
}

function ProfilePhotoAsset({ base, client }: { base: string; client: LibraryClient }) {
  const photo = profilePhotoUrl(base, client);
  if (!photo) return null;
  return (
    <li className="brand-library-asset">
      <a
        className="brand-library-asset-preview"
        href={photo}
        target="_blank"
        rel="noreferrer"
        aria-label={`Open ${client.name} profile photo`}
      >
        <ClientPhoto client={client} base={base} />
      </a>
      <div className="brand-library-asset-body">
        <h3>Profile photo</h3>
        <p>From the client profile</p>
      </div>
      <div className="brand-library-asset-actions">
        <a className="production-upload" href={`${photo}?download=true`}>
          <Download aria-hidden="true" /> Download
        </a>
      </div>
    </li>
  );
}

function AssetCard({
  asset,
  endpoint,
  onEdit,
  onRemove,
}: {
  asset: Asset;
  endpoint: string;
  onEdit?: () => void;
  onRemove?: () => void;
}) {
  const type = KINDS.find((kind) => kind.value === asset.kind);
  const Icon = type?.icon ?? FileText;
  return (
    <li className="brand-library-asset">
      <div className="brand-library-asset-preview" aria-hidden="true">
        <Icon />
      </div>
      <div className="brand-library-asset-body">
        <h3>{asset.name}</h3>
        <p>
          {[type?.label, asset.file_name, asset.size_bytes ? fileSize(asset.size_bytes) : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {asset.notes && <p className="brand-library-asset-notes">{asset.notes}</p>}
        {asset.license_expires_on && <p>Licence expiry {formatDate(asset.license_expires_on)}</p>}
      </div>
      <div className="brand-library-asset-actions">
        {asset.url ? (
          <a
            className="production-upload"
            href={asset.url}
            target="_blank"
            rel="noreferrer"
            aria-label={`Open ${asset.name}`}
          >
            <ExternalLink aria-hidden="true" /> Open link
          </a>
        ) : (
          <a
            className="production-upload"
            href={`${endpoint}/assets/${asset.id}/file`}
            aria-label={`Download ${asset.name}`}
          >
            <Download aria-hidden="true" /> Download
          </a>
        )}
        {(onEdit || onRemove) && (
          <CrudActionButtons
            edit={onEdit && { label: `Edit ${asset.name}`, onClick: onEdit }}
            remove={onRemove && { label: `Delete ${asset.name}`, onClick: onRemove }}
          />
        )}
      </div>
    </li>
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
