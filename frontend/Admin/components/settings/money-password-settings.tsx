"use client";

/*
 * Change the Admin dashboard's "Show amounts" password (owner request 2026-12-02). The Admin
 * confirms with their own login password; the server checks it and keeps the new one as a hash.
 * Shown in Settings -> Security with the same fields and footer as the other settings tabs (owner
 * feedback 2026-12-03: the first version looked out of place, and sat inside the settings form).
 */
import { useState } from "react";
import { api, errorText } from "@/lib/production/client";

export function MoneyPasswordSettings() {
  const [admin, setAdmin] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const filled = Boolean(admin || next || again);

  async function save() {
    if (next.trim().length < 4) return setMessage({ ok: false, text: "Use at least 4 characters." });
    if (next !== again) return setMessage({ ok: false, text: "The two new passwords do not match." });
    setBusy(true);
    setMessage(null);
    try {
      await api("/api/company/money-password", {
        method: "PUT",
        json: { admin_password: admin, new_password: next.trim() },
      });
      setAdmin("");
      setNext("");
      setAgain("");
      setMessage({ ok: true, text: "Show amounts password changed." });
    } catch (requestError) {
      setMessage({ ok: false, text: errorText(requestError, "Could not change the password.") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="settings-section-title">
        <div>
          <span>Company settings</span>
          <h3>Show amounts password</h3>
        </div>
        <p>The password the dashboard asks for before it shows money. Confirm with your own login password.</p>
      </header>
      <div className="company-settings-fields">
        <label className="wide">
          <span>Your login password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={admin}
            onChange={(event) => setAdmin(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && event.preventDefault()}
          />
        </label>
        <label>
          <span>New show amounts password</span>
          <input
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(event) => setNext(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && event.preventDefault()}
          />
        </label>
        <label>
          <span>New password again</span>
          <input
            type="password"
            autoComplete="new-password"
            value={again}
            onChange={(event) => setAgain(event.target.value)}
            onKeyDown={(event) => event.key === "Enter" && event.preventDefault()}
          />
        </label>
        {message && (
          <p className={`wide money-password-message${message.ok ? " ok" : ""}`} role="status">
            {message.text}
          </p>
        )}
      </div>
      <footer>
        <span className={filled ? "settings-dirty active" : "settings-dirty"}>
          {filled ? "Not saved yet" : "Until you change it, the old password still works"}
        </span>
        <button
          className="cancel-company-settings"
          type="button"
          disabled={!filled || busy}
          onClick={() => {
            setAdmin("");
            setNext("");
            setAgain("");
            setMessage(null);
          }}
        >
          Cancel
        </button>
        <button
          className="save-company-settings"
          type="button"
          disabled={busy || !admin || !next || !again}
          onClick={() => void save()}
        >
          {busy && <i />}Change password
        </button>
      </footer>
    </>
  );
}
