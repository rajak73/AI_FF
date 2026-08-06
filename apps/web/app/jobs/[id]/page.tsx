"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import Link from "next/link";
import { Job, Match, getJob, getJobMatch, listSavedJobs, saveJob, unsaveJob } from "@/lib/api-client";
import { BucketBadge, ExplanationPanel } from "@/components/JobMatch";

function formatCompensation(min: number | null, max: number | null): string | null {
  if (min == null && max == null) return null;
  if (min != null && max != null) return `${min.toLocaleString()} - ${max.toLocaleString()}`;
  if (min != null) return `${min.toLocaleString()}+`;
  return `Up to ${max!.toLocaleString()}`;
}

export default function JobDetailPage() {
  const params = useParams();
  const jobId = typeof params.id === "string" ? params.id : Array.isArray(params.id) ? params.id[0] : "";

  const [isAuthed, setIsAuthed] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [match, setMatch] = useState<Match | null>(null);
  const [isSaved, setIsSaved] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setIsAuthed(typeof window !== "undefined" && !!localStorage.getItem("access_token"));
  }, []);

  useEffect(() => {
    if (!jobId) return;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const jobResult = await getJob(jobId);
        setJob(jobResult);

        if (isAuthed) {
          // Fit score/explanation and saved status are best-effort — a job
          // can legitimately have no computed match yet, and that shouldn't
          // block rendering the job itself.
          const [matchResult, savedResult] = await Promise.allSettled([
            getJobMatch(jobId),
            listSavedJobs(),
          ]);
          setMatch(matchResult.status === "fulfilled" ? matchResult.value : null);
          if (savedResult.status === "fulfilled") {
            setIsSaved(savedResult.value.some((entry) => entry.job.id === jobId));
          }
        } else {
          setMatch(null);
          setIsSaved(false);
        }
      } catch (err) {
        setJob(null);
        setError(err instanceof Error ? err.message : "Failed to load job.");
      } finally {
        setLoading(false);
      }
    })();
  }, [jobId, isAuthed]);

  async function toggleSave() {
    if (!job) return;
    try {
      if (isSaved) {
        await unsaveJob(job.id);
      } else {
        await saveJob(job.id);
      }
      setIsSaved((prev) => !prev);
    } catch {
      // Non-critical — leave state as-is if the request fails.
    }
  }

  const compensation = job ? formatCompensation(job.compensation_min, job.compensation_max) : null;

  return (
    <main className="mx-auto max-w-3xl px-6 py-10 flex flex-col gap-6">
      <Link href="/jobs" className="text-sm text-gray-600 underline">
        &larr; Back to jobs
      </Link>

      {loading && <p className="text-sm text-gray-500">Loading...</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}

      {!loading && job && (
        <div className="flex flex-col gap-4">
          <div>
            <div className="flex items-start justify-between gap-2">
              <div>
                <h1 className="text-2xl font-semibold">{job.title}</h1>
                <p className="mt-1 text-sm text-gray-600">
                  {job.location.join(", ") || "Location not specified"} · {job.remote_type} ·{" "}
                  {job.job_type.replace("_", " ")}
                </p>
              </div>
              {match && <BucketBadge bucket={match.bucket} score={match.score} />}
            </div>
            {compensation && (
              <p className="mt-2 text-sm text-gray-700">Compensation: {compensation}</p>
            )}
          </div>

          {match && <ExplanationPanel match={match} />}

          <div>
            <h2 className="mb-2 font-medium">Description</h2>
            <p className="whitespace-pre-wrap text-sm text-gray-700">{job.description_raw}</p>
          </div>

          {job.responsibilities.length > 0 && (
            <div>
              <h2 className="mb-2 font-medium">Responsibilities</h2>
              <ul className="list-disc pl-5 text-sm text-gray-700">
                {job.responsibilities.map((responsibility, i) => (
                  <li key={i}>{responsibility}</li>
                ))}
              </ul>
            </div>
          )}

          <div className="flex gap-3 text-sm">
            {isAuthed && (
              <button
                type="button"
                className="rounded-md border border-gray-300 px-4 py-2 text-gray-900"
                onClick={toggleSave}
              >
                {isSaved ? "Saved" : "Save"}
              </button>
            )}
            {job.apply_url && (
              <a
                href={job.apply_url}
                target="_blank"
                rel="noreferrer"
                className="rounded-md bg-gray-900 px-4 py-2 text-white"
              >
                Apply
              </a>
            )}
          </div>
        </div>
      )}

      {!loading && !error && !job && <p className="text-sm text-gray-500">Job not found.</p>}
    </main>
  );
}
