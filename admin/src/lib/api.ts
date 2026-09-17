import { storage } from "./storage";
const BASE =
  (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "ttpu_admin_token";

export const token = {
  get: () => storage.get(TOKEN_KEY),
  set: (t: string) => storage.set(TOKEN_KEY, t),
  clear: () => storage.remove(TOKEN_KEY),
};

export class ApiError extends Error {
  status: number;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const t = token.get();
  if (t) headers.set("Authorization", `Bearer ${t}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept-Language", storage.get("ttpu_lang") ?? "uz");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  const payload = ct.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail =
      typeof payload === "object" && payload && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
        : String(payload);
    throw new ApiError(res.status, detail);
  }
  return payload as T;
}

export const api = {
  // Xodim username + parol bilan kiradi (talaba esa @turin.uz pochtasi bilan).
  login: (identifier: string, password: string) =>
    req<{ access_token: string }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),
  changePassword: (current_password: string, new_password: string) =>
    req<void>("/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  me: () => req<Me>("/auth/me"),
  setLanguage: (language: string) =>
    req<Me>("/auth/me", { method: "PATCH", body: JSON.stringify({ language }) }),

  createJob: (b: JobBody) =>
    req<Job>("/admin/jobs", { method: "POST", body: JSON.stringify(b) }),
  updateJob: (id: string, b: Partial<JobBody> & { status?: string }) =>
    req<Job>(`/admin/jobs/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  jobs: () => req<Job[]>("/jobs"),
  pipeline: () => req<PipelineJob[]>("/admin/pipeline"),
  shortlist: (id: string, topN = 10) =>
    req<ShortlistResult>(`/admin/jobs/${id}/shortlist?top_n=${topN}`, { method: "POST" }),
  candidates: (id: string) => req<Candidate[]>(`/admin/jobs/${id}/candidates`),
  reviewQueue: () => req<ReviewRow[]>("/admin/documents/review-queue"),
  reviewDoc: (id: string, status: string, review_notes: string) =>
    req<unknown>(`/admin/documents/${id}/review`, {
      method: "POST",
      body: JSON.stringify({ status, review_notes }),
    }),
  // POST + Authorization (bare <a> URL sarlavhasiz ketardi -> 401) -> Blob -> yuklab olish
  downloadDossier: async (id: string) => {
    const headers = new Headers({ "Accept-Language": storage.get("ttpu_lang") ?? "uz" });
    const t = token.get();
    if (t) headers.set("Authorization", `Bearer ${t}`);
    const res = await fetch(`${BASE}/export/jobs/${id}/dossier.pdf`, { method: "POST", headers });
    if (!res.ok) {
      const ct = res.headers.get("content-type") ?? "";
      const d = ct.includes("json") ? (await res.json()).detail : await res.text();
      throw new ApiError(res.status, String(d));
    }
    const url = URL.createObjectURL(await res.blob());
    window.open(url, "_blank", "noopener");
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  },
};

export type Me = {
  id: string;
  role: string;
  language: string;
  corporate_email: string;
  username: string | null;
  email_verified: boolean;
};
export type JobBody = {
  company_name: string;
  title: string;
  target_department: string;
  min_gpa: number;
  min_language_level?: string | null;
  required_skills: string[];
  description: string;
};
export type Job = JobBody & { id: string; status: string; created_by: string };
export type PipelineJob = {
  job_id: string;
  title: string;
  company_name: string;
  status: string;
  counts: Record<string, number>;
  total: number;
};
export type ShortlistResult = { scored: number; shortlisted: number; skipped_no_ai: number };
export type Candidate = {
  application_id: string;
  student_id: string;
  student_name: string;
  student_id_number: string;
  department: string;
  current_gpa: number;
  graduation_year: number;
  language_level: string | null;
  verified_skills: string[];
  match_score: number | null;
  ai_reasoning: string | null;
  status: string;
};
export type ReviewRow = {
  id: string;
  student_name: string;
  student_id_number: string;
  doc_type: string;
  ai_confidence_score: number | null;
  ai_extracted_data: Record<string, unknown>;
  ai_anomaly_detected: boolean;
  review_notes: string | null;
  download_url: string;
};

export const DEPARTMENTS = [
  "AUTOMOTIVE_ENGINEERING",
  "MECHANICAL_ENGINEERING",
  "CIVIL_ENGINEERING",
  "COMPUTER_ENGINEERING",
] as const;
export const CEFR = ["", "A1", "A2", "B1", "B2", "C1", "C2"] as const;
export const JOB_STATUSES = ["DRAFT", "ACTIVE", "ARCHIVED"] as const;
