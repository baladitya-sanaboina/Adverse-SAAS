"use client";

/*
 * Change the Admin dashboard's "Show amounts" password (owner request 2026-12-02). The Admin
 * confirms with their own login password; the server checks it and keeps the new one as a hash.
 */
import { useState, type FormEvent } from "react";
import { KeyRound, LockKeyhole, RefreshCw } from "lucide-react";
import { api, errorText } from "@/lib/production/client";

export function MoneyPasswordSettings() {
  const [admin, setAdmin] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  async function save(event: FormEvent) {
    event.preventDefault();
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
      setMessage({ ok: true, text: "✓ Show amounts password changed." });
    } catch (requestError) {
      setMessage({ ok: false, text: errorText(requestError, "Could not change the password.") });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="money-password-card" onSubmit={(event) => void save(event)} noValidate>
      <header>
        <LockKeyhole aria-hidden="true" />
        <div>
          <h3>Show amounts password</h3>
          <p>The password the dashboard asks for before it shows money. Confirm with your login password.</p>
        </div>
      </header>
      <div className="money-password-fields">
        <label>
          <span>Your login password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={admin}
            onChange={(event) => setAdmin(event.target.value)}
          />
        </label>
        <label>
          <span>New show amounts password</span>
          <input
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(event) => setNext(event.target.value)}
          />
        </label>
        <label>
          <span>New password again</span>
          <input
            type="password"
            autoComplete="new-password"
            value={again}
            onChange={(event) => setAgain(event.target.value)}
          />
        </label>
      </div>
      {message && (
        <p className={`money-password-message${message.ok ? " ok" : ""}`} role="status">
          {message.text}
        </p>
      )}
      <button type="submit" className="management-primary-action" disabled={busy || !admin || !next || !again}>
        {busy ? <RefreshCw className="spin" /> : <KeyRound />} Change password
      </button>
    </form>
  );
}
