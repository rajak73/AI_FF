const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000/api/v1";

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

// Stable per-browser device id, sent as X-Device-Id so the backend can enforce
// session/device limits (US-2.4). Lazily created and persisted in localStorage.
function getDeviceId(): string | null {
  if (typeof window === "undefined") return null;
  let id = localStorage.getItem("device_id");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("device_id", id);
  }
  return id;
}

function deviceHeaders(): Record<string, string> {
  const deviceId = getDeviceId();
  return deviceId ? { "X-Device-Id": deviceId } : {};
}

async function throwApiError(res: Response): Promise<never> {
  const body = await res.json().catch(() => ({}));
  const detail =
    typeof body.detail === "string" ? body.detail : `Request failed with status ${res.status}`;
  throw new ApiError(res.status, detail);
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...deviceHeaders(), ...options.headers },
  });

  if (!res.ok) await throwApiError(res);

  if (res.status === 204) return undefined as T;
  return res.json() as Promise<T>;
}

function authHeaders(): Record<string, string> {
  const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
  return { ...deviceHeaders(), ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

async function authedRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  return request<T>(path, { ...options, headers: { ...authHeaders(), ...options.headers } });
}

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export function requestOtp(phoneNumber: string): Promise<void> {
  return request<void>("/auth/otp/request", {
    method: "POST",
    body: JSON.stringify({ phone_number: phoneNumber }),
  });
}

export function verifyOtp(phoneNumber: string, otp: string): Promise<TokenPair> {
  return request<TokenPair>("/auth/otp/verify", {
    method: "POST",
    body: JSON.stringify({ phone_number: phoneNumber, otp }),
  });
}

export function googleAuth(idToken: string): Promise<TokenPair> {
  return request<TokenPair>("/auth/google", {
    method: "POST",
    body: JSON.stringify({ id_token: idToken }),
  });
}

// --- Profile ---

export interface ResumeField<T> {
  value: T;
  confidence: "high" | "low";
}

export interface EducationEntry {
  raw_text?: string | null;
  degree?: string | null;
  branch?: string | null;
  institution?: string | null;
  year?: number | null;
  cgpa?: number | null;
  percentage?: number | null;
}

export interface ResumeDraft {
  full_name: ResumeField<string | null>;
  email: ResumeField<string | null>;
  phone: ResumeField<string | null>;
  education: ResumeField<EducationEntry[]>;
  experience: ResumeField<string[]>;
  projects: ResumeField<string[]>;
  certifications: ResumeField<string[]>;
  languages: ResumeField<string[]>;
  skills: ResumeField<string[]>;
  resume_ref: string;
}

export interface SkillEntry {
  name: string;
  proficiency: "beginner" | "intermediate" | "advanced";
  evidence_type: "project" | "work" | "certification" | "none";
}

export interface ProfilePayload {
  full_name?: string | null;
  dob_year?: number | null;
  education: EducationEntry[];
  experience: { raw_text?: string | null }[];
  projects: string[];
  certifications: string[];
  languages: string[];
  skills: SkillEntry[];
  resume_ref?: string | null;
  total_experience_years?: number | null;
}

export interface ProfileOut extends ProfilePayload {
  user_id: string;
  profile_strength: number;
}

export async function uploadResume(file: File): Promise<ResumeDraft> {
  const formData = new FormData();
  formData.append("file", file);

  const res = await fetch(`${API_BASE_URL}/profile/resume`, {
    method: "POST",
    headers: { ...authHeaders() },
    body: formData,
  });
  if (!res.ok) await throwApiError(res);
  return res.json();
}

export function getProfile(): Promise<ProfileOut> {
  return authedRequest<ProfileOut>("/profile");
}

export function saveProfile(payload: ProfilePayload): Promise<ProfileOut> {
  return authedRequest<ProfileOut>("/profile", { method: "PUT", body: JSON.stringify(payload) });
}

export interface ProfileStrength {
  profile_strength: number;
  top_actions: string[];
}

export function getProfileStrength(): Promise<ProfileStrength> {
  return authedRequest<ProfileStrength>("/profile/strength");
}

export interface PreferencePayload {
  role_families: string[];
  locations: string[];
  remote_ok: boolean;
  job_types: string[];
  min_compensation?: number | null;
  max_compensation?: number | null;
  availability_date?: string | null;
  relocate_ok: boolean;
}

export function savePreferences(payload: PreferencePayload): Promise<PreferencePayload> {
  return authedRequest<PreferencePayload>("/profile/preferences", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

// --- Jobs ---

export interface Job {
  id: string;
  company_id: string;
  title: string;
  description_raw: string;
  responsibilities: string[];
  location: string[];
  remote_type: string;
  job_type: string;
  experience_min: number | null;
  experience_max: number | null;
  compensation_min: number | null;
  compensation_max: number | null;
  deadline: string | null;
  apply_url: string | null;
  status: string;
  first_seen_at: string;
  last_seen_at: string;
}

export interface JobList {
  items: Job[];
  total: number;
}

export function listJobs(params: {
  keyword?: string;
  location?: string;
  job_type?: string;
  fit_bucket?: string;
}): Promise<JobList> {
  const query = new URLSearchParams();
  if (params.keyword) query.set("keyword", params.keyword);
  if (params.location) query.set("location", params.location);
  if (params.job_type) query.set("job_type", params.job_type);
  if (params.fit_bucket) query.set("fit_bucket", params.fit_bucket);
  const qs = query.toString();
  return authedRequest<JobList>(`/jobs${qs ? `?${qs}` : ""}`);
}

// Single-job detail (US-6.3 AC2 deep-link target) — public endpoint, but
// routed through authedRequest like listJobs so a logged-in visit still
// carries the usual headers.
export function getJob(jobId: string): Promise<Job> {
  return authedRequest<Job>(`/jobs/${jobId}`);
}

// --- Matching / Feed ---

export type MatchBucket = "strong" | "good" | "stretch" | "weak";

export interface MatchBreakdown {
  skills?: {
    required_skills_total: number;
    required_skills_matched: number;
    preferred_skills_total: number;
    preferred_skills_matched: number;
    matched_skills: string[];
    missing_skills: string[];
  };
  experience?: { status: string; gap_years?: number };
  eligibility?: { passed: string[]; failed_hard: string[] };
  preferences?: Record<string, unknown>;
  eligibility_gap?: boolean;
}

export interface Match {
  job_id: string;
  score: number;
  bucket: MatchBucket;
  breakdown_json: MatchBreakdown;
  computed_at: string;
}

export interface FeedItem {
  job: Job;
  match: Match | null;
  is_new: boolean;
  is_saved: boolean;
}

export interface Feed {
  items: FeedItem[];
  total: number;
}

export function getFeed(params: { bucket?: MatchBucket } = {}): Promise<Feed> {
  const query = new URLSearchParams();
  if (params.bucket) query.set("bucket", params.bucket);
  const qs = query.toString();
  return authedRequest<Feed>(`/feed${qs ? `?${qs}` : ""}`);
}

export function getJobMatch(jobId: string): Promise<Match> {
  return authedRequest<Match>(`/jobs/${jobId}/match`);
}

export function saveJob(jobId: string): Promise<void> {
  return authedRequest<void>(`/jobs/${jobId}/save`, { method: "POST" });
}

export function unsaveJob(jobId: string): Promise<void> {
  return authedRequest<void>(`/jobs/${jobId}/save`, { method: "DELETE" });
}

export interface SavedJobEntry {
  job: Job;
  saved_at: string;
}

export function listSavedJobs(): Promise<SavedJobEntry[]> {
  return authedRequest<SavedJobEntry[]>("/saved-jobs");
}

// --- Verification (P3) ---

export interface VerificationStatus {
  liveness_status: string;
  verification_level: string;
  institution_verified: boolean;
  attempts_used: number;
  consent_given: boolean;
}

export function getVerificationStatus(): Promise<VerificationStatus> {
  return authedRequest<VerificationStatus>("/verification/status");
}

export function giveBiometricConsent(): Promise<void> {
  return authedRequest<void>("/verification/consent", { method: "POST" });
}

export interface LivenessChallenge {
  challenge_id: string;
  prompts: string[];
  expires_at: string;
}

export function startLiveness(): Promise<LivenessChallenge> {
  return authedRequest<LivenessChallenge>("/verification/liveness/start", { method: "POST" });
}

export interface LivenessResult {
  status: "verified" | "failed" | "blocked" | "manual_review";
  retries_left: number | null;
  message: string;
}

export async function completeLiveness(
  challengeId: string,
  frames: Blob[]
): Promise<LivenessResult> {
  const formData = new FormData();
  formData.append("challenge_id", challengeId);
  frames.forEach((frame, i) => {
    formData.append("frames", frame, `frame-${i}.jpg`);
  });

  const res = await fetch(`${API_BASE_URL}/verification/liveness/complete`, {
    method: "POST",
    headers: { ...authHeaders() },
    body: formData,
  });
  if (!res.ok) await throwApiError(res);
  return res.json();
}

export function requestInstitutionVerification(email: string): Promise<void> {
  return authedRequest<void>("/verification/institution/request", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export interface InstitutionVerifyResult {
  institution_verified: boolean;
}

export function confirmInstitutionVerification(
  email: string,
  code: string
): Promise<InstitutionVerifyResult> {
  return authedRequest<InstitutionVerifyResult>("/verification/institution/confirm", {
    method: "POST",
    body: JSON.stringify({ email, code }),
  });
}

// --- Re-verification / session limits (P3) ---

export function requestReverify(): Promise<void> {
  return authedRequest<void>("/auth/reverify/request", { method: "POST" });
}

export async function confirmReverify(otp: string): Promise<TokenPair> {
  const tokens = await authedRequest<TokenPair>("/auth/reverify/confirm", {
    method: "POST",
    body: JSON.stringify({ otp }),
  });
  localStorage.setItem("access_token", tokens.access_token);
  localStorage.setItem("refresh_token", tokens.refresh_token);
  return tokens;
}

// --- Alerts (P3) ---

export type AlertFrequency = "instant" | "daily" | "weekly" | "off";

export interface AlertChannels {
  push: boolean;
  email: boolean;
  whatsapp: boolean;
}

export interface AlertPreferences {
  frequency: AlertFrequency;
  channels: AlertChannels;
}

export function getAlertPreferences(): Promise<AlertPreferences> {
  return authedRequest<AlertPreferences>("/alerts/preferences");
}

export function putAlertPreferences(prefs: AlertPreferences): Promise<AlertPreferences> {
  return authedRequest<AlertPreferences>("/alerts/preferences", {
    method: "PUT",
    body: JSON.stringify(prefs),
  });
}

export interface NotificationItem {
  id: string;
  kind: "strong_match" | "digest" | "deadline_t3" | "deadline_t1";
  channel: "push" | "email" | "whatsapp";
  payload: Record<string, unknown>;
  job_id: string | null;
  status: "queued" | "sent" | "failed";
  created_at: string;
}

export interface NotificationList {
  items: NotificationItem[];
  total: number;
}

export function listNotifications(
  params: { limit?: number; offset?: number } = {}
): Promise<NotificationList> {
  const query = new URLSearchParams();
  if (params.limit != null) query.set("limit", String(params.limit));
  if (params.offset != null) query.set("offset", String(params.offset));
  const qs = query.toString();
  return authedRequest<NotificationList>(`/alerts/notifications${qs ? `?${qs}` : ""}`);
}

// --- Admin: abuse queue & institution domains (P3) ---

export type AbuseCaseType = "duplicate_face" | "session_anomaly" | "liveness_review";
export type AbuseCaseStatus = "open" | "blocked" | "allowed";

export interface AbuseCase {
  id: string;
  user_id: string;
  type: AbuseCaseType;
  status: AbuseCaseStatus;
  evidence: Record<string, unknown>;
  created_at: string;
  resolved_at: string | null;
  resolved_by: string | null;
  resolution_note: string | null;
}

export interface AbuseCaseList {
  items: AbuseCase[];
  total: number;
}

export function listAbuseCases(
  params: {
    type_filter?: string;
    status_filter?: string;
    limit?: number;
    offset?: number;
  } = {}
): Promise<AbuseCaseList> {
  const query = new URLSearchParams();
  if (params.type_filter) query.set("type_filter", params.type_filter);
  if (params.status_filter) query.set("status_filter", params.status_filter);
  if (params.limit != null) query.set("limit", String(params.limit));
  if (params.offset != null) query.set("offset", String(params.offset));
  const qs = query.toString();
  return authedRequest<AbuseCaseList>(`/admin/abuse-cases${qs ? `?${qs}` : ""}`);
}

export function getAbuseCase(id: string): Promise<AbuseCase> {
  return authedRequest<AbuseCase>(`/admin/abuse-cases/${id}`);
}

export function blockAbuseCase(id: string, note: string): Promise<AbuseCase> {
  return authedRequest<AbuseCase>(`/admin/abuse-cases/${id}/block`, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

export function allowAbuseCase(id: string, note: string): Promise<AbuseCase> {
  return authedRequest<AbuseCase>(`/admin/abuse-cases/${id}/allow`, {
    method: "POST",
    body: JSON.stringify({ note }),
  });
}

export interface InstitutionDomain {
  id: string;
  domain: string;
  enabled: boolean;
  added_by: string | null;
  created_at: string;
}

export function listInstitutionDomains(): Promise<InstitutionDomain[]> {
  return authedRequest<InstitutionDomain[]>("/admin/institution-domains");
}

export function addInstitutionDomain(domain: string): Promise<InstitutionDomain> {
  return authedRequest<InstitutionDomain>("/admin/institution-domains", {
    method: "POST",
    body: JSON.stringify({ domain }),
  });
}

export function deleteInstitutionDomain(id: string): Promise<void> {
  return authedRequest<void>(`/admin/institution-domains/${id}`, { method: "DELETE" });
}
