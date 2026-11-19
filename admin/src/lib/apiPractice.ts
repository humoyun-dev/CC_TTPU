import { downloadFile, req } from "./api";

/** Majburiy amaliyot (qaror LO) — `/admin/practice`. Soatni tizim yozadi, bu yerda faqat kuzatish va norma. */
export const PRACTICE_STATUSES = ["needs_location", "active", "completed", "failed"] as const;
export type PracticeStatus = (typeof PRACTICE_STATUSES)[number];
export type CompanySource = "registry" | "student";

/** `PUT` to'liq tanani kutadi (`RequirementIn`). Vaqt — "HH:MM", sana — "YYYY-MM-DD". */
export type RequirementBody = {
  title: string;
  course_year: number;
  program_id: string | null;
  required_hours: number;
  /** Norma necha kreditga teng; talabaning krediti soat progressidan hisoblanadi. */
  credits: number;
  min_session_minutes: number;
  max_daily_hours: number;
  window_start: string | null;
  window_end: string | null;
  starts_on: string;
  ends_on: string;
  is_active: boolean;
};
export type Requirement = RequirementBody & {
  id: string;
  program_name: string | null;
  practices_count: number;
};
export type PracticeSummary = { total: number } & Record<PracticeStatus, number>;
export type PracticeRow = {
  id: string;
  student_id: string;
  student_id_number: string;
  student_name: string;
  requirement_id: string;
  requirement_title: string;
  company_name: string;
  company_stir: string;
  company_source: CompanySource;
  counted_minutes: number;
  required_minutes: number;
  credits_total: number;
  credits_earned: number;
  student_course: number | null;
  site_lat: number | null;
  site_lng: number | null;
  site_radius_m: number;
  status: PracticeStatus;
  flags: string[];
  session_flags: string[];
  last_ping_at: string | null;
  completed_at: string | null;
  created_at: string;
};
export type PracticeSession = {
  id: string;
  local_date: string;
  started_at: string;
  last_inside_at: string;
  ended_at: string | null;
  end_reason: string | null;
  raw_minutes: number;
  credited_minutes: number;
  flags: string[];
};
export type PracticeCompany = {
  id: string;
  stir: string;
  name: string;
  legal_address: string;
  status: "active" | "inactive" | "liquidated";
  director: string;
  phone: string;
  source: CompanySource;
  practices_count: number;
};
/** Xarita nuqtasi — talaba yuborgan ofis (radius markazi). */
export type PracticeMapPoint = {
  id: string;
  student_id: string;
  student_name: string;
  student_id_number: string;
  company_name: string;
  lat: number;
  lng: number;
  radius_m: number;
  status: PracticeStatus;
  counted_minutes: number;
  required_minutes: number;
  credits_total: number;
  credits_earned: number;
};
export type PracticeMap = { items: PracticeMapPoint[]; without_site: number; truncated: boolean };
export type Paged<T> = { items: T[]; total: number };
export type StudentFilter = { requirement_id?: string; status?: string; q?: string };

/** Bo'sh qiymatlar so'rovga tushmaydi. */
function qs(params: Record<string, string | number | undefined>): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") p.set(k, String(v));
  const s = p.toString();
  return s ? `?${s}` : "";
}

const BASE = "/admin/practice";

export const practiceApi = {
  requirements: () => req<Requirement[]>(`${BASE}/requirements`),
  createRequirement: (body: RequirementBody) =>
    req<{ id: string }>(`${BASE}/requirements`, { method: "POST", body: JSON.stringify(body) }),
  updateRequirement: (id: string, body: RequirementBody) =>
    req<{ id: string }>(`${BASE}/requirements/${id}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteRequirement: (id: string) => req<void>(`${BASE}/requirements/${id}`, { method: "DELETE" }),
  summary: (requirement_id?: string) => req<PracticeSummary>(`${BASE}/summary${qs({ requirement_id })}`),
  students: (f: StudentFilter & { limit: number; offset: number }) =>
    req<Paged<PracticeRow>>(`${BASE}/students${qs(f)}`),
  map: (f: { requirement_id?: string; status?: string }) => req<PracticeMap>(`${BASE}/map${qs(f)}`),
  sessions: (practiceId: string) => req<PracticeSession[]>(`${BASE}/students/${practiceId}/sessions`),
  companies: (f: { q?: string; source?: string; limit: number; offset: number }) =>
    req<Paged<PracticeCompany>>(`${BASE}/companies${qs(f)}`),
  exportXlsx: (f: StudentFilter) => downloadFile(`${BASE}/export.xlsx${qs(f)}`, "majburiy_amaliyot.xlsx"),
};
