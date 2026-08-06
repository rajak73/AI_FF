"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { SavedJobEntry, listSavedJobs, unsaveJob } from "@/lib/api-client";

export default function SavedJobsPage() {
  const [items, setItems] = useState<SavedJobEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    (async () => {
      try {
        setItems(await listSavedJobs());
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load saved jobs.");
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  async function handleRemove(jobId: string) {
    try {
      await unsaveJob(jobId);
      setItems((prev) => prev.filter((item) => item.job.id !== jobId));
    } catch {
      // Non-critical — leave the list as-is if the request fails.
    }
  }

  return (
    <main className="mx-auto max-w-3xl px-6 py-10 flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">Saved jobs</h1>

      {error && <p className="text-sm text-red-600">{error}</p>}
      {loading && <p className="text-sm text-gray-500">Loading...</p>}

      <div className="flex flex-col gap-3">
        {items.map((item) => (
          <div key={item.job.id} className="rounded-md border border-gray-200 p-4">
            <div className="flex items-baseline justify-between">
              <h2 className="font-medium">{item.job.title}</h2>
              <span className="text-xs text-gray-500">
                Saved {new Date(item.saved_at).toLocaleDateString()}
              </span>
            </div>
            <p className="text-sm text-gray-600">
              {item.job.location.join(", ") || "Location not specified"} · {item.job.remote_type}
            </p>
            <div className="mt-2 flex gap-3 text-sm">
              <Link href={`/jobs/${item.job.id}`} className="text-gray-900 underline">
                View details
              </Link>
              {item.job.apply_url && (
                <a
                  href={item.job.apply_url}
                  target="_blank"
                  rel="noreferrer"
                  className="text-gray-900 underline"
                >
                  View & apply
                </a>
              )}
              <button
                type="button"
                className="text-red-600 underline"
                onClick={() => handleRemove(item.job.id)}
              >
                Remove
              </button>
            </div>
          </div>
        ))}
        {!loading && items.length === 0 && (
          <p className="text-sm text-gray-500">No saved jobs yet.</p>
        )}
      </div>
    </main>
  );
}
