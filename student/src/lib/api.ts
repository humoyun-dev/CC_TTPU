import i18n from "@/i18n";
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

/**
 * Foydalanuvchiga ko'rsatiladigan xato matni: server javobi (`ApiError`) yoki
 * TARMOQ xatosi. Ilgari 31 joyda `errorText(e)`
 * edi — server javob bermasa foydalanuvchi xom "error" so'zini ko'rardi.
 */
export function errorText(e: unknown): string {
  return e instanceof ApiError ? e.message : i18n.t("common.networkError");
}

/** Validatsiya xatosidagi maydon -> formadagi yorliq kaliti (lokal). */
const FIELD_LABELS: Record<string, string> = {
  student_id_number: "onboarding.studentId",
  first_name: "onboarding.firstName",
  last_name: "onboarding.lastName",
  birth_date: "onboarding.birthDate",
  program_id: "onboarding.program",
  current_gpa: "onboarding.gpa",
  graduation_year: "onboarding.gradYear",
  phone_number: "onboarding.phone",
  bio: "onboarding.bio",
  employment_status: "onboarding.employmentStatus",
  employment_company: "onboarding.employmentCompany",
  employment_position: "onboarding.employmentPosition",
  seeking_goal: "onboarding.seekingGoal",
  skill_name: "profile.skillName",
  proficiency_level: "profile.proficiency",
  title: "profile.projectTitle",
  url: "profile.projectUrl",
  description: "profile.projectDescription",
  email: "profile.email",
  password: "login.password",
  new_password: "login.newPassword",
};

/**
 * Xato matnini O'QILADIGAN holga keltiradi.
 *
 * FastAPI VALIDATSIYA xatosida (422) `detail` — OBYEKTLAR MASSIVI:
 * `[{loc:["body","student_id_number"], msg:"Field required"}, ...]`.
 * Ilgari kod `String(detail)` qilardi va foydalanuvchi `[object Object]`
 * ni ko'rardi — qaysi maydon xato ekani HAM aytilmasdi. Bu ikkala
 * ilovaning BARCHA formalariga tegishli edi (brauzer sinovida
 * onboarding formasida aniqlandi).
 *
 * Keyin `student_id_number: Field required` ko'rinardi — inglizcha va
 * texnik. Endi talabaga xushmuomala, uning tilidagi matn: "maydonlarni
 * tekshiring" + formadagi yorliqlar (xarita bo'lsa). Backendning SATR
 * xabarlari (u allaqachon tarjima qilgan) o'zgarishsiz qoladi.
 */
function detailToText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const labels = new Set<string>();
    for (const e of detail) {
      const loc = (e as { loc?: unknown }).loc;
      const field = Array.isArray(loc)
        ? [...loc].reverse().find((p) => typeof p === "string" && p !== "body")
        : undefined;
      const key = typeof field === "string" ? FIELD_LABELS[field] : undefined;
      if (key) labels.add(i18n.t(key));
    }
    const text = i18n.t("common.checkFields");
    return labels.size ? `${text}: ${[...labels].join(", ")}` : text;
  }
  return String(detail);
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
    const raw =
      typeof payload === "object" && payload && "detail" in payload
        ? (payload as { detail: unknown }).detail
        : payload;
    throw new ApiError(res.status, detailToText(raw));
  }
  return payload as T;
}

