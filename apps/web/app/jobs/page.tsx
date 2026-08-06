"use client";

import { useEffect, useState } from "react";
import {
  FeedItem,
  Job,
  MatchBucket,
  getFeed,
  listJobs,
  saveJob,
  unsaveJob,
} from "@/lib/api-client";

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

const BUCKET_STYLES: Record<MatchBucket, string> = {
  strong: "bg-green-100 text-green-700",
  good: "bg-blue-100 text-blue-700",
  stretch: "bg-amber-100 text-amber-700",
  weak: "bg-gray-100 text-gray-600",
};

function BucketBadge({ bucket, score }: { bucket: MatchBucket; score: number }) {
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium ${BUCKET_STYLES[bucket]}`}>
      {Math.round(score)}% · {bucket}
    </span>
  );
}

function ExplanationPanel({ item }: { item: FeedItem }) {
  const skills = item.match?.breakdown_json.skills;
  const eligibility = item.match?.breakdown_json.eligibility;
  return (
    <div className="mt-3 rounded-md bg-gray-50 p-3 text-sm">
      {item.match?.breakdown_json.eligibility_gap && (
        <p className="mb-2 text-amber-700">
          This role has a hard requirement your profile doesn&apos;t currently meet — you can
          still apply, we just want you to know going in.
        </p>
      )}
      {skills && (
        <>
          {skills.matched_skills.length > 0 && (
            <p className="mb-1">
              <span className="font-medium">Skills you have: </span>
              {skills.matched_skills.join(", ")}
            </p>
          )}
          {skills.missing_skills.length > 0 && (
            <p>
              <span className="font-medium">Skills to build: </span>
              {skills.missing_skills.slice(0, 5).join(", ")}
            </p>
          )}
        </>
      )}
      {eligibility && eligibility.failed_hard.length > 0 && (
        <p className="mt-1 text-amber-700">Not yet met: {eligibility.failed_hard.join(", ")}</p>
      )}
    </div>
  );
}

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

  async function search() {
    setLoading(true);
    setError(null);
    try {
      if (isAuthed) {
        const result = await getFeed({ bucket: bucket || undefined });
        setFeedItems(result.items);
        setTotal(result.total);
      } else {
        const result = await listJobs({
          keyword: keyword || undefined,
          location: location || undefined,
          job_type: jobType || undefined,
        });
        setJobs(result.items);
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
                {expandedJobId === item.job.id && <ExplanationPanel item={item} />}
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
                {job.apply_url && (
                  <a
                    href={job.apply_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-2 inline-block text-sm text-gray-900 underline"
                  >
                    View & apply
                  </a>
                )}
              </div>
            ))}
        {!loading && (isAuthed ? feedItems.length === 0 : jobs.length === 0) && (
          <p className="text-sm text-gray-500">No jobs match your filters yet.</p>
        )}
      </div>
    </main>
  );
}
