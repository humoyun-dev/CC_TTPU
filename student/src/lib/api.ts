import { storage } from "./storage";
const BASE =
  (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "ttpu_token";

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
  // auth
  register: (email: string, password: string, language?: string) =>
    req<{ detail: string }>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, language }),
    }),
  resendVerification: (email: string, language?: string) =>
    req<{ detail: string }>("/auth/resend-verification", {
      method: "POST",
      body: JSON.stringify({ email, language }),
    }),
  verifyEmail: (token: string) =>
    req<{ access_token: string; is_new_user: boolean }>("/auth/verify-email", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),
  login: (identifier: string, password: string) =>
    req<{ access_token: string; is_new_user: boolean }>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ identifier, password }),
    }),
  changePassword: (current_password: string, new_password: string) =>
    req<void>("/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    }),
  telegramLogin: (init_data: string) =>
    req<{ access_token: string }>("/auth/telegram", {
      method: "POST",
      body: JSON.stringify({ init_data }),
    }),
  telegramLink: () =>
    req<{ token: string; deep_link: string; expires_in: number }>("/auth/telegram/link", {
      method: "POST",
    }),
  me: () => req<Me>("/auth/me"),
  setLanguage: (language: string) =>
    req<Me>("/auth/me", { method: "PATCH", body: JSON.stringify({ language }) }),

  // student
  profile: () => req<Student>("/students/me"),
  onboard: (b: OnboardingBody) =>
    req<Student>("/students/me", { method: "POST", body: JSON.stringify(b) }),
  updateProfile: (b: Partial<OnboardingBody>) =>
    req<Student>("/students/me", { method: "PATCH", body: JSON.stringify(b) }),
  addSkill: (skill_name: string, proficiency_level: string) =>
    req<Student>("/students/me/skills", {
      method: "POST",
      body: JSON.stringify({ skill_name, proficiency_level }),
    }),

  // documents
  documents: () => req<Doc[]>("/documents"),
  uploadDocument: (doc_type: string, file: File) => {
    const fd = new FormData();
    fd.set("doc_type", doc_type);
    fd.set("file", file);
    return req<Doc>("/documents", { method: "POST", body: fd });
  },

  // jobs / applications
  jobs: () => req<Job[]>("/jobs"),
  apply: (jobId: string) => req<unknown>(`/jobs/${jobId}/apply`, { method: "POST" }),
  applications: () => req<MyApplication[]>("/applications/me"),

  // assistant
  chat: (messages: ChatTurn[], mode: "career" | "interview" = "career") =>
    req<{ reply: string }>("/assistant/chat", {
      method: "POST",
      body: JSON.stringify({ messages, mode }),
    }),
  skillGap: (job_id: string) =>
    req<{ missing_skills: string[]; roadmap: string }>("/assistant/skill-gap", {
      method: "POST",
      body: JSON.stringify({ job_id }),
    }),
};

// ── types ────────────────────────────────────────────────────────────
export type Me = {
  id: string;
  corporate_email: string;
  username: string | null;
  role: string;
  language: string;
  email_verified: boolean;
  telegram_id: number | null;
  has_student_profile: boolean;
};
export type OnboardingBody = {
  student_id_number: string;
  first_name: string;
  last_name: string;
  department: string;
  current_gpa: number;
  graduation_year: number;
  phone_number?: string | null;
  bio?: string | null;
};
export type Skill = {
  id: string;
  skill_name: string;
  proficiency_level: string;
  is_verified: boolean;
};
export type Student = {
  student_id_number: string;
  first_name: string;
  last_name: string;
  phone_number: string | null;
  department: string;
  current_gpa: number;
  graduation_year: number;
  language_level: string | null;
  bio: string | null;
  skills: Skill[];
};
export type Doc = {
  id: string;
  doc_type: string;
  status: string;
  ai_confidence_score: number | null;
  review_notes: string | null;
  created_at: string;
};
export type Job = {
  id: string;
  title: string;
  company_name: string;
  target_department: string;
  min_gpa: number;
  min_language_level: string | null;
  required_skills: string[];
  description: string;
};
export type MyApplication = {
  id: string;
  job_title: string;
  company_name: string;
  status: string;
  match_score: number | null;
};
export type ChatTurn = { role: "user" | "assistant"; content: string };

export const DEPARTMENTS = [
  "AUTOMOTIVE_ENGINEERING",
  "MECHANICAL_ENGINEERING",
  "CIVIL_ENGINEERING",
  "COMPUTER_ENGINEERING",
] as const;
