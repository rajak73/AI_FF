import { Match, MatchBucket } from "@/lib/api-client";

// Shared with app/jobs/page.tsx and app/jobs/[id]/page.tsx — the fit
// score badge + "why this score" explanation rendering used to live inline
// in jobs/page.tsx; factored out here once the job detail page needed the
// same rendering too.

const BUCKET_STYLES: Record<MatchBucket, string> = {
  strong: "bg-green-100 text-green-700",
  good: "bg-blue-100 text-blue-700",
  stretch: "bg-amber-100 text-amber-700",
  weak: "bg-gray-100 text-gray-600",
};

export function BucketBadge({ bucket, score }: { bucket: MatchBucket; score: number }) {
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-medium ${BUCKET_STYLES[bucket]}`}>
      {Math.round(score)}% · {bucket}
    </span>
  );
}

export function ExplanationPanel({ match }: { match: Match | null | undefined }) {
  const skills = match?.breakdown_json.skills;
  const eligibility = match?.breakdown_json.eligibility;
  return (
    <div className="mt-3 rounded-md bg-gray-50 p-3 text-sm">
      {match?.breakdown_json.eligibility_gap && (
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
