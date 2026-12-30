"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { NotificationItem, listNotifications } from "@/lib/api-client";

const PAGE_SIZE = 20;

const CHANNEL_LABELS: Record<NotificationItem["channel"], string> = {
  email: "email",
  push: "push",
  whatsapp: "WhatsApp",
};

interface DigestJob {
  job_id: string;
  job_title: string;
  score: number;
}

// One alert is stored once per channel it went out on; show it once.
interface Alert {
  key: string;
  first: NotificationItem;
  channels: NotificationItem["channel"][];
  failed: boolean;
}

function groupAlerts(items: NotificationItem[]): Alert[] {
  const alerts = new Map<string, Alert>();
  for (const item of items) {
    const key = `${item.kind}|${item.job_id ?? ""}|${JSON.stringify(item.payload)}`;
    const alert = alerts.get(key);
    if (alert) {
      alert.channels.push(item.channel);
      alert.failed = alert.failed && item.status === "failed";
    } else {
      alerts.set(key, { key, first: item, channels: [item.channel], failed: item.status === "failed" });
    }
  }
  return [...alerts.values()];
}

function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function digestJobs(value: unknown): DigestJob[] {
  return Array.isArray(value) ? (value as DigestJob[]) : [];
}

function JobLink({ id, title }: { id: string | null; title: string }) {
  if (!id) return <span>{title || "A job"}</span>;
  return (
    <Link href={`/jobs/${id}`} className="text-gray-900 underline">
      {title || "View job"}
    </Link>
  );
}

function AlertBody({ item }: { item: NotificationItem }) {
  const p = item.payload;
  if (item.kind === "strong_match") {
    return (
      <p className="text-sm">
        New strong match: <JobLink id={item.job_id} title={text(p.job_title)} />
      </p>
    );
  }
  if (item.kind === "deadline_t3" || item.kind === "deadline_t1") {
    const deadline = text(p.deadline);
    return (
      <p className="text-sm">
        {item.kind === "deadline_t1" ? "A saved job closes tomorrow" : "A saved job closes in 3 days"}:{" "}
        <JobLink id={item.job_id} title={text(p.job_title)} />
        {deadline && (
          <span className="text-gray-500"> ({new Date(deadline).toLocaleDateString()})</span>
        )}
      </p>
    );
  }
  const strong = digestJobs(p.strong);
  const good = digestJobs(p.good);
  return (
    <div className="flex flex-col gap-2 text-sm">
      <p>
        Digest: {strong.length + good.length} {strong.length + good.length === 1 ? "match" : "matches"} ({strong.length}{" "}
        strong, {good.length} good)
      </p>
      {[...strong, ...good].length > 0 && (
        <ul className="ml-4 list-disc">
          {[...strong, ...good].map((job) => (
            <li key={job.job_id}>
              <JobLink id={job.job_id} title={job.job_title} />{" "}
              <span className="text-gray-500">({strong.includes(job) ? "strong" : "good"})</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function AlertsPage() {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        const page = await listNotifications({ limit: PAGE_SIZE, offset: 0 });
        setItems(page.items);
        setTotal(page.total);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load your alerts.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  async function showOlder() {
    setLoading(true);
    try {
      const page = await listNotifications({ limit: PAGE_SIZE, offset: items.length });
      setItems((prev) => [...prev, ...page.items]);
      setTotal(page.total);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load older alerts.");
    } finally {
      setLoading(false);
    }
  }

  const alerts = groupAlerts(items);

  return (
    <main className="mx-auto max-w-3xl px-6 py-10 flex flex-col gap-6">
      <div className="flex items-baseline justify-between">
        <h1 className="text-2xl font-semibold">Your alerts</h1>
        <Link href="/profile" className="text-sm text-gray-600 underline">
          Alert settings
        </Link>
      </div>

      {error && <p className="text-sm text-red-600">{error}</p>}

      <div className="flex flex-col gap-3">
        {alerts.map((alert) => (
          <div key={alert.key} className="rounded-md border border-gray-200 p-4 flex flex-col gap-1">
            <AlertBody item={alert.first} />
            <p className="text-xs text-gray-500">
              {new Date(alert.first.created_at).toLocaleString()} · by{" "}
              {alert.channels.map((c) => CHANNEL_LABELS[c]).join(", ")}
              {alert.failed && <span className="text-red-600"> · not delivered</span>}
            </p>
          </div>
        ))}
        {!loading && !error && alerts.length === 0 && (
          <p className="text-sm text-gray-500">
            No alerts yet. Strong matches, digests and deadline reminders will show up here.
          </p>
        )}
      </div>

      {loading && <p className="text-sm text-gray-500">Loading...</p>}
      {!loading && items.length < total && (
        <button
          type="button"
          onClick={showOlder}
          className="self-start rounded-md border border-gray-300 px-5 py-2 text-sm"
        >
          Show older alerts
        </button>
      )}
    </main>
  );
}
