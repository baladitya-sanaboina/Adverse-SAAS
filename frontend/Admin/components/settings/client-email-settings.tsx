"use client";

/*
 * Client emails on or off (owner request 2026-12-03): the Admin can stop notification emails for
 * chosen clients. Their bell and Adverse mailbox still get everything; only the outside email
 * (Gmail) is skipped. Saved at once, apart from the rest of the settings form.
 */
import { useEffect, useState } from "react";
import { api, errorText } from "@/lib/production/client";
import { Toast } from "@loopless-shared/feedback/toast";

type Row = { id: string; name: string; code: string; email: string | null; emails_on: boolean };

export function ClientEmailSettings() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    let live = true;
    api<{ items: Row[] }>("/api/company/client-mail-settings")
      .then((data) => {
        if (live) setRows(data.items);
      })
      .catch((requestError: unknown) => {
        if (live) setNotice(errorText(requestError, "Could not load the clients."));
      });
    return () => {
      live = false;
    };
  }, []);

  async function change(row: Row, on: boolean) {
    setBusy(row.id);
    try {
      const data = await api<{ items: Row[] }>("/api/company/client-mail-settings", {
        method: "PUT",
        json: { client_id: row.id, emails_on: on },
      });
      setRows(data.items);
      setNotice(on ? `${row.name} gets notification emails again.` : `${row.name} no longer gets notification emails.`);
    } catch (requestError) {
      setNotice(errorText(requestError, "Could not change the setting."));
    } finally {
      setBusy(null);
    }
  }

  const term = search.trim().toLowerCase();
  const shown = (rows ?? []).filter((row) => !term || `${row.name} ${row.code}`.toLowerCase().includes(term));
  const off = (rows ?? []).filter((row) => !row.emails_on).length;

  return (
    <>
      <Toast message={notice} onClose={() => setNotice("")} />
      <header className="settings-section-title">
        <div>
          <span>Company settings</span>
          <h3>Client emails</h3>
        </div>
        <p>
          Turn off notification emails for a client. They still see everything in their bell and Adverse mailbox; only
          the email to their Gmail stops.{off ? ` ${off} turned off.` : ""}
        </p>
      </header>
      {rows && rows.length > 8 && (
        <div className="company-settings-fields">
          <label className="wide">
            <span>Search clients</span>
            <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Name or code" />
          </label>
        </div>
      )}
      <div className="settings-switch-list">
        {rows === null && <p className="settings-empty">Loading clients…</p>}
        {rows?.length === 0 && <p className="settings-empty">No active clients yet.</p>}
        {shown.map((row) => (
          <label key={row.id}>
            <span>
              <b>{row.name}</b>
              <small>
                {row.code}
                {row.email ? ` · ${row.email}` : ""} · {row.emails_on ? "Emails on" : "Emails off"}
              </small>
            </span>
            <input
              type="checkbox"
              checked={row.emails_on}
              disabled={busy === row.id}
              onChange={(event) => void change(row, event.target.checked)}
            />
            <i />
          </label>
        ))}
      </div>
    </>
  );
}
