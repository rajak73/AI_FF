"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ConfidenceBadge } from "@/components/ConfidenceBadge";
import {
  ResumeDraft,
  getProfile,
  savePreferences,
  saveProfile,
  uploadResume,
} from "@/lib/api-client";

const STEPS = ["Your skills", "What you want", "Your feed"];

const JOB_TYPES = [
  { value: "internship", label: "Internship" },
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
];

const splitList = (text: string) =>
  text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);

// Three short steps for a new account: skills (from a resume or typed in),
// preferences, then the feed. Everything here can be refined later on /profile.
export default function OnboardingPage() {
  const router = useRouter();
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState<ResumeDraft | null>(null);
  const [skills, setSkills] = useState("");
  const [roles, setRoles] = useState("");
  const [locations, setLocations] = useState("");
  const [jobTypes, setJobTypes] = useState(["internship", "full_time"]);
  const [remoteOk, setRemoteOk] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Onboarding writes a whole profile, so it is only for empty ones.
  useEffect(() => {
    getProfile()
      .then((profile) => profile.profile_strength > 0 && router.replace("/profile"))
      .catch(() => {});
  }, [router]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  function handleResume(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    run(async () => {
      const parsed = await uploadResume(file);
      setDraft(parsed);
      setSkills(parsed.skills.value.join(", "));
    });
  }

  const saveSkills = () =>
    run(async () => {
      await saveProfile({
        full_name: draft?.full_name.value ?? null,
        education: draft?.education.value ?? [],
        experience: [],
        projects: draft?.projects.value ?? [],
        certifications: draft?.certifications.value ?? [],
        languages: draft?.languages.value ?? [],
        skills: splitList(skills).map((name) => ({
          name,
          proficiency: "beginner",
          evidence_type: "none",
        })),
        resume_ref: draft?.resume_ref ?? null,
      });
      setStep(1);
    });

  const savePrefs = () =>
    run(async () => {
      await savePreferences({
        role_families: splitList(roles),
        locations: splitList(locations),
        remote_ok: remoteOk,
        job_types: jobTypes,
        relocate_ok: false,
      });
      setStep(2);
    });

  const toggleJobType = (value: string) =>
    setJobTypes((types) =>
      types.includes(value) ? types.filter((t) => t !== value) : [...types, value]
    );

  const input = "rounded-md border border-gray-300 px-3 py-2";
  const primary = "self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50";

  return (
    <main className="mx-auto flex max-w-xl flex-col gap-6 px-6 py-10">
      <ol className="flex gap-4 text-sm">
        {STEPS.map((label, i) => (
          <li
            key={label}
            aria-current={i === step ? "step" : undefined}
            className={i === step ? "font-medium text-gray-900" : "text-gray-400"}
          >
            {i + 1}. {label}
          </li>
        ))}
      </ol>

      {step === 0 && (
        <section className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold">What can you do?</h1>
          <p className="text-sm text-gray-600">
            Upload your resume (PDF or DOCX, up to 5 MB) and we&apos;ll pick out your skills, or
            just type them in.
          </p>
          <input type="file" accept=".pdf,.docx" onChange={handleResume} disabled={busy} />
          <label className="text-sm text-gray-600" htmlFor="skills">
            Skills, separated by commas
            {draft && <ConfidenceBadge confidence={draft.skills.confidence} />}
          </label>
          <textarea
            id="skills"
            rows={3}
            className={input}
            placeholder="Python, SQL, React"
            value={skills}
            onChange={(e) => setSkills(e.target.value)}
          />
          <button
            type="button"
            onClick={saveSkills}
            disabled={busy || splitList(skills).length === 0}
            className={primary}
          >
            {busy ? "Saving..." : "Continue"}
          </button>
        </section>
      )}

      {step === 1 && (
        <section className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold">What are you looking for?</h1>
          <input
            className={input}
            aria-label="Roles"
            placeholder="Roles, e.g. engineering, data, design"
            value={roles}
            onChange={(e) => setRoles(e.target.value)}
          />
          <input
            className={input}
            aria-label="Locations"
            placeholder="Cities, e.g. Bengaluru, Pune"
            value={locations}
            onChange={(e) => setLocations(e.target.value)}
          />
          <fieldset className="flex flex-wrap gap-4 text-sm">
            <legend className="mb-1 text-gray-600">Job types</legend>
            {JOB_TYPES.map(({ value, label }) => (
              <label key={value} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={jobTypes.includes(value)}
                  onChange={() => toggleJobType(value)}
                />
                {label}
              </label>
            ))}
          </fieldset>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={remoteOk} onChange={(e) => setRemoteOk(e.target.checked)} />
            Open to remote roles
          </label>
          <div className="flex gap-3">
            <button type="button" onClick={savePrefs} disabled={busy} className={primary}>
              {busy ? "Saving..." : "Continue"}
            </button>
            <button type="button" onClick={() => setStep(2)} className="text-sm text-gray-600 underline">
              Skip for now
            </button>
          </div>
        </section>
      )}

      {step === 2 && (
        <section className="flex flex-col gap-3">
          <h1 className="text-2xl font-semibold">You&apos;re all set</h1>
          <p className="text-sm text-gray-600">
            We&apos;re scoring live jobs against your skills now, and matches show up in your feed
            as soon as they&apos;re ready. Add education, projects and experience on your profile
            for sharper matches.
          </p>
          <div className="flex gap-3">
            <Link href="/jobs" className="rounded-md bg-gray-900 px-5 py-2 text-white">
              See my feed
            </Link>
            <Link href="/profile" className="rounded-md border border-gray-300 px-5 py-2">
              Complete profile
            </Link>
          </div>
        </section>
      )}

      {error && <p className="text-sm text-red-600">{error}</p>}
    </main>
  );
}
