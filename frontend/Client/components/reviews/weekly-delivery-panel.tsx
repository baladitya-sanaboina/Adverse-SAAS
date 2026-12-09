"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ExternalLink } from "lucide-react";
import { Panel, PanelHead } from "@/components/dashboard/role-dashboard-ui";
import { useLiveRefresh } from "@/lib/realtime";
import { api, errorText } from "./changes-panel";

type WeeklyVideo = {
  id: string;
  title: string;
  delivered_on: string | null;
  published_on: string | null;
  video_url: string | null;
  instagram_post_url: string | null;
  youtube_post_url: string | null;
};

type WeeklyDelivery = {
  start: string;
  end: string;
  delivered: number;
  published: number;
  pending_approvals: number;
  package_remaining: number | null;
  items: WeeklyVideo[];
};

const formatDate = (date: string) =>
  new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" }).format(new Date(`${date}T00:00:00`));

export function DeliveryLink({ href, children }: { href?: string | null; children: string }) {
  if (!href || !/^https?:\/\//i.test(href)) return null;
  return (
    <a className="production-upload" href={href} target="_blank" rel="noreferrer">
      <ExternalLink /> {children}
    </a>
  );
}

export function WeeklyDeliveryPanel() {
  const [previous, setPrevious] = useState(false);
  const [data, setData] = useState<{ previous: boolean; summary: WeeklyDelivery } | null>(null);
  const [error, setError] = useState("");
  const requestId = useRef(0);
  const load = useCallback(async () => {
    const id = ++requestId.current;
    try {
      const summary = await api<WeeklyDelivery>(`/api/client-portal/reviews/weekly?previous=${previous}`);
      if (id !== requestId.current) return;
      setData({ previous, summary });
      setError("");
    } catch (reason) {
      if (id !== requestId.current) return;
      setError(errorText(reason, "Could not load the weekly delivery summary."));
    }
  }, [previous]);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);
  useLiveRefresh(["task.", "calendar."], () => void load());

  const summary = data?.previous === previous ? data.summary : null;
  return (
    <Panel>
      <PanelHead
        eyebrow="DELIVERY"
        title="Weekly summary"
        aside={
          <div className="production-inline-actions" aria-label="Summary week">
            <button
              type="button"
              className="production-upload"
              aria-pressed={!previous}
              onClick={() => setPrevious(false)}
            >
              This week
            </button>
            <button
              type="button"
              className="production-upload"
              aria-pressed={previous}
              onClick={() => setPrevious(true)}
            >
              Last week
            </button>
          </div>
        }
      />
      {error && (
        <div className="management-form-message" role="alert">
          {error}
        </div>
      )}
      {summary ? (
        <div className="production-panel-body">
          <p className="production-muted">
            {formatDate(summary.start)} – {formatDate(summary.end)}
          </p>
          <dl className="production-facts">
            <div>
              <dt>Delivered</dt>
              <dd>{summary.delivered}</dd>
            </div>
            <div>
              <dt>Published</dt>
              <dd>{summary.published}</dd>
            </div>
            <div>
              <dt>Waiting for your approval now</dt>
              <dd>{summary.pending_approvals}</dd>
            </div>
            {summary.package_remaining !== null && (
              <div>
                <dt>Package videos left this month</dt>
                <dd>{summary.package_remaining}</dd>
              </div>
            )}
          </dl>
          {summary.items.length === 0 ? (
            <p className="production-muted">No deliveries or posts recorded for this week.</p>
          ) : (
            <ul className="production-list">
              {summary.items.map((item) => (
                <li key={item.id}>
                  <div>
                    <strong>{item.title}</strong>
                    {item.delivered_on && <p>Delivered {formatDate(item.delivered_on)}</p>}
                    {item.published_on && <p>Published {formatDate(item.published_on)}</p>}
                    <div className="production-inline-actions">
                      <DeliveryLink href={item.video_url}>Final video</DeliveryLink>
                      <DeliveryLink href={item.instagram_post_url}>Instagram</DeliveryLink>
                      <DeliveryLink href={item.youtube_post_url}>YouTube</DeliveryLink>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        !error && <p className="production-muted">Loading deliveries…</p>
      )}
    </Panel>
  );
}
