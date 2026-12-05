"use client";

/**
 * A person's profile photo when they have one and it loads, otherwise the first letter of
 * their name (owner request 2026-12-05: the photo shows in every place a person appears).
 * Goes inside an existing round avatar box, which keeps its size and colours.
 */
import { useState } from "react";
import { photoSrc } from "../chat/chat-types";

const PHOTO_STYLE = {
  width: "100%",
  height: "100%",
  objectFit: "cover",
  borderRadius: "inherit",
  display: "block",
} as const;

export function PersonPhoto({ name, image }: { name: string; image?: string | null }) {
  const src = photoSrc(image);
  const [failed, setFailed] = useState("");
  if (src && failed !== src) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={src} alt="" style={PHOTO_STYLE} onError={() => setFailed(src)} />;
  }
  return <>{name.trim().charAt(0).toUpperCase() || "?"}</>;
}
