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

async function parse<T>(res: Response): Promise<T> {
  if (!res.ok) await throwApiError(res);
  return res.status === 204 ? (undefined as T) : res.json();
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...deviceHeaders(), ...options.headers },
  });
  return parse<T>(res);
}

// --- Session ---

export function storeTokens(tokens: TokenPair) {
  localStorage.setItem("access_token", tokens.access_token);
  localStorage.setItem("refresh_token", tokens.refresh_token);
}

export function clearTokens() {
  localStorage.removeItem("access_token");
  localStorage.removeItem("refresh_token");
}

export function isSignedIn(): boolean {
  return typeof window !== "undefined" && !!localStorage.getItem("access_token");
}

// The API accepts each refresh token once, so requests that hit a 401 together
// wait on the same refresh instead of racing to spend it.
let refreshing: Promise<boolean> | null = null;

function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    const refresh_token = localStorage.getItem("refresh_token");
    if (!refresh_token) return false;
    try {
      storeTokens(
        await request<TokenPair>("/auth/refresh", {
          method: "POST",
          body: JSON.stringify({ refresh_token }),
        })
      );
      return true;
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return false;
      throw err;
    }
  })().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

function authHeaders(): Record<string, string> {
  const token = typeof window !== "undefined" ? localStorage.getItem("access_token") : null;
  return { ...deviceHeaders(), ...(token ? { Authorization: `Bearer ${token}` } : {}) };
}

// Sends with the current access token; on a 401, refreshes once and retries.
// When the session can't be renewed, the user is sent to log in again.
async function authedFetch(path: string, options: RequestInit = {}): Promise<Response> {
  const send = () =>
    fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: { ...authHeaders(), ...options.headers },
    });

  let res = await send();
  if (res.status === 401 && (await refreshSession())) res = await send();
  if (res.status === 401) {
    clearTokens();
    // A full page load on purpose: nothing from the expired session should survive.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname)}`);
  }
  return res;
}

async function authedRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await authedFetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  return parse<T>(res);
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

export interface Me {
  id: string;
  phone_number: string | null;
  email: string | null;
  is_admin: boolean;
}

export function getMe(): Promise<Me> {
  return authedRequest<Me>("/auth/me");
}

// Revokes the refresh token on the server, then forgets both tokens. Signing
// out locally still happens when the API can't be reached.
export async function logout(): Promise<void> {
  const refresh_token = localStorage.getItem("refresh_token");
  if (refresh_token) {
    await request<void>("/auth/logout", {
      method: "POST",
      body: JSON.stringify({ refresh_token }),
    }).catch(() => {});
  }
  clearTokens();
}

// Where to go after signing in: onboarding while the profile is empty,
// otherwise back to the page that asked for a login, or the feed.
export async function signIn(tokens: TokenPair): Promise<string> {
  storeTokens(tokens);
  const profile = await getProfile().catch(() => null);
  if (profile?.profile_strength === 0) return "/onboarding";
  // Only same-site paths: "//host" and "/\host" would leave the site.
  const next = new URLSearchParams(window.location.search).get("next") ?? "";
  return /^\/(?![/\\]|login|signup)/.test(next) ? next : "/jobs";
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

  return parse<ResumeDraft>(
    await authedFetch("/profile/resume", { method: "POST", body: formData })
  );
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
  offset?: number;
}): Promise<JobList> {
  const query = new URLSearchParams();
  if (params.keyword) query.set("keyword", params.keyword);
  if (params.location) query.set("location", params.location);
  if (params.job_type) query.set("job_type", params.job_type);
  if (params.fit_bucket) query.set("fit_bucket", params.fit_bucket);
  if (params.offset) query.set("offset", String(params.offset));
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

export function getFeed(params: { bucket?: MatchBucket; offset?: number } = {}): Promise<Feed> {
  const query = new URLSearchParams();
  if (params.bucket) query.set("bucket", params.bucket);
  if (params.offset) query.set("offset", String(params.offset));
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

  return parse<LivenessResult>(
    await authedFetch("/verification/liveness/complete", { method: "POST", body: formData })
  );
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
  storeTokens(tokens);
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