export const api = {
  // Ilova ichidagi bildirishnomalar (reja §9). Yetkazilmagan xabarlar
  // ham qaytadi — talaba ularni boshqa hech qayerdan ko'rmaydi.
  notifications: () => req<AppNotification[]>("/notifications"),
  unreadCount: () => req<{ unread: number }>("/notifications/unread-count"),
  markNotificationsRead: (ids?: string[]) =>
    req<{ marked: number }>("/notifications/read", {
      method: "POST",
      body: JSON.stringify({ ids: ids ?? null }),
    }),
  // katalog
  programs: () => req<CatalogOption[]>("/catalog/PROGRAM/options"),
  // auth
  /**
   * Ro'yxatdan o'tish (0017) — POCHTASIZ. Forma serverga yuboriladi, lekin
   * HECH NARSA yaratilmaydi: javobda botga havola keladi va hisob talaba
   * botda tasdiqlaganda tug'iladi. Shu sababli tashlab ketilgan urinish
   * talaba ID'sini band qilib qo'ymaydi.
   */
  /**
   * Ro'yxatdan o'tish formasi uchun yo'nalishlar — ANONIM.
   * `programs()` ActingUser talab qiladi, forma esa kirishdan OLDIN
   * to'ldiriladi (0017).
   */
  registerPrograms: () => req<CatalogOption[]>("/auth/register/programs"),
  registerWeb: (profile: OnboardingBody, language?: string) =>
    req<{ token: string; deep_link: string; expires_in: number }>("/auth/register/web", {
      method: "POST",
      body: JSON.stringify({ profile, language }),
    }),
  /** Brauzer poll qiladi: botda tasdiqlandimi? */
  registerStatus: (token: string) =>
    req<{ status: "pending" | "ready" | "expired"; password_token?: string }>(
      `/auth/register/web/status?token=${encodeURIComponent(token)}`,
    ),
  /** "Telegram orqali kirish" — Google tugmasi kabi, lekin bot ichida. */
  telegramSignInStart: () =>
    req<{ token: string; deep_link: string; expires_in: number }>("/auth/telegram/login", {
      method: "POST",
    }),
  telegramSignInStatus: (token: string) =>
    req<{ status?: "pending" | "expired"; access_token?: string; is_new_user?: boolean }>(
      `/auth/telegram/login/status?token=${encodeURIComponent(token)}`,
    ),
  /** Pochta — IXTIYORIY, profil bo'limidan qo'shiladi (0017). */
  addEmail: (email: string) =>
    req<{ detail: string }>("/auth/me/email", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  confirmEmail: (email: string, code: string) =>
    req<Me>("/auth/me/email/confirm", {
      method: "POST",
      body: JSON.stringify({ email, code }),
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
  // Parol o'rnatish/tiklash — BITTA mexanizm (qaror E). Bot orqali ro'yxatdan
  // o'tgan talabada parol umuman yo'q, shuning uchun "tiklash" ayni paytda
  // "birinchi marta o'rnatish" ham.
  requestPasswordReset: (identifier: string, language?: string) =>
    req<{ detail: string }>("/auth/password/reset", {
      method: "POST",
      body: JSON.stringify({ identifier, language }),
    }),
  setPassword: (token: string, new_password: string) =>
    req<{ access_token: string; is_new_user: boolean }>("/auth/set-password", {
      method: "POST",
      body: JSON.stringify({ token, new_password }),
    }),
  // Ariza — bot bilan BIR XIL endpointlar (reja §6).
  myRequests: () => req<EmploymentRequest[]>("/requests/me"),
  // GET: forma ochilishi DB'ga YOZMASLIGI kerak. Qoralama bo'lmasa
  // `null` qaytadi va qator ariza YUBORILGANDA yaratiladi.
  // (`POST .../draft/{type}` — BOT yo'li, web uni ishlatmaydi.)
  peekDraft: (type: RequestType) =>
    req<{ request_id: string; draft_data: Record<string, string> } | null>(
      `/requests/me/draft/${type}`,
    ),
  // Qoralamani SAQLASH — ikki qadam, chunki web forma ochilishida qator
  // YARATMAYDI: avval qator ochiladi (yoki mavjudi qaytadi), keyin
  // maydonlar yoziladi. Talaba "Saqlash" tugmasini bosgandagina chaqiriladi.
  openDraft: (type: RequestType) =>
    req<{ request_id: string; draft_data: Record<string, string> }>(
      `/requests/me/draft/${type}`,
      { method: "POST" },
    ),
  saveDraft: (requestId: string, patch: Record<string, string>) =>
    req<{ request_id: string; draft_data: Record<string, string> }>(
      `/requests/me/draft/${requestId}`,
      { method: "PATCH", body: JSON.stringify({ patch }) },
    ),
  submitRequest: (body: {
    type: RequestType;
    interests?: string | null;
    preferred_region_id?: string | null;
    work_mode?: string | null;
    available_from?: string | null;
    note?: string | null;
  }) => req<EmploymentRequest>("/requests/me", { method: "POST", body: JSON.stringify(body) }),
  regions: () => req<CatalogOption[]>("/catalog/REGION/options"),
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
  // CV noto'g'ri o'qigan ko'nikmani o'chirish (3-bosqich).
  deleteSkill: (id: string) => req<Student>(`/students/me/skills/${id}`, { method: "DELETE" }),
  // Loyiha — ko'nikmaning dalili. Server ko'nikma nomlarini katalog orqali
  // bir xil shaklga keltiradi ("python3" -> Python).
  addProject: (b: ProjectBody) =>
    req<Student>("/students/me/projects", { method: "POST", body: JSON.stringify(b) }),
  deleteProject: (id: string) =>
    req<Student>(`/students/me/projects/${id}`, { method: "DELETE" }),
  skillOptions: () => req<{ id: string; code: string; label: string }[]>("/catalog/SKILL/options"),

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
  // Bitta vakansiya. Lentada faqat ommaviylar bor, lekin bu yo'l bilan
  // TAKLIF qilingan yopiq vakansiya ham o'qiladi (backend `visible_jobs`).
  job: (id: string) => req<Job>(`/jobs/${id}`),

  // Kuzatuv savollari (reja §11). Token BIR MARTALIK — javobdan keyin
  // ro'yxatdan chiqadi.
  pendingFollowups: () => req<PendingQuestion[]>("/followups/pending"),
  answerFollowup: (token: string, yes: boolean) =>
    req<unknown>(`/followups/${token}/answer`, {
      method: "POST",
      body: JSON.stringify({ yes }),
    }),

  // Rozilik (reja §8). Taklifga javob — nomzodlik ID'si bo'yicha.
  // `document_ids` — talaba TANLAGAN hujjatlar. Bo'sh bo'lsa korxona faqat
  // maydonlarni ko'radi, faylni emas (reja §10).
  respondConsent: (
    candidacyId: string,
    accept: boolean,
    note?: string,
    document_ids: string[] = [],
  ) =>
    req<MyApplication>(`/consents/candidacies/${candidacyId}/respond`, {
      method: "POST",
      body: JSON.stringify({ accept, note, document_ids }),
    }),
  myPractice: () => req<PracticeOverview>("/my-practice"),
  consents: () => req<Consent[]>("/consents"),
  revokeConsent: (id: string) =>
    req<Consent>(`/consents/${id}/revoke`, { method: "POST" }),
  apply: (jobId: string) => req<unknown>(`/jobs/${jobId}/apply`, { method: "POST" }),
  applications: () => req<MyApplication[]>("/applications/me"),

  // assistant
  // `jobId` — sinov suhbati TANLANGAN vakansiya uchun (5-bosqich).
  chat: (messages: ChatTurn[], mode: "career" | "interview" = "career", jobId?: string | null) =>
    req<{ reply: string; sources?: ChatSource[] }>("/assistant/chat", {
      method: "POST",
      body: JSON.stringify({ messages, mode, job_id: jobId ?? null }),
    }),
  // ── Karyera yordami (5-bosqich). Matnlar SERVERDA talaba tilida. ──
  nextSteps: () => req<NextSteps>("/students/me/next-steps"),
  prepare: (job_id: string) =>
    req<Preparation>("/assistant/prepare", { method: "POST", body: JSON.stringify({ job_id }) }),
  cvReview: (job_id?: string | null) =>
    req<CvReview>("/assistant/cv-review", {
      method: "POST",
      body: JSON.stringify({ job_id: job_id ?? null }),
    }),
  skillGap: (job_id: string) =>
    req<{ missing_skills: string[]; roadmap: string }>("/assistant/skill-gap", {
      method: "POST",
      body: JSON.stringify({ job_id }),
    }),
};

// ── types ────────────────────────────────────────────────────────────
// Karyera yordami (5-bosqich). Har qadam va vazifa SABABI bilan.
export type CareerStep = { key: string; title: string; reason: string; action: string };
export type NextSteps = { completeness: number; steps: CareerStep[] };
export type CareerTask = {
  kind: string;
  title: string;
  reason: string;
  skill?: string | null;
  level?: string | null;
};
export type MatchItem = {
  key: string;
  kind: "RULE" | "REQUIRED" | "PREFERRED";
  label: string;
  status: string; // MET | CLAIMED | UNKNOWN | NOT_MET
  required?: string | number | null;
  actual?: string | number | null;
  evidence: { type: string; label?: string | null; url?: string | null }[];
};
export type StudentExplanation = { rules: MatchItem[]; skills: MatchItem[]; missing: string[] };
export type Preparation = {
  job_id: string;
  job_title: string;
  explanation: StudentExplanation;
  tasks: CareerTask[];
  tips: string | null;
};
export type CvReview = {
  document: { id: string; status: string; ats_score: number | null } | null;
  extraction?: {
    skills: string[];
    education: string[];
    projects: string[];
    languages: string[];
    summary: string;
  } | null;
  quality?: {
    summary: string;
    issues: { section: string; problem: string; suggestion: string }[];
    skills_to_highlight: string[];
    skills_to_learn: string[];
  } | null;
  fit?: StudentExplanation | null;
  tasks: CareerTask[];
  steps: CareerStep[];
};
export type Me = {
  id: string;
  /** 0017: pochta IXTIYORIY — botdan kelgan talabada NULL bo'ladi. */
  corporate_email: string | null;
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
  program_id: string;
  // Ixtiyoriy (0022): botda so'ralmaydi, bo'sh bo'lsa saralash "ma'lumot yo'q" deydi.
  current_gpa?: number | null;
  graduation_year?: number | null;
  phone_number?: string | null;
  /** ISO sana (YYYY-MM-DD) — reestr bilan solishtirish uchun. */
  birth_date?: string | null;
  bio?: string | null;
  /**
   * SO'ROVNOMA javobi (qaror K) — `Student` ustuni EMAS, `EmploymentSurvey`
   * qatoriga ketadi. Backend uni MAJBURIY deb talab qiladi.
   *
   * Ilgari forma bu maydonni umuman yubormasdi va har bir yangi talaba
   * onboardingni TUGATA OLMASDI: server 422 qaytarardi, UI esa uni
   * `[object Object]` deb ko'rsatib sababni yashirardi.
   */
  employment_status: string;
  employment_company?: string | null;
  employment_position?: string | null;
  seeking_goal?: string | null;
};
export const EMPLOYMENT_STATUSES = [
  "SEEKING",
  "EMPLOYED",
  "SELF_EMPLOYED",
  "STUDYING",
  "NOT_SEEKING",
  "OTHER",
] as const;
export type Skill = {
  id: string;
  skill_name: string;
  proficiency_level: string;
  is_verified: boolean;
  // Qayerdan kelgan: SELF | CV | CERTIFICATE | STAFF (3-bosqich).
  source?: string;
};
export type Project = {
  id: string;
  title: string;
  description: string | null;
  url: string | null;
  skills: string[];
};
export type ProjectBody = {
  title: string;
  description?: string | null;
  url?: string | null;
  skills: string[];
};
export type Student = {
  student_id_number: string;
  first_name: string;
  last_name: string;
  phone_number: string | null;
  program_id: string;
  program?: CatalogRef | null;
  current_gpa: number | null;
  graduation_year: number | null;
  course_year?: number | null;
  birth_date?: string | null;
  gender?: "MALE" | "FEMALE" | null;
  language_level: string | null;
  bio: string | null;
  skills: Skill[];
  projects?: Project[];
};
export type Doc = {
  id: string;
  doc_type: string;
  status: string;
  ai_confidence_score: number | null;
  review_notes: string | null;
  created_at: string;
  // Korxonaga ULASHISHGA yaroqlimi. `status === "AI_VERIFIED"` o'zi
  // YETARLI EMAS: korxona yo'li XODIM tasdig'ini talab qiladi va uni
  // mijoz ko'ra olmaydi — shart serverda hisoblanadi.
  is_shareable: boolean;
};
export type Job = {
  id: string;
  title: string;
  company_name: string;
  target_program?: CatalogRef | null;
  min_gpa: number;
  min_language_level: string | null;
  required_skills: string[];
  preferred_skills?: string[];
  description: string;
  // Shu talaba ariza berganmi (server hisoblaydi).
  applied: boolean;
};
export type MyApplication = {
  id: string;
  /** Vakansiya tafsilotini olish uchun (`GET /jobs/{id}`). */
  job_id: string;
  job_title: string;
  company_name: string;
  candidacy_status: string;
  match_score: number | null;
  // Rejalashtirilgan suhbat (4-bosqich) — vaqt, format, joy.
  next_interview?: {
    scheduled_at: string;
    format: string;
    location: string | null;
  } | null;
};
export type PracticeOverview = {
  requirement: {
    title: string;
    required_hours: number;
    max_daily_hours: number;
    min_session_minutes: number;
    starts_on: string;
    ends_on: string;
  } | null;
  practice: {
    status: "needs_location" | "active" | "completed" | "failed";
    company: { name: string } | null;
    counted_minutes: number;
    required_minutes: number;
    today_minutes: number;
    max_daily_minutes: number;
    open_session: { started_at: string; minutes: number; in_grace: boolean } | null;
    recent_days: { date: string; minutes: number }[];
    remaining_minutes: number;
    days_left: number;
    needed_per_day_minutes: number | null;
    pace_impossible: boolean;
  } | null;
  sessions: {
    id: string;
    local_date: string;
    started_at: string;
    ended_at: string | null;
    end_reason: string | null;
    raw_minutes: number;
    credited_minutes: number;
  }[];
};
export type Consent = {
  id: string;
  company_id: string | null;
  company_name: string | null;
  job_id: string | null;
  job_title: string | null;
  allowed_fields: string[];
  text_version: string;
  granted_at: string;
  revoked_at: string | null;
  channel: string | null;
};
export type PendingQuestion = {
  token: string;
  stage: "CONTACT" | "INTERVIEW" | "OFFER" | "START";
  company: string;
  position: string;
  asked_at: string | null;
  attempt: number;
};
export type ChatTurn = { role: "user" | "assistant"; content: string };
// Bilim bazasi manbasi (qaror LE) — javobda `[n]` bilan keltirilgan.
export type ChatSource = { n: number; title: string };

// ── Bandlik arizasi ────────────────────────────────────────────────────────
// `internal_notes` va `assigned_to` bu tipda ATAYLAB YO'Q — backend ularni
// talaba javobiga umuman qo'ymaydi (alohida sxema). Agar bu yerga qo'shsak,
// ular hech qachon kelmaydi va UI bo'sh joy ko'rsatib turadi.
export type RequestType = "JOB" | "INTERNSHIP" | "TRAINEESHIP";
export type EmploymentRequest = {
  id: string;
  type: RequestType;
  status: string;
  interests: string | null;
  preferred_region: CatalogRef | null;
  work_mode: string | null;
  available_from: string | null;
  note: string | null;
  staff_reply: string | null;
  submitted_at: string | null;
  closed_at: string | null;
  closure_reason: string | null;
};
export type RequestDraft = {
  request_id: string;
  type: RequestType;
  status: string;
  draft_data: Record<string, unknown>;
  next_field: string | null;
  missing: string[];
};
export const REQUEST_TYPES: RequestType[] = ["JOB", "INTERNSHIP", "TRAINEESHIP"];
export const WORK_MODES = ["ONSITE", "REMOTE", "HYBRID", "ANY"] as const;

// ── Katalog (yo'nalish / viloyat / soha) ────────────────────────────────────
// Ro'yxat qattiq kodda EMAS: TTPU yo'nalishlari har yili o'zgarishi mumkin,
// shuning uchun ular serverdagi katalogdan olinadi.
export type CatalogOption = { id: string; code: string; label: string };
export type CatalogRef = {
  id: string;
  code: string;
  name_uz: string;
  name_ru?: string | null;
  name_en?: string | null;
};

/** `CatalogRef` dan joriy tilga mos nom; tarjima yo'q bo'lsa UZ ga qaytadi. */
export function catalogLabel(ref: CatalogRef | null | undefined, lang: string): string {
  if (!ref) return "—";
  const byLang: Record<string, string | null | undefined> = {
    ru: ref.name_ru,
    en: ref.name_en,
  };
  return byLang[lang.slice(0, 2).toLowerCase()] || ref.name_uz;
}

// `Notification` DOM'da GLOBAL tip (brauzer bildirishnomasi API'si).
// Shu nomni ishlatsak `const n: Notification = ...` jimgina DOM tipini
// olib, maydonlar mos kelmasligini kompilyator KO'RSATMASDI.
export type AppNotification = {
  id: string;
  created_at: string;
  text: string;
  channel: string;
  delivery_status: string;
  read: boolean;
};
