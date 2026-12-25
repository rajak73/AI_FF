"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  FeedItem,
  Job,
  MatchBucket,
  getFeed,
  listJobs,
  saveJob,
  unsaveJob,
} from "@/lib/api-client";
import { BucketBadge, ExplanationPanel } from "@/components/JobMatch";

const JOB_TYPES = [
  { value: "", label: "All types" },
  { value: "full_time", label: "Full-time" },
  { value: "internship", label: "Internship" },
  { value: "part_time", label: "Part-time" },
  { value: "apprenticeship", label: "Apprenticeship" },
];

const BUCKET_OPTIONS: { value: MatchBucket | ""; label: string }[] = [
  { value: "", label: "All fits" },
  { value: "strong", label: "Strong fit" },
  { value: "good", label: "Good fit" },
  { value: "stretch", label: "Stretch" },
  { value: "weak", label: "Weak fit" },
];

export default function JobsPage() {
  const [isAuthed, setIsAuthed] = useState(false);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [feedItems, setFeedItems] = useState<FeedItem[]>([]);
  const [total, setTotal] = useState(0);
  const [keyword, setKeyword] = useState("");
  const [location, setLocation] = useState("");
  const [jobType, setJobType] = useState("");
  const [bucket, setBucket] = useState<MatchBucket | "">("");
  const [expandedJobId, setExpandedJobId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setIsAuthed(typeof window !== "undefined" && !!localStorage.getItem("access_token"));
  }, []);

  // `more` appends the next page instead of starting the list again.
  async function search(more = false) {
    setLoading(true);
    setError(null);
    try {
      if (isAuthed) {
        const offset = more ? feedItems.length : 0;
        const result = await getFeed({ bucket: bucket || undefined, offset });
        setFeedItems(more ? [...feedItems, ...result.items] : result.items);
        setTotal(result.total);
      } else {
        const offset = more ? jobs.length : 0;
        const result = await listJobs({
          keyword: keyword || undefined,
          location: location || undefined,
          job_type: jobType || undefined,
          offset,
        });
        setJobs(more ? [...jobs, ...result.items] : result.items);
        setTotal(result.total);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load jobs.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isAuthed]);

  async function toggleSave(item: FeedItem) {
    try {
      if (item.is_saved) {
        await unsaveJob(item.job.id);
      } else {
        await saveJob(item.job.id);
      }
      setFeedItems((items) =>
        items.map((i) => (i.job.id === item.job.id ? { ...i, is_saved: !i.is_saved } : i))
      );
    } catch {
      // Non-critical — leave state as-is if the request fails.
    }
  }

  const shown = isAuthed ? feedItems.length : jobs.length;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10 flex flex-col gap-6">
      <h1 className="text-2xl font-semibold">{isAuthed ? "Your feed" : "Jobs"}</h1>

      {isAuthed ? (
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            search();
          }}
        >
          <select
            className="rounded-md border border-gray-300 px-3 py-2"
            value={bucket}
            onChange={(e) => setBucket(e.target.value as MatchBucket | "")}
          >
            {BUCKET_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button type="submit" className="rounded-md bg-gray-900 px-5 py-2 text-white">
            Filter
          </button>
        </form>
      ) : (
        <form
          className="flex flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            search();
          }}
        >
          <input
            className="flex-1 min-w-40 rounded-md border border-gray-300 px-3 py-2"
            placeholder="Keyword (title)"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
          <input
            className="flex-1 min-w-40 rounded-md border border-gray-300 px-3 py-2"
            placeholder="Location"
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
          <select
            className="rounded-md border border-gray-300 px-3 py-2"
            value={jobType}
            onChange={(e) => setJobType(e.target.value)}
          >
            {JOB_TYPES.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          <button type="submit" className="rounded-md bg-gray-900 px-5 py-2 text-white">
            Search
          </button>
        </form>
      )}

      {error && <p className="text-sm text-red-600">{error}</p>}
      {!loading && <p className="text-sm text-gray-500">{total} jobs found</p>}

      <div className="flex flex-col gap-3">
        {isAuthed
          ? feedItems.map((item) => (
              <div key={item.job.id} className="rounded-md border border-gray-200 p-4">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="font-medium">{item.job.title}</h2>
                      {item.is_new && (
                        <span className="rounded bg-purple-100 px-1.5 py-0.5 text-xs text-purple-700">
                          new
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-gray-600">
                      {item.job.location.join(", ") || "Location not specified"} ·{" "}
                      {item.job.remote_type}
                    </p>
                  </div>
                  {item.match && <BucketBadge bucket={item.match.bucket} score={item.match.score} />}
                </div>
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
                  {item.match && (
                    <button
                      type="button"
                      className="text-gray-600 underline"
                      onClick={() =>
                        setExpandedJobId(expandedJobId === item.job.id ? null : item.job.id)
                      }
                    >
                      {expandedJobId === item.job.id ? "Hide details" : "Why this score?"}
                    </button>
                  )}
                  <button type="button" className="text-gray-600 underline" onClick={() => toggleSave(item)}>
                    {item.is_saved ? "Saved" : "Save"}
                  </button>
                </div>
                {expandedJobId === item.job.id && <ExplanationPanel match={item.match} />}
              </div>
            ))
          : jobs.map((job) => (
              <div key={job.id} className="rounded-md border border-gray-200 p-4">
                <div className="flex items-baseline justify-between">
                  <h2 className="font-medium">{job.title}</h2>
                  <span className="text-xs text-gray-500">{job.job_type.replace("_", " ")}</span>
                </div>
                <p className="text-sm text-gray-600">
                  {job.location.join(", ") || "Location not specified"} · {job.remote_type}
                </p>
                <div className="mt-2 flex gap-3 text-sm">
                  <Link href={`/jobs/${job.id}`} className="text-gray-900 underline">
                    View details
                  </Link>
                  {job.apply_url && (
                    <a
                      href={job.apply_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-gray-900 underline"
                    >
                      View & apply
                    </a>
                  )}
                </div>
              </div>
            ))}
        {!loading && shown === 0 && (
          <p className="text-sm text-gray-500">No jobs match your filters yet.</p>
        )}
        {shown > 0 && shown < total && (
          <button
            type="button"
            onClick={() => search(true)}
            disabled={loading}
            className="self-center rounded-md border border-gray-300 px-5 py-2 text-sm disabled:opacity-50"
          >
            {loading ? "Loading..." : `Show more (${shown} of ${total})`}
          </button>
        )}
      </div>
    </main>
  );
}
