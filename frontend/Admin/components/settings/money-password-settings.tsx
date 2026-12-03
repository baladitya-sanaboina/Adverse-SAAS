"use client";

/*
 * Change the Admin dashboard's "Show amounts" password (owner request 2026-12-02). The Admin
 * confirms with their own login password; the server checks it and keeps the new one as a hash.
 * Shown in Settings -> Security with the same fields and footer as the other settings tabs (owner
 * feedback 2026-12-03: the first version looked out of place, and sat inside the settings form).
 * Redesigned the same day (owner: "security UI marchei"): a note on what it protects, then two
 * groups with show / hide buttons and live checks, like My Profile -> Security.
 */
import { useState } from "react";
import { Eye, EyeOff, KeyRound, LockKeyhole, ShieldCheck } from "lucide-react";
import { api, errorText } from "@/lib/production/client";
import "@/styles/profile.css";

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
      <div className="money-password">
        <div className="money-password-note">
          <i aria-hidden="true">
            <ShieldCheck />
          </i>
          <div>
            <strong>Show amounts password</strong>
            <p>
              Amounts on the dashboard stay hidden until this password is entered: revenue, payments and pay. Use a
              password only you and the people you trust know; it is different from your login password.
            </p>
          </div>
        </div>
        <section className="money-password-group" aria-labelledby="money-password-who">
          <header>
            <KeyRound aria-hidden="true" />
            <div>
              <h4 id="money-password-who">Confirm it&apos;s you</h4>
              <p>Your own login password.</p>
            </div>
          </header>
          <div className="company-settings-fields">
            <label className="wide">
              <span>Your login password</span>
              <PasswordInput
                value={admin}
                onChange={setAdmin}
                autoComplete="current-password"
                label="your login password"
              />
            </label>
          </div>
        </section>
        <section className="money-password-group" aria-labelledby="money-password-new">
          <header>
            <LockKeyhole aria-hidden="true" />
            <div>
              <h4 id="money-password-new">New show amounts password</h4>
              <p>At least 4 characters.</p>
            </div>
          </header>
          <div className="company-settings-fields">
            <label>
              <span>New password</span>
              <PasswordInput value={next} onChange={setNext} autoComplete="new-password" label="the new password" />
              {next && (
                <span className={`profile-strength ${next.trim().length < 4 ? "weak" : "strong"}`}>
                  {next.trim().length < 4 ? "Use at least 4 characters" : "Long enough"}
                </span>
              )}
            </label>
            <label>
              <span>New password again</span>
              <PasswordInput
                value={again}
                onChange={setAgain}
                autoComplete="new-password"
                label="the new password again"
              />
              {again && (
                <span className={`profile-strength ${again === next ? "strong" : "weak"}`}>
                  {again === next ? "Both match" : "Does not match yet"}
                </span>
              )}
            </label>
          </div>
        </section>
        {message && (
          <p className={`money-password-message${message.ok ? " ok" : ""}`} role="status">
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

function PasswordInput({
  value,
  onChange,
  autoComplete,
  label,
}: {
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
  label: string;
}) {
  const [shown, setShown] = useState(false);
  return (
    <span className="profile-password-input">
      <input
        type={shown ? "text" : "password"}
        autoComplete={autoComplete}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => event.key === "Enter" && event.preventDefault()}
      />
      <button type="button" aria-label={`${shown ? "Hide" : "Show"} ${label}`} onClick={() => setShown(!shown)}>
        {shown ? <EyeOff /> : <Eye />}
      </button>
    </span>
  );
}
