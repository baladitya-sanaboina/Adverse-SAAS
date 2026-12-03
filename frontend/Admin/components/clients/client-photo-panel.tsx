"use client";

/*
 * Client details → profile photo (owner request 2026-12-03): the Admin adds or changes a client's
 * photo with the camera button, cropped like on My Profile. It is the photo of the client's portal
 * account, so it shows wherever the client's photo shows. Same look as the My Profile photo.
 */
import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { Camera } from "lucide-react";
import Image from "next/image";
import { PhotoCropper } from "@loopless-shared/profile/photo-cropper";
import { Toast } from "@loopless-shared/feedback/toast";
import "@/styles/profile.css";

type ClientPhoto = {
  name: string;
  code: string;
  account_user_id: string | null;
  account_image_url: string | null;
};

export function ClientPhotoPanel({
  clientId,
  onChanged,
}: {
  clientId: string;
  /** Called with the new photo so the client list and details show it at once. */
  onChanged?: (imageUrl: string) => void;
}) {
  const [client, setClient] = useState<ClientPhoto | null>(null);
  const [cropping, setCropping] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  const load = useCallback(async () => {
    const response = await fetch(`/api/company/clients/${clientId}`, { cache: "no-store" });
    if (response.ok) setClient((await response.json()) as ClientPhoto);
  }, [clientId]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  function pick(event: ChangeEvent<HTMLInputElement>) {
    const image = event.target.files?.[0];
    event.target.value = "";
    if (!image) return;
    setError("");
    if (!["image/jpeg", "image/png", "image/webp"].includes(image.type) || image.size > 5 * 1024 * 1024)
      return setError("Use a JPG, PNG or WEBP image up to 5 MB.");
    setCropping(image);
  }

  async function send(image: File) {
    setCropping(null);
    const body = new FormData();
    body.append("image", image);
    setSaving(true);
    try {
      const response = await fetch(`/api/company/clients/${clientId}/photo`, { method: "POST", body });
      const data = (await response.json().catch(() => ({}))) as { detail?: unknown; profile_image_url?: string };
      if (!response.ok)
        throw new Error(typeof data.detail === "string" ? data.detail : "The photo could not be saved.");
      await load();
      if (data.profile_image_url) onChanged?.(data.profile_image_url);
      setMessage("Client photo updated.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The photo could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  if (!client) return null;
  const hasAccount = Boolean(client.account_user_id);

  return (
    <>
      {cropping && (
        <PhotoCropper
          file={cropping}
          title="Crop the client's photo"
          onCancel={() => setCropping(null)}
          onDone={(file) => void send(file)}
        />
      )}
      <Toast message={message} tone="success" onClose={() => setMessage("")} />
      <section className="profile-identity client-photo" aria-label="Client photo">
        <div className="profile-avatar">
          {client.account_image_url ? (
            <Image
              unoptimized
              width={96}
              height={96}
              src={`/api/profile/image?path=${encodeURIComponent(client.account_image_url)}`}
              alt={`${client.name} photo`}
            />
          ) : (
            <b>{client.name.trim().charAt(0).toUpperCase()}</b>
          )}
          {hasAccount && (
            <label title={client.account_image_url ? "Change the client's photo" : "Add a photo for this client"}>
              <Camera />
              <input type="file" accept="image/jpeg,image/png,image/webp" onChange={pick} disabled={saving} />
            </label>
          )}
        </div>
        <div className="profile-meta">
          <h2>{client.name}</h2>
          <p>Client · {client.code}</p>
          <span>
            {saving
              ? "Saving the photo…"
              : hasAccount
                ? "Click the camera to add or change the client's photo."
                : "A photo can be added once the client finishes onboarding."}
          </span>
          {error && (
            <span className="client-photo-error" role="alert">
              {error}
            </span>
          )}
        </div>
      </section>
    </>
  );
}
