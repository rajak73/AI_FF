"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertChannels,
  AlertFrequency,
  ApiError,
  EducationEntry,
  ProfileStrength,
  ResumeDraft,
  SkillEntry,
  VerificationStatus,
  confirmInstitutionVerification,
  getAlertPreferences,
  getProfile,
  getProfileStrength,
  getVerificationStatus,
  putAlertPreferences,
  requestInstitutionVerification,
  saveProfile,
  savePreferences,
  uploadResume,
} from "@/lib/api-client";
import { ConfidenceBadge } from "@/components/ConfidenceBadge";

const ALERT_FREQUENCIES: { value: AlertFrequency; label: string }[] = [
  { value: "instant", label: "Instant (strong fits only)" },
  { value: "daily", label: "Daily digest" },
  { value: "weekly", label: "Weekly digest" },
  { value: "off", label: "Off" },
];

const ALERT_CHANNELS: { key: keyof AlertChannels; label: string }[] = [
  { key: "email", label: "Email" },
  { key: "push", label: "Push" },
  { key: "whatsapp", label: "WhatsApp" },
];

export default function ProfilePage() {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [fullName, setFullName] = useState("");
  const [education, setEducation] = useState<EducationEntry[]>([]);
  const [projectsText, setProjectsText] = useState("");
  const [certificationsText, setCertificationsText] = useState("");
  const [languagesText, setLanguagesText] = useState("");
  const [skills, setSkills] = useState<SkillEntry[]>([]);
  const [resumeRef, setResumeRef] = useState<string | null>(null);
  const [totalExperienceYears, setTotalExperienceYears] = useState<string>("");

  const [draftConfidence, setDraftConfidence] = useState<ResumeDraft | null>(null);
  const [strength, setStrength] = useState<ProfileStrength | null>(null);

  const [locations, setLocations] = useState("");
  const [roleFamilies, setRoleFamilies] = useState("");
  const [remoteOk, setRemoteOk] = useState(true);
  const [relocateOk, setRelocateOk] = useState(false);

  const [verification, setVerification] = useState<VerificationStatus | null>(null);

  const [institutionStep, setInstitutionStep] = useState<"email" | "code">("email");
  const [institutionEmail, setInstitutionEmail] = useState("");
  const [institutionCode, setInstitutionCode] = useState("");
  const [sendingInstitutionCode, setSendingInstitutionCode] = useState(false);
  const [verifyingInstitutionCode, setVerifyingInstitutionCode] = useState(false);
  const [institutionError, setInstitutionError] = useState<string | null>(null);

  const [alertFrequency, setAlertFrequency] = useState<AlertFrequency>("daily");
  const [alertChannels, setAlertChannels] = useState<AlertChannels>({
    email: true,
    push: false,
    whatsapp: false,
  });
  const [savingAlerts, setSavingAlerts] = useState(false);

  async function refreshStrength() {
    try {
      setStrength(await getProfileStrength());
    } catch {
      // Non-critical — the page still works without the strength meter.
    }
  }

  useEffect(() => {
    (async () => {
      try {
        const profile = await getProfile();
        setFullName(profile.full_name ?? "");
        setEducation(profile.education ?? []);
        setProjectsText((profile.projects ?? []).join("\n"));
        setCertificationsText((profile.certifications ?? []).join("\n"));
        setLanguagesText((profile.languages ?? []).join("\n"));
        setSkills(profile.skills ?? []);
        setResumeRef(profile.resume_ref ?? null);
        setTotalExperienceYears(
          profile.total_experience_years != null ? String(profile.total_experience_years) : ""
        );
        await refreshStrength();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load profile.");
      } finally {
        setLoading(false);
      }
      try {
        setVerification(await getVerificationStatus());
      } catch {
        // Non-critical — the page still works without the verification badge.
      }
      try {
        const prefs = await getAlertPreferences();
        setAlertFrequency(prefs.frequency);
        setAlertChannels(prefs.channels);
      } catch {
        // Non-critical — the alerts section falls back to defaults.
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleResumeUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      const draft = await uploadResume(file);
      setDraftConfidence(draft);
      if (draft.full_name.value) setFullName(draft.full_name.value);
      if (draft.education.value?.length) setEducation(draft.education.value);
      if (draft.projects.value?.length) setProjectsText(draft.projects.value.join("\n"));
      if (draft.certifications.value?.length)
        setCertificationsText(draft.certifications.value.join("\n"));
      if (draft.languages.value?.length) setLanguagesText(draft.languages.value.join("\n"));
      if (draft.skills.value?.length) {
        setSkills(
          draft.skills.value.map((name) => ({
            name,
            proficiency: "beginner",
            evidence_type: "none",
          }))
        );
      }
      setResumeRef(draft.resume_ref);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resume upload failed.");
    }
  }

  function addSkill() {
    setSkills([...skills, { name: "", proficiency: "beginner", evidence_type: "none" }]);
  }

  function updateSkill(index: number, patch: Partial<SkillEntry>) {
    setSkills(skills.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  }

  function removeSkill(index: number) {
    setSkills(skills.filter((_, i) => i !== index));
  }

  async function handleSaveProfile() {
    setSaving(true);
    setError(null);
    try {
      await saveProfile({
        full_name: fullName || null,
        education,
        experience: [],
        projects: projectsText.split("\n").map((s) => s.trim()).filter(Boolean),
        certifications: certificationsText.split("\n").map((s) => s.trim()).filter(Boolean),
        languages: languagesText.split("\n").map((s) => s.trim()).filter(Boolean),
        skills: skills.filter((s) => s.name.trim()),
        resume_ref: resumeRef,
        total_experience_years: totalExperienceYears ? Number(totalExperienceYears) : null,
      });
      setDraftConfidence(null);
      await refreshStrength();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save profile.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSavePreferences() {
    setError(null);
    try {
      await savePreferences({
        role_families: roleFamilies.split(",").map((s) => s.trim()).filter(Boolean),
        locations: locations.split(",").map((s) => s.trim()).filter(Boolean),
        remote_ok: remoteOk,
        job_types: [],
        relocate_ok: relocateOk,
      });
      await refreshStrength();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save preferences.");
    }
  }

  async function handleRequestInstitutionCode() {
    setSendingInstitutionCode(true);
    setInstitutionError(null);
    try {
      await requestInstitutionVerification(institutionEmail);
      setInstitutionStep("code");
    } catch (err) {
      if (err instanceof ApiError && err.detail === "domain_not_allowed") {
        setInstitutionError("This email domain isn't on our student list yet.");
      } else {
        setInstitutionError(err instanceof Error ? err.message : "Failed to send verification code.");
      }
    } finally {
      setSendingInstitutionCode(false);
    }
  }

  async function handleConfirmInstitutionCode() {
    setVerifyingInstitutionCode(true);
    setInstitutionError(null);
    try {
      const result = await confirmInstitutionVerification(institutionEmail, institutionCode);
      setVerification((prev) =>
        prev ? { ...prev, institution_verified: result.institution_verified } : prev
      );
    } catch (err) {
      setInstitutionError(
        err instanceof Error ? err.message : "Invalid or expired code. Please try again."
      );
    } finally {
      setVerifyingInstitutionCode(false);
    }
  }

  async function handleSaveAlertPreferences() {
    setSavingAlerts(true);
    setError(null);
    try {
      const prefs = await putAlertPreferences({
        frequency: alertFrequency,
        channels: alertChannels,
      });
      setAlertFrequency(prefs.frequency);
      setAlertChannels(prefs.channels);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save alert preferences.");
    } finally {
      setSavingAlerts(false);
    }
  }

  if (loading) {
    return <main className="mx-auto max-w-2xl px-6 py-10">Loading...</main>;
  }

  return (
    <main className="mx-auto max-w-2xl px-6 py-10 flex flex-col gap-8">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold">Your profile</h1>
        {verification &&
          (verification.verification_level === "liveness_verified" ? (
            <span className="rounded-sm bg-green-100 px-2 py-0.5 text-xs text-green-700">
              Verified
            </span>
          ) : (
            <Link href="/verify" className="text-sm text-gray-600 underline">
              Verify your identity
            </Link>
          ))}
        {verification?.institution_verified && (
          <span className="rounded-sm bg-green-100 px-2 py-0.5 text-xs text-green-700">
            Student verified
          </span>
        )}
      </div>

      {verification && (
        <section className="flex flex-col gap-3 rounded-md border border-gray-200 p-4">
          <h2 className="text-lg font-medium">Student verification</h2>
          {verification.institution_verified ? (
            <span className="self-start rounded-sm bg-green-100 px-2 py-0.5 text-xs text-green-700">
              Student verified
            </span>
          ) : institutionStep === "email" ? (
            <>
              <p className="text-sm text-gray-600">
                Verify your college email to unlock student-only perks.
              </p>
              <input
                className="rounded-md border border-gray-300 px-3 py-2"
                placeholder="you@college.edu"
                type="email"
                value={institutionEmail}
                onChange={(e) => setInstitutionEmail(e.target.value)}
              />
              {institutionError && <p className="text-sm text-red-600">{institutionError}</p>}
              <button
                type="button"
                disabled={sendingInstitutionCode || !institutionEmail.trim()}
                onClick={handleRequestInstitutionCode}
                className="self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
              >
                {sendingInstitutionCode ? "Sending..." : "Send code"}
              </button>
            </>
          ) : (
            <>
              <p className="text-sm text-gray-600">
                Enter the 6-digit code we sent to {institutionEmail}.
              </p>
              <input
                className="rounded-md border border-gray-300 px-3 py-2"
                placeholder="6-digit code"
                inputMode="numeric"
                maxLength={6}
                value={institutionCode}
                onChange={(e) => setInstitutionCode(e.target.value)}
              />
              {institutionError && <p className="text-sm text-red-600">{institutionError}</p>}
              <button
                type="button"
                disabled={verifyingInstitutionCode || institutionCode.trim().length !== 6}
                onClick={handleConfirmInstitutionCode}
                className="self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
              >
                {verifyingInstitutionCode ? "Verifying..." : "Verify"}
              </button>
            </>
          )}
        </section>
      )}

      {error && <p className="text-sm text-red-600">{error}</p>}

      {strength && (
        <div className="rounded-md border border-gray-200 p-4">
          <p className="font-medium">Profile strength: {strength.profile_strength}%</p>
          {strength.top_actions.length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-sm text-gray-600">
              {strength.top_actions.map((action) => (
                <li key={action}>{action}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">Resume</h2>
        <p className="text-sm text-gray-600">
          Upload a PDF or DOCX resume (max 5 MB). We&apos;ll pre-fill the fields below — review and
          edit anything before saving, nothing is kept until you save.
        </p>
        <input
          type="file"
          accept=".pdf,.docx"
          onChange={handleResumeUpload}
          className="text-sm text-gray-600 file:mr-3 file:cursor-pointer file:rounded-md file:border file:border-gray-300 file:px-4 file:py-1.5 file:text-gray-900 hover:file:bg-gray-50"
        />
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">
          Basic details
          {draftConfidence && <ConfidenceBadge confidence={draftConfidence.full_name.confidence} />}
        </h2>
        <input
          className="rounded-md border border-gray-300 px-3 py-2"
          placeholder="Full name"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
        />
        <input
          className="rounded-md border border-gray-300 px-3 py-2"
          placeholder="Total years of experience"
          type="number"
          min={0}
          value={totalExperienceYears}
          onChange={(e) => setTotalExperienceYears(e.target.value)}
        />
        <p className="text-xs text-gray-500">
          Used for the fit score&apos;s experience match — we don&apos;t reliably parse this from
          resumes, so please confirm it directly.
        </p>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">
          Education
          {draftConfidence && <ConfidenceBadge confidence={draftConfidence.education.confidence} />}
        </h2>
        {education.map((entry, i) => (
          <div key={i} className="grid grid-cols-2 gap-2 rounded-md border border-gray-200 p-3">
            <input
              className="rounded-md border border-gray-300 px-2 py-1"
              placeholder="Degree"
              value={entry.degree ?? ""}
              onChange={(e) =>
                setEducation(
                  education.map((ed, idx) => (idx === i ? { ...ed, degree: e.target.value } : ed))
                )
              }
            />
            <input
              className="rounded-md border border-gray-300 px-2 py-1"
              placeholder="Institution"
              value={entry.institution ?? ""}
              onChange={(e) =>
                setEducation(
                  education.map((ed, idx) =>
                    idx === i ? { ...ed, institution: e.target.value } : ed
                  )
                )
              }
            />
            <input
              className="rounded-md border border-gray-300 px-2 py-1"
              placeholder="Year"
              type="number"
              value={entry.year ?? ""}
              onChange={(e) =>
                setEducation(
                  education.map((ed, idx) =>
                    idx === i ? { ...ed, year: Number(e.target.value) || null } : ed
                  )
                )
              }
            />
            <input
              className="rounded-md border border-gray-300 px-2 py-1"
              placeholder="CGPA"
              type="number"
              step="0.01"
              value={entry.cgpa ?? ""}
              onChange={(e) =>
                setEducation(
                  education.map((ed, idx) =>
                    idx === i ? { ...ed, cgpa: Number(e.target.value) || null } : ed
                  )
                )
              }
            />
          </div>
        ))}
        <button
          type="button"
          className="self-start text-sm text-gray-600 underline"
          onClick={() => setEducation([...education, {}])}
        >
          + Add education entry
        </button>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">
          Skills
          {draftConfidence && <ConfidenceBadge confidence={draftConfidence.skills.confidence} />}
        </h2>
        {skills.map((skill, i) => (
          <div key={i} className="flex gap-2">
            <input
              className="flex-1 rounded-md border border-gray-300 px-2 py-1"
              placeholder="Skill name"
              value={skill.name}
              onChange={(e) => updateSkill(i, { name: e.target.value })}
            />
            <select
              className="rounded-md border border-gray-300 px-2 py-1"
              value={skill.proficiency}
              onChange={(e) =>
                updateSkill(i, { proficiency: e.target.value as SkillEntry["proficiency"] })
              }
            >
              <option value="beginner">Beginner</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>
            <button type="button" className="text-sm text-red-600" onClick={() => removeSkill(i)}>
              Remove
            </button>
          </div>
        ))}
        <button type="button" className="self-start text-sm text-gray-600 underline" onClick={addSkill}>
          + Add skill
        </button>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">Projects</h2>
        <textarea
          className="min-h-24 rounded-md border border-gray-300 px-3 py-2"
          placeholder="One project per line"
          value={projectsText}
          onChange={(e) => setProjectsText(e.target.value)}
        />
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">Certifications</h2>
        <textarea
          className="min-h-16 rounded-md border border-gray-300 px-3 py-2"
          placeholder="One certification per line"
          value={certificationsText}
          onChange={(e) => setCertificationsText(e.target.value)}
        />
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">Languages</h2>
        <textarea
          className="min-h-12 rounded-md border border-gray-300 px-3 py-2"
          placeholder="One language per line"
          value={languagesText}
          onChange={(e) => setLanguagesText(e.target.value)}
        />
      </section>

      <button
        type="button"
        disabled={saving}
        onClick={handleSaveProfile}
        className="self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
      >
        {saving ? "Saving..." : "Save profile"}
      </button>

      <hr className="border-gray-200" />

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-medium">Preferences</h2>
        <input
          className="rounded-md border border-gray-300 px-3 py-2"
          placeholder="Role families (comma separated, e.g. engineering, design)"
          value={roleFamilies}
          onChange={(e) => setRoleFamilies(e.target.value)}
        />
        <input
          className="rounded-md border border-gray-300 px-3 py-2"
          placeholder="Locations (comma separated)"
          value={locations}
          onChange={(e) => setLocations(e.target.value)}
        />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={remoteOk} onChange={(e) => setRemoteOk(e.target.checked)} />
          Open to remote roles
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={relocateOk}
            onChange={(e) => setRelocateOk(e.target.checked)}
          />
          Willing to relocate
        </label>
        <button
          type="button"
          onClick={handleSavePreferences}
          className="self-start rounded-md border border-gray-300 px-5 py-2"
        >
          Save preferences
        </button>
      </section>

      <section className="flex flex-col gap-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-lg font-medium">Job alerts</h2>
          <Link href="/alerts" className="text-sm text-gray-600 underline">
            See your alerts
          </Link>
        </div>
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm text-gray-600">How often should we alert you?</legend>
          {ALERT_FREQUENCIES.map((opt) => (
            <label key={opt.value} className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name="alert-frequency"
                value={opt.value}
                checked={alertFrequency === opt.value}
                onChange={() => setAlertFrequency(opt.value)}
              />
              {opt.label}
            </label>
          ))}
        </fieldset>
        <fieldset className="flex flex-col gap-2">
          <legend className="text-sm text-gray-600">Channels</legend>
          {ALERT_CHANNELS.map((channel) => (
            <label key={channel.key} className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={alertChannels[channel.key]}
                onChange={(e) =>
                  setAlertChannels({ ...alertChannels, [channel.key]: e.target.checked })
                }
              />
              {channel.label}
            </label>
          ))}
        </fieldset>
        <button
          type="button"
          disabled={savingAlerts}
          onClick={handleSaveAlertPreferences}
          className="self-start rounded-md bg-gray-900 px-5 py-2 text-white disabled:opacity-50"
        >
          {savingAlerts ? "Saving..." : "Save alert preferences"}
        </button>
      </section>
    </main>
  );
}
