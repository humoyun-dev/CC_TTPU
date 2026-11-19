import i18n from "@/i18n";
import { storage } from "./storage";
const BASE =
  (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "ttpu_admin_token";

export const token = {
  get: () => storage.get(TOKEN_KEY),
  set: (t: string) => storage.set(TOKEN_KEY, t),
  clear: () => storage.remove(TOKEN_KEY),
};

/**
 * Sessiya tugadi (token yaroqsiz/muddati o'tgan) — `AuthProvider` shu
 * hodisani tinglab foydalanuvchini kirish sahifasiga qaytaradi. Ilgari
 * 401 dan keyin panel ochiq qolar va har amal tushunarsiz xato berardi (A7).
 */
export const SESSION_EXPIRED = "ttpu:session-expired";

/**
 * Ro'yxat so'rovlari uchun qator chegarasi — backend maksimumi
 * (`core/pagination.py`: standart 50, ko'pi 200). Ilgari limit
 * yuborilmasdi va navbatlar 50 qatordan keyin INDAMAY kesilardi (A3).
 * Javobda jami son yo'q: aynan shuncha qator kelsa, davomi bo'lishi
 * mumkin — sahifa buni `ListCapNote` bilan aytadi.
 */
export const LIST_LIMIT = 200;
const LIMIT_QS = `limit=${LIST_LIMIT}`;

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
 * Maydon nomlari texnik (`student_id_number`) — FastAPI xabarlarini
 * tarjima qilish bu yerning ishi emas, lekin QAYSI maydon ekani
 * ko'rinishi `[object Object]` dan beqiyos yaxshi.
 */
/**
 * Pydantic xato turi -> foydalanuvchi tilidagi matn. Ilgari xom inglizcha
 * ("current_gpa: Input should be less than or equal to 5") ko'rinardi (review, qaror LG).
 * Backenddagi o'z matnimiz (`Value error, ...`) — prefikssiz o'zi.
 */
function validationText(e: { msg?: unknown; type?: unknown; ctx?: Record<string, unknown> }): string {
  const c = e.ctx ?? {};
  const limit = c.le ?? c.lt ?? c.ge ?? c.gt ?? c.max_length ?? c.min_length;
  const raw = typeof e.msg === "string" ? e.msg : "";
  switch (e.type) {
    case "less_than_equal":
    case "less_than":
      return i18n.t("validation.max", { limit });
    case "greater_than_equal":
    case "greater_than":
      return i18n.t("validation.min", { limit });
    case "string_too_long":
    case "too_long":
      return i18n.t("validation.tooLong", { limit });
    case "string_too_short":
    case "too_short":
      return i18n.t("validation.tooShort", { limit });
    case "missing":
      return i18n.t("validation.required");
    case "float_parsing":
    case "int_parsing":
    case "float_type":
    case "int_type":
    case "int_from_float":
      return i18n.t("validation.number");
    case "date_parsing":
    case "date_from_datetime_parsing":
    case "date_type":
    case "datetime_parsing":
      return i18n.t("validation.date");
    case "enum":
    case "literal_error":
    case "uuid_parsing":
    case "uuid_type":
      return i18n.t("validation.choice");
    case "value_error": {
      const own = raw.replace(/^Value error, /, "");
      return /valid email/i.test(own) ? i18n.t("validation.email") : own;
    }
    default:
      return raw || i18n.t("validation.invalid");
  }
}

function detailToText(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((e) => {
      const item = e as { loc?: unknown; msg?: unknown; type?: unknown; ctx?: Record<string, unknown> };
      const loc = Array.isArray(item.loc)
        ? item.loc.filter((p) => p !== "body").join(".")
        : "";
      const msg = validationText(item);
      // Bitta xato — odatda maydon tagida ko'rsatiladi, maydon nomi ortiqcha.
      return detail.length > 1 && loc && msg ? `${loc}: ${msg}` : msg || loc;
    });
    const text = parts.filter(Boolean).join("; ");
    if (text) return text;
  }
  return String(detail);
}

/** O'zgartiruvchi so'rov muvaffaqiyatli bo'ldi — sonlarni yangilash signali. */
export const DATA_CHANGED = "ttpu:data-changed";

/** Umumiy so'rov — bo'lim modullari (`apiMfa`, `apiStaff`, `apiApprovals`) ham shuni ishlatadi. */
export async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const t = token.get();
  if (t) headers.set("Authorization", `Bearer ${t}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  headers.set("Accept-Language", storage.get("ttpu_lang") ?? "uz");

  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  // `/auth/password` da 401 — joriy parol noto'g'ri degani, sessiya emas.
  if (res.status === 401 && t && path !== "/auth/password") {
    token.clear();
    window.dispatchEvent(new Event(SESSION_EXPIRED));
  }
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  const payload = ct.includes("application/json") ? await res.json() : await res.text();
  if (res.ok && (init.method ?? "GET").toUpperCase() !== "GET") {
    // Yon ustundagi sonlar (ochiq ishlar, tasdiqlar) shu sahifadagi amaldan
    // keyin ham yangilansin — faqat sahifa o'tishida emas.
    window.dispatchEvent(new Event(DATA_CHANGED));
  }
  if (!res.ok) {
    const raw =
      typeof payload === "object" && payload && "detail" in payload
        ? (payload as { detail: unknown }).detail
        : payload;
    throw new ApiError(res.status, detailToText(raw));
  }
  return payload as T;
}

/** Fayl yuklab olish — token sarlavhada (oddiy havola 403 olardi), `downloadReportCsv` naqshi. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const headers = new Headers({ "Accept-Language": storage.get("ttpu_lang") ?? "uz" });
  const tk = token.get();
  if (tk) headers.set("Authorization", `Bearer ${tk}`);
  const res = await fetch(`${BASE}${path}`, { headers });
  if (!res.ok) {
    const ct = res.headers.get("content-type") ?? "";
    const d = ct.includes("json") ? (await res.json()).detail : await res.text();
    throw new ApiError(res.status, detailToText(d));
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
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
  // Ko'nikmalar katalogi (3-bosqich) — formalarda taklif (datalist) uchun.
  skills: () => req<CatalogOption[]>("/catalog/SKILL/options"),
  // Xodim username + parol bilan kiradi (talaba esa @turin.uz pochtasi bilan).
  // 0025: xodimga token o'rniga 2FA chaqirig'i (`mfa` + `mfa_token`) qaytishi mumkin.
  login: (identifier: string, password: string) =>
    req<{
      access_token: string | null;
      mfa: "verify" | "setup" | null;
      mfa_token: string | null;
    }>("/auth/login", {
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
  // XODIM ro'yxati: barcha holat va ko'rinish. Ilgari bu yerda `/jobs`
  // (TALABA lentasi) turardi, ya'ni panel faqat ACTIVE + PUBLIC ni ko'rsatardi
  // va xodim o'zi yaratgan yopiq vakansiyani ko'rmasdi.
  jobs: (q: { status?: string; visibility?: string } = {}) => {
    const p = new URLSearchParams();
    if (q.status) p.set("status", q.status);
    if (q.visibility) p.set("visibility", q.visibility);
    p.set("limit", String(LIST_LIMIT));
    return req<Job[]>(`/admin/jobs?${p}`);
  },
  shortlist: (id: string, topN = 10) =>
    req<ShortlistResult>(`/admin/jobs/${id}/shortlist?top_n=${topN}`, { method: "POST" }),
  // FON rejimi: javob darhol qaytadi (`task_id`), saralash worker'da
  // ishlaydi. UI shu yo'ldan foydalanadi — nomzodlar ko'p bo'lsa sinxron
  // yo'l HTTP timeout'ga urilardi va xodim xato ko'rib, natija esa
  // bazaga yozilgan bo'lardi.
  shortlistBackground: (id: string, topN = 10) =>
    req<ShortlistResult>(
      `/admin/jobs/${id}/shortlist?top_n=${topN}&background=true`,
      { method: "POST" },
    ),
  shortlistStatus: (taskId: string) =>
    req<ShortlistStatus>(`/admin/shortlist-status/${taskId}`),
  candidates: (id: string) => req<Candidate[]>(`/admin/jobs/${id}/candidates?${LIMIT_QS}`),
  // Kanalga joylash. YOPIQ vakansiyada backend 409 qaytaradi (reja §7) —
  // UI tugmani ko'rsatmaydi, lekin yakuniy qaror backendda.
  // Yon ustun soni: faol vakansiyalarda amal kutayotgan ishlar (sahifa signallari yig'indisi).
  jobsAttention: () => req<{ jami: number; kechikkan: number }>("/admin/jobs/attention"),
  publishJob: (id: string) => req<Job>(`/admin/jobs/${id}/publish`, { method: "POST" }),
  reviewQueue: () => req<ReviewRow[]>(`/admin/documents/review-queue?${LIMIT_QS}`),
  // Korxonalar
  companies: (q?: string, includeArchived = false) => {
    const p = new URLSearchParams();
    if (q) p.set("q", q);
    if (includeArchived) p.set("include_archived", "true");
    p.set("limit", String(LIST_LIMIT));
    return req<Company[]>(`/companies?${p}`);
  },
  createCompany: (b: CompanyBody) =>
    req<Company>("/companies", { method: "POST", body: JSON.stringify(b) }),
  updateCompany: (id: string, b: Partial<CompanyBody>) =>
    req<Company>(`/companies/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  archiveCompany: (id: string) =>
    req<Company>(`/companies/${id}/archive`, { method: "POST" }),
  restoreCompany: (id: string) =>
    req<Company>(`/companies/${id}/restore`, { method: "POST" }),
  addContact: (
    id: string,
    b: { full_name: string; position?: string | null; phone?: string | null; email?: string | null; is_primary?: boolean },
  ) => req<CompanyContact>(`/companies/${id}/contacts`, { method: "POST", body: JSON.stringify(b) }),
  deleteContact: (companyId: string, contactId: string) =>
    req<void>(`/companies/${companyId}/contacts/${contactId}`, { method: "DELETE" }),
  interactions: (companyId: string) =>
    req<CompanyInteraction[]>(`/companies/${companyId}/interactions`),
  addInteraction: (companyId: string, b: CompanyInteractionBody) =>
    req<CompanyInteraction>(`/companies/${companyId}/interactions`, {
      method: "POST",
      body: JSON.stringify(b),
    }),
  completeInteractionStep: (companyId: string, id: string) =>
    req<CompanyInteraction>(`/companies/${companyId}/interactions/${id}/done`, {
      method: "POST",
    }),
  industries: () => req<CatalogOption[]>("/catalog/INDUSTRY/options"),
  regions: () => req<CatalogOption[]>("/catalog/REGION/options"),

  // Katalog boshqaruvi (`CATALOG_WRITE`). O'CHIRISH endpointi YO'Q — yozuvga
  // talaba/vakansiya havola qiladi va DB'da RESTRICT turadi, faqat
  // `is_active=false` mumkin.
  catalogItems: (type: string, includeInactive = false) =>
    req<CatalogItem[]>(
      `/catalog/${type}${includeInactive ? "?include_inactive=true" : ""}`,
    ),
  createCatalogItem: (body: CatalogItemBody) =>
    req<CatalogItem>("/catalog", { method: "POST", body: JSON.stringify(body) }),
  updateCatalogItem: (id: string, body: Partial<CatalogItemBody> & { is_active?: boolean }) =>
    req<CatalogItem>(`/catalog/${id}`, { method: "PATCH", body: JSON.stringify(body) }),

  // ── Nomzodlar ro'yxatlari (reja §8) ──────────────────────────────────
  candidateLists: (q: { company_id?: string; status?: string; mine?: boolean } = {}) => {
    const p = new URLSearchParams();
    if (q.company_id) p.set("company_id", q.company_id);
    if (q.status) p.set("status", q.status);
    if (q.mine) p.set("mine", "true");
    p.set("limit", String(LIST_LIMIT));
    return req<CandidateList[]>(`/lists?${p}`);
  },
  candidateList: (id: string) => req<CandidateList>(`/lists/${id}`),
  createCandidateList: (body: {
    company_id: string;
    title: string;
    job_id?: string | null;
    internal_notes?: string | null;
  }) => req<CandidateList>("/lists", { method: "POST", body: JSON.stringify(body) }),
  addListMember: (listId: string, student_id: string) =>
    req<CandidateList>(`/lists/${listId}/members`, {
      method: "POST",
      body: JSON.stringify({ student_id }),
    }),
  // O'CHIRISH emas — sababli olib tashlash (tarix saqlanadi).
  removeListMember: (listId: string, memberId: string, reason: string) =>
    req<CandidateList>(`/lists/${listId}/members/${memberId}/remove`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  requestListConsent: (listId: string) =>
    req<{ invited: number; skipped: number }>(`/lists/${listId}/request-consent`, {
      method: "POST",
    }),
  // Rahbar tasdig'i kerak bo'lsa (0025) taqdim etilmaydi: `shared=0` + `pending_approval`.
  shareList: (listId: string) =>
    req<{ shared: number; blocked: string[]; pending_approval?: PendingApproval }>(`/lists/${listId}/share`, {
      method: "POST",
    }),
  closeList: (listId: string, reason: string) =>
    req<CandidateList>(`/lists/${listId}/close`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  otherActiveProcesses: (studentId: string, excludeListId?: string) =>
    req<ActiveProcess[]>(
      `/lists/students/${studentId}/active-processes` +
        (excludeListId ? `?exclude_list_id=${excludeListId}` : ""),
    ),

  // ── Operatsion holat (reja §13) ──────────────────────────────────────
  // `AUDIT_READ` ostida: bu tizimning ichki holati, biznes ma'lumoti emas.
  opsHealth: () => req<OpsHealth>("/admin/ops/health"),

  // ── Kuzatuv navbati (reja §11) ───────────────────────────────────────
  followups: (q: { mine?: boolean; overdue_only?: boolean } = {}) => {
    const p = new URLSearchParams();
    if (q.mine) p.set("mine", "true");
    if (q.overdue_only) p.set("overdue_only", "true");
    p.set("limit", String(LIST_LIMIT));
    return req<StaffFollowUp[]>(`/admin/followups?${p}`);
  },
  resolveFollowup: (id: string, note: string) =>
    req<StaffFollowUp>(`/admin/followups/${id}/resolve`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),

  // ── Hisobotlar (reja §12) ────────────────────────────────────────────
  // Eksport UI BILAN BIR XIL ruxsatni ishlatadi (backend bitta bog'liqlik).
  // ── Pilot bahosi (6-bosqich) ──
  pilotSnapshots: () => req<PilotSnapshot[]>("/admin/reports/pilot/snapshots"),
  savePilotSnapshot: (body: { label: string; note?: string | null; date_from?: string | null; date_to?: string | null }) =>
    req<PilotSnapshot>("/admin/reports/pilot/snapshots", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  comparePilot: (snapshotId: string, q: Record<string, string> = {}) => {
    const p = new URLSearchParams({ snapshot_id: snapshotId });
    for (const [k, v] of Object.entries(q)) if (v) p.set(k, v);
    return req<PilotComparison>(`/admin/reports/pilot/compare?${p}`);
  },
  pilotRecords: (metric: string, q: Record<string, string> = {}) => {
    const p = new URLSearchParams({ metric });
    for (const [k, v] of Object.entries(q)) if (v) p.set(k, v);
    return req<{ metric: string; limit: number; rows: { id: string; label: string; at: string | null }[] }>(
      `/admin/reports/pilot/records?${p}`,
    );
  },
  // Bosh sahifa: kurs kesimida bandlik / amaliyot / alumni (dekan varag'i).
  courseOverview: () => req<CourseOverview>("/admin/reports/overview"),
  alumniProfile: (studentId: string) => req<AlumniProfile>(`/admin/students/${studentId}/alumni`),
  saveAlumniProfile: (studentId: string, body: Omit<AlumniProfile, "updated_at">) =>
    req<AlumniProfile>(`/admin/students/${studentId}/alumni`, { method: "PUT", body: JSON.stringify(body) }),
  // Bosh sahifa: arizalar qamrovi (reestr / ro'yxatdan o'tgan / ariza bergan).
  requestsCoverage: (year?: number) =>
    req<Coverage>(`/admin/reports/requests-coverage${year ? `?year=${year}` : ""}`),
  // AI xulosa — har bosishda tashqi AI chaqiriladi (jurnalga yoziladi).
  requestsInsight: (year: number) =>
    req<CoverageInsight>(`/admin/reports/requests-insight?year=${year}`, { method: "POST" }),
  report: (name: string, q: Record<string, string> = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) if (v) p.set(k, v);
    const qs = p.toString();
    return req<ReportPayload>(`/admin/reports/${name}${qs ? `?${qs}` : ""}`);
  },
  /**
   * Hisobotni CSV / Excel / PDF qilib yuklab oladi. `<a href>` ISHLATILMAYDI: token
   * `Authorization` sarlavhasida, ya'ni oddiy havola 403 olardi. Dosye PDF bilan bir xil
   * naqsh (`downloadDossier`).
   */
  downloadReport: async (name: string, fmt: ExportFormat, q: Record<string, string> = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) if (v) p.set(k, v);
    const qs = p.toString();
    // Ustun nomlari va yorliqlar UI tilida — brauzer tilida emas.
    const headers = new Headers({ "Accept-Language": storage.get("ttpu_lang") ?? "uz" });
    const tk = token.get();
    if (tk) headers.set("Authorization", `Bearer ${tk}`);
    const res = await fetch(`${BASE}/admin/reports/${name}.${fmt}${qs ? `?${qs}` : ""}`, {
      headers,
    });
    if (!res.ok) {
      const ct = res.headers.get("content-type") ?? "";
      const d = ct.includes("json") ? (await res.json()).detail : await res.text();
      throw new ApiError(res.status, detailToText(d));
    }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = `ttpu_${name}.${fmt}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  },

  // ── Korxona havolalari (reja §10) ────────────────────────────────────
  // XOM TOKEN faqat yaratish/rotatsiya javobida keladi — bir marta.
  // `links()` faqat prefiksni qaytaradi, tokenni qayta ko'rsatib bo'lmaydi.
  employerLinks: (listId: string) => req<EmployerLink[]>(`/lists/${listId}/links`),
  issueEmployerLink: (listId: string, ttl_days?: number) =>
    req<LinkIssued>(`/lists/${listId}/links`, {
      method: "POST",
      body: JSON.stringify({ ttl_days: ttl_days ?? null }),
    }),
  revokeEmployerLink: (linkId: string) =>
    req<EmployerLink>(`/lists/links/${linkId}/revoke`, { method: "POST" }),
  rotateEmployerLink: (linkId: string) =>
    req<LinkIssued>(`/lists/links/${linkId}/rotate`, {
      method: "POST",
      body: JSON.stringify({}),
    }),
  employerLinkLogs: (linkId: string) =>
    req<AccessLog[]>(`/lists/links/${linkId}/logs`),

  // Qo'lda natija qaydi (reja §9). `STARTED` uchun korxona/lavozim/sana SHART —
  // server 422 beradi, shuning uchun forma ularni so'raydi.
  recordOutcome: (candidacyId: string, body: OutcomeBody) =>
    req<Candidacy>(`/admin/candidacies/${candidacyId}/outcome`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  // Izohli saralash (3-bosqich): xodim talab holatini yoki umumiy xulosani
  // tuzatadi — sabab MAJBURIY. AI yakuniy "mos emas" xulosasini QO'YMAYDI.
  assessCandidacy: (candidacyId: string, body: { key: string; status: string; note: string }) =>
    req<Explanation>(`/admin/candidacies/${candidacyId}/assessment`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  candidacyHistory: (candidacyId: string) =>
    req<DecisionEvent[]>(`/admin/candidacies/${candidacyId}/history`),
  // Suhbat (4-bosqich). `scheduled_at` — `datetime-local` qiymati, zonasiz:
  // server uni markaz (Toshkent) vaqti deb qabul qiladi.
  scheduleInterview: (
    candidacyId: string,
    body: { scheduled_at: string; format: string; location?: string | null; notes?: string | null },
  ) =>
    req<Interview>(`/admin/candidacies/${candidacyId}/interviews`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateInterview: (id: string, body: Partial<Interview> & { status?: string }) =>
    req<Interview>(`/admin/interviews/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  handleFeedback: (id: string) =>
    req<EmployerFeedback>(`/admin/employer-feedback/${id}/handle`, { method: "POST" }),
  sourceVerifyDocument: (documentId: string, reference: string) =>
    req<unknown>(`/admin/documents/${documentId}/source-verify`, {
      method: "POST",
      body: JSON.stringify({ reference }),
    }),

  // Ro'yxatdan o'tish anketasi (0022): chala qolganlar va qo'lda tasdiq
  openRegistrations: () => req<OpenRegistration[]>(`/admin/registrations?${LIMIT_QS}`),
  fillRegistration: (userId: string, step: string, value: unknown) =>
    req<RegistrationState>(`/admin/registrations/${userId}`, {
      method: "PATCH",
      body: JSON.stringify({ step, value }),
    }),
  studentProfile: (studentId: string) => req<StaffStudentProfile>(`/admin/students/${studentId}`),
  // Tanlangan talabalar ustida amallar (0022)
  bulkVerifyStudents: (ids: string[]) =>
    req<{ verified: number; already: number }>("/admin/students/bulk-verify", {
      method: "POST",
      body: JSON.stringify({ student_ids: ids }),
    }),
  messageStudents: (ids: string[], text: string) =>
    req<{ queued: number; no_telegram: string[] }>("/admin/students/message", {
      method: "POST",
      body: JSON.stringify({ student_ids: ids, text }),
    }),
  /** TANLANGAN talabalar — Excel (qaror LN: "excel faqat"); token sarlavhada, oddiy havola 403 olardi. */
  exportStudents: async (ids: string[]) => {
    const headers = new Headers({
      "Content-Type": "application/json",
      "Accept-Language": storage.get("ttpu_lang") ?? "uz",
    });
    const tk = token.get();
    if (tk) headers.set("Authorization", `Bearer ${tk}`);
    const res = await fetch(`${BASE}/admin/students/export.xlsx`, {
      method: "POST",
      headers,
      body: JSON.stringify({ student_ids: ids }),
    });
    if (!res.ok) {
      const ct = res.headers.get("content-type") ?? "";
      const d = ct.includes("json") ? (await res.json()).detail : await res.text();
      throw new ApiError(res.status, detailToText(d));
    }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "ttpu_talabalar.xlsx";
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  },
  registryVerify: (studentId: string) =>
    req<{ student_id: string; registry_verified: boolean }>(
      `/admin/students/${studentId}/registry-verify`,
      { method: "POST" },
    ),

  // Talaba qidiruvi — ro'yxatga kim qo'shilishini tanlash uchun
  searchStudents: (q: Record<string, string | boolean | undefined> = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v !== undefined && v !== "" && v !== false) p.set(k, String(v));
    }
    const qs = p.toString();
    return req<StudentRow[]>(`/admin/students${qs ? `?${qs}` : ""}`);
  },

  /** Butun ro'yxat — sahifadagi qidiruv va filtrlar bo'yicha, sahifalarsiz (Excel). */
  exportStudentsList: (q: Record<string, string | boolean | undefined> = {}) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v !== undefined && v !== "" && v !== false) p.set(k, String(v));
    }
    const qs = p.toString();
    return downloadFile(`/admin/students/export.xlsx${qs ? `?${qs}` : ""}`, "ttpu_talabalar.xlsx");
  },
  /** Arizalar — Excel: bir ariza = bir qator (talaba + ariza + anketa). Filtr navbat bilan bir xil. */
  exportRequests: (
    q: { status?: string; type?: string; types?: readonly string[]; mine?: boolean; q?: string } = {},
  ) => {
    const p = new URLSearchParams();
    if (q.status) p.set("status", q.status);
    if (q.type) p.set("type", q.type);
    q.types?.forEach((x) => p.append("types", x));
    if (q.mine) p.set("mine", "true");
    if (q.q) p.set("q", q.q);
    const qs = p.toString();
    return downloadFile(`/admin/requests/export.xlsx${qs ? `?${qs}` : ""}`, "ttpu_arizalar.xlsx");
  },

  // Ariza navbati
  requests: (
    q: { status?: string; type?: string; types?: readonly string[]; mine?: boolean; q?: string } = {},
  ) => {
    const p = new URLSearchParams();
    if (q.status) p.set("status", q.status);
    if (q.type) p.set("type", q.type);
    q.types?.forEach((x) => p.append("types", x));
    if (q.mine) p.set("mine", "true");
    if (q.q?.trim()) p.set("q", q.q.trim());
    p.set("limit", String(LIST_LIMIT));
    return req<StaffRequest[]>(`/admin/requests?${p}`);
  },
  // Ochiq ishlar sonlari — yon ustundagi bo'lim belgilari manbai.
  workbench: () => req<Workbench>("/admin/workbench"),
  // Tafsilot — hujjatlar bilan. Navbat javobida `documents` bo'sh bo'ladi.
  requestDetail: (id: string) => req<StaffRequest>(`/admin/requests/${id}`),
  claimRequest: (id: string) =>
    req<StaffRequest>(`/admin/requests/${id}/claim`, { method: "POST" }),
  reviewRequest: (
    id: string,
    body: {
      status: string;
      staff_reply?: string | null;
      internal_notes?: string | null;
      closure_reason?: string | null;
    },
  ) =>
    req<StaffRequest>(`/admin/requests/${id}/review`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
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
      throw new ApiError(res.status, detailToText(d));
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
  /** 0017: pochta IXTIYORIY — botdan kelgan talabada NULL. */
  corporate_email: string | null;
  username: string | null;
  email_verified: boolean;
  /**
   * Rolning ruxsatlari — backenddagi matritsadan (`permissions.perms_for`).
   *
   * UI rollarni QO'LDA sanamaydi: ilgari qobiq `role !== "PLACEMENT_OFFICER" &&
   * role !== "SUPER_ADMIN"` deb tekshirardi va natijada `CATALOG_WRITE` huquqi
   * bor `DEPARTMENT_HEAD` umuman kira olmasdi. Matritsa yagona manba.
   */
  permissions: string[];
  /** 0025: xodim 2FA holati va ismi. */
  totp_enabled: boolean;
  full_name: string | null;
};

/** Katalog yozuvi — boshqarish ko'rinishi (3 til, kod, tartib, faollik). */
export type CatalogItem = {
  id: string;
  type: string;
  code: string;
  name_uz: string;
  name_ru: string | null;
  name_en: string | null;
  sort_order: number;
  is_active: boolean;
  aliases?: string[];
};
export type CatalogItemBody = {
  type: string;
  code: string;
  name_uz: string;
  name_ru?: string | null;
  name_en?: string | null;
  sort_order?: number;
  // Sinonimlar — `SKILL` uchun ("python3", "py" -> Python).
  aliases?: string[];
};
export const CATALOG_TYPES = ["PROGRAM", "REGION", "INDUSTRY", "SKILL"] as const;

export const LIST_STATUSES = ["DRAFT", "READY", "SHARED", "CLOSED"] as const;

/**
 * Xodim QO'LDA qayd etadigan natijalar (reja §9).
 *
 * `INTERNAL`/`INVITED`/`CONSENTED` bu ro'yxatda YO'Q: ular rozilik oqimi
 * orqali o'zgaradi (ro'yxat ekrani), xodim ularni qo'lda qo'ymaydi.
 */
export const OUTCOME_STATUSES = [
  "INTERVIEW",
  "OFFERED",
  "STARTED",
  "REJECTED",
  "WITHDRAWN",
  "CANCELLED",
] as const;
export const OUTCOME_SOURCES = ["STAFF", "STUDENT", "EMPLOYER"] as const;

// Rad / voz kechish sabab kodlari (4-bosqich) — REJECTED/WITHDRAWN da majburiy.
export const REASON_CODES = [
  "SKILLS_GAP",
  "EXPERIENCE",
  "LANGUAGE",
  "EDUCATION",
  "POSITION_FILLED",
  "SALARY",
  "LOCATION",
  "SCHEDULE",
  "NO_SHOW",
  "OTHER_OFFER",
  "STUDY",
  "NO_RESPONSE",
  "OTHER",
] as const;
export const REASON_REQUIRED = ["REJECTED", "WITHDRAWN"];
export type OfferDetails = { position?: string | null; salary?: string | null; start_date?: string | null };
export type OutcomeBody = {
  new_status: string;
  reason?: string | null;
  outcome_source?: string;
  started_on?: string | null;
  started_company_id?: string | null;
  started_position?: string | null;
  reason_code?: string | null;
  offer_details?: OfferDetails | null;
};
// ── Ishga olish jarayoni (4-bosqich) ───────────────────────────────────────
export const INTERVIEW_FORMATS = ["ONSITE", "ONLINE", "PHONE"] as const;
export type Interview = {
  id: string;
  application_id: string;
  scheduled_at: string;
  format: string;
  location: string | null;
  notes: string | null;
  status: string; // SCHEDULED | DONE | CANCELLED | NO_SHOW
  result_note: string | null;
};
export type EmployerFeedback = {
  id: string;
  decision: string; // INTERESTED | INTERVIEW | NOT_NOW | REJECTED
  reason_code: string | null;
  comment: string | null;
  proposed_times: string | null;
  handled_at: string | null;
  created_at: string;
};
export type Candidacy = {
  id: string;
  job_id: string;
  student_id: string;
  candidacy_status: string;
  status_reason: string | null;
  shared_at: string | null;
  started_on: string | null;
  started_company_id: string | null;
  started_position: string | null;
  outcome_source: string | null;
  outcome_recorded_by: string | null;
  outcome_recorded_at: string | null;
};

export type ListMember = {
  id: string;
  student_id: string;
  full_name: string;
  student_id_number: string;
  course_year?: number | null;
  candidacy_id: string | null;
  candidacy_status: string | null;
  /** Rozilik HOZIR kuchdami — nomzodlik holatidan MUSTAQIL hisoblanadi. */
  has_active_consent: boolean;
  // Korxonaga yuborilganiga 7+ kun, javob yo'q (yon ustun soni shu a'zolar).
  awaiting_employer?: boolean;
  removed_at: string | null;
  removal_reason: string | null;
};
export type CandidateList = {
  id: string;
  company_id: string;
  company_name: string;
  job_id: string | null;
  job_title: string | null;
  title: string;
  status: string;
  owner_id: string | null;
  shared_at: string | null;
  closed_at: string | null;
  closure_reason: string | null;
  internal_notes: string | null;
  members: ListMember[];
  created_at: string;
  updated_at: string;
  /** Taqdim etish rahbar tasdig'ini kutmoqda (0025). */
  pending_approval?: PendingApproval | null;
};
export type OpenRegistration = {
  user_id: string;
  telegram_id: number | null;
  language: string;
  step: string | null;
  answers: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};
export type RegistrationState = {
  step: string | null;
  completed: boolean;
  answers: Record<string, unknown>;
  verified: boolean;
  registry: string | null;
};
export type StudentRow = {
  student_id: string;
  student_name: string;
  student_id_number: string;
  program: CatalogRef | null;
  current_gpa: number | null;
  graduation_year: number | null;
  degree_level?: DegreeLevel | null;
  course_year: number | null;
  language_level: string | null;
  verified_skills: string[];
  unverified_skills: string[];
  /** Universitet ro'yxatida topildimi (0016). Korxonaga taqdim etishdan oldin. */
  registry_verified: boolean;
  // «Talabalar» bo'limi (0022)
  phone_number?: string | null;
  region?: CatalogRef | null;
  employment_status?: string | null;
  created_at?: string | null;
  /** Guruh — reestrdan (reestr bilan bog'lanmagan talabada yo'q). */
  group_name?: string | null;
  /** Faqat bitirganlarda: xodim kiritgan ma'lumot (0030). */
  alumni?: AlumniProfile | null;
};
/** Bitirganning ta'lim darajasi (bot so'raydi, 0031). */
export const DEGREE_LEVELS = ["BACHELOR", "MASTER", "PHD", "DSC"] as const;
export type DegreeLevel = (typeof DEGREE_LEVELS)[number];
export type AlumniProfile = {
  workplace: string;
  position: string;
  contact: string;
  study_place: string;
  access_granted: boolean;
  comment: string;
  /** Oxirgi ta'lim darajasi: odatda botdan keladi, xodim tuzatishi mumkin. */
  degree_level: DegreeLevel | null;
  updated_at?: string | null;
};
/** Bosh sahifa: kurs kesimidagi umumiy ko'rinish (`/admin/reports/overview`). */
export type CourseOverview = {
  courses: OverviewCourse[];
  graduated: OverviewCourse;
  alumni: { total: number; filled: number; access: number };
};
export type OverviewCourse = {
  course: number;
  students: number;
  employed: number;
  seeking: number;
  employment_rate_pct: number;
  practice: {
    started: number;
    active: number;
    completed: number;
    failed: number;
    needs_location: number;
    not_started: number;
  };
};
export type StaffStudentProfile = {
  id: string;
  user_id: string;
  first_name: string;
  last_name: string;
  student_id_number: string;
  birth_date: string | null;
  gender: string | null;
  phone_number: string | null;
  email: string | null;
  telegram_linked: boolean;
  login: string | null;
  language: string;
  program: CatalogRef | null;
  region: CatalogRef | null;
  course_year: number | null;
  /** 1-kursni boshlagan o'quv yili (0023) — kurs har 1-sentabrda o'zi oshadi. */
  cohort_year: number | null;
  graduation_year: number | null;
  current_gpa: number | null;
  language_level: string | null;
  data_source: string;
  share_with_employers: boolean | null;
  created_at: string;
  registry: {
    verified: boolean;
    verified_at: string | null;
    verified_by: string | null;
    check: string | null;
    entries: { full_name: string; birth_date: string | null; group_name: string | null; course_year: number | null; program_hint: string | null }[];
  };
  registration: {
    step: string | null;
    completed_at: string | null;
    suggestion: string | null;
    /** Botdagi har javob (kalit bor = javob berilgan, `null` = o'tkazib yuborilgan). */
    answers: Record<string, unknown>;
  } | null;
  surveys: {
    id: string;
    status: string;
    company_name: string | null;
    position: string | null;
    source: string;
    answers: Record<string, unknown>;
    created_at: string;
  }[];
  requests: { id: string; type: string; status: string; submitted_at: string | null; staff_reply: string | null; source: string | null }[];
  documents: {
    id: string;
    doc_type: string;
    status: string;
    is_shareable: boolean;
    download_url: string | null;
    created_at: string;
    checks: Record<string, boolean>;
    summary: Record<string, string>;
    review_notes: string | null;
  }[];
  applications: { id: string; job_id: string; job_title: string; company_name: string; candidacy_status: string; match_score: number | null; created_at: string }[];
  skills: { id: string; name: string; verified: boolean; source: string | null }[];
  languages: { id: string; code: string; level: string; verified: boolean }[];
  projects: { id: string; title: string; description: string | null; url: string | null; skills: string[] }[];
  updated_at: string;
  version: string; // eskirganlik tekshiruvi (`expected_version`, qaror LG)
  bio: string | null;
  work_mode: string | null;
  available_from: string | null;
  portfolio_url: string | null;
  /** Yordamchi xulosasi (qaror LF) — faqat xodimga. */
  assistant_memory: { summary: Record<string, string[]>; summarized_at: string | null } | null;
};
/**
 * Hisobot javobi. `date_field` va `denominator` MAJBURIY tushuntirish
 * maydonlari (reja §12) — UI ularni ko'rsatishi kerak, aks holda sonlar
 * nimani anglatishi noma'lum bo'lib qoladi.
 */
/** Bitta yo'nalish (kurs ichida). `by_type` — ariza turi -> soni (nollarsiz). */
export type ProgrammeCoverage = {
  program_id: string;
  label: string;
  registered: number;
  applicants: number;
  requests: number;
  by_type: Record<string, number>;
};
/** Kurs kartasi. `total` — dekanat reestri (bitirganlarda `null`: reestrda yo'q);
 *  `coverage` — foiz, denominator bo'lmasa `null` (0 emas). */
export type CourseCoverage = {
  course: number | null;
  total: number | null;
  registered: number;
  applicants: number;
  requests: number;
  coverage: number | null;
  by_type: Record<string, number>;
  programmes: ProgrammeCoverage[];
};
export type Coverage = {
  year: number;
  current_year: number;
  years: number[];
  registry_updated_at: string | null;
  kpi: {
    registry_total: number;
    registered: number;
    applicants: number;
    // Hozirgi talabalar (bitirganlarsiz) — umumiy qamrov surati.
    applicants_students: number;
    requests: number;
    coverage: number | null;
  };
  courses: CourseCoverage[];
};
export type CoverageInsight = {
  year: number;
  sample_size: number;
  summary: string | null;
  themes: { title: string; count: number }[];
  recommendations: string[];
};
export type ReportPayload = {
  date_field?: string | Record<string, string> | null;
  denominator?: string;
  caveat?: string;
  stage_source?: string;
  group_by?: string;
  group_field?: string;
  source_split?: string;
  rows?: Record<string, string | number | null>[];
  stages?: { stage: string; count: number; pct_of_invited: number | null }[];
  [k: string]: unknown;
};
export const REPORTS = [
  "summary",
  "pilot",
  "funnel",
  "shortlisting",
  "companies",
  "students",
  "staff",
  "requests",
  "unique-counts",
] as const;
export type ExportFormat = "csv" | "xlsx" | "pdf";
/** Eksporti mavjud hisobotlar (backend `_CSV_SPECS`; Excel va PDF ham shu ro'yxat bo'yicha). */
export const REPORTS_WITH_CSV = [
  "summary",
  "funnel",
  "shortlisting",
  "companies",
  "students",
  "staff",
] as const;
// ── Pilot bahosi (6-bosqich) ───────────────────────────────────────────────
export type PilotSnapshot = {
  id: string;
  label: string;
  note: string | null;
  period_from: string | null;
  period_to: string | null;
  created_at: string;
  metrics: ReportPayload;
};
export type PilotTarget = {
  key: string;
  target: string | null;
  baseline: number | null;
  current: number | null;
  delta_pct: number | null;
  status: "MET" | "NOT_MET" | "UNKNOWN" | "MANUAL" | "MEASURED";
};
export type PilotComparison = {
  boshlangich: { id: string; label: string; taken_at: string; metrics: ReportPayload };
  joriy: ReportPayload;
  maqsadlar: PilotTarget[];
};

export type OpsHealth = {
  needs_attention: number;
  outbox: {
    meaning: string;
    drain_every_seconds: number;
    by_status: Record<string, number>;
    pending_total: number;
    stuck_pending: number;
    ambiguous_deliveries: number;
    needs_attention: number;
    recent_errors: {
      channel: string;
      template_key: string;
      status: string;
      attempts: number;
      last_error: string | null;
      created_at: string;
    }[];
  };
  followups: {
    tick_every_seconds: number;
    intervals_days: number[];
    active: number;
    flagged_for_staff: number;
    overdue: number;
    unassigned: number;
    due_but_not_sent: number;
    escalation_stuck: number;
    needs_attention: number;
  };
  /**
   * Embedding navbati (migratsiya 0013): vektor so'rovdan TASHQARIDA
   * hisoblanadi, ya'ni AI xizmati o'lsa foydalanuvchi ko'rmaydi — lekin
   * kimdir ko'rishi kerak, aks holda saralash jimgina eskirgan vektorlar
   * bilan ishlayveradi.
   */
  embeddings: {
    students: { pending: number; stuck: number };
    jobs: { pending: number; stuck: number };
    knowledge: { pending: number; stuck: number };   // bilim bazasi bo'laklari (qaror LE)
    stuck_after_minutes: number;
    needs_attention: number;
  };
  /** Bugungi AI sarfi — har chaqiruv pul turadi (0015). */
  ai: {
    sana: string;
    /** `0` — cheksiz (development). */
    chegara: number;
    ishlatilgan: number;
    usullar: Record<string, number>;
    /** Qaysi provayder/model javob bergani: gemini, claude-haiku-5-5, ... (qaror LI). */
    modellar: Record<string, number>;
    /** Claude'ning bugungi taxminiy narxi, USD (tokenlardan). */
    claude_usd: number;
    needs_attention: number;
  };
  /**
   * Talabalar reestri (migratsiya 0016) — universitet ro'yxatining nusxasi.
   * `unverified_students` XODIM ishi, nosozlik emas: ular chaqirilib
   * tasdiqlanadi. `needs_attention` faqat reestr BO'SH bo'lsa yonadi.
   */
  registry: {
    active: number;
    archived: number;
    duplicate_ids: number;
    unverified_students: number;
    needs_attention: number;
  };
};

export type StaffFollowUp = {
  id: string;
  candidacy_id: string;
  stage: string;
  attempt: number;
  /** `null` — javob YO'Q; bu "yo'q" DEGANI EMAS (reja §11). */
  last_answer: boolean | null;
  last_answered_at: string | null;
  flagged_for_staff: boolean;
  assigned_to: string | null;
  due_at: string | null;
  flag_reason: string | null;
  student_name: string;
  student_id_number: string;
  company: string;
  position: string;
  candidacy_status: string;
  overdue: boolean;
};

export type EmployerLink = {
  id: string;
  candidate_list_id: string;
  /** Tokenning O'ZI emas — havolalarni ajratish uchun 12 belgi. */
  token_prefix: string;
  expires_at: string;
  revoked_at: string | null;
  rotated_from_id: string | null;
  created_at: string;
};
export type LinkIssued = {
  link: EmployerLink;
  /** XOM TOKEN — faqat shu javobda. Qayta ko'rsatib bo'lmaydi. */
  token: string;
  url_path: string;
  /** Korxonaga yuboriladigan TO'LIQ havola (server quradi). */
  url: string;
};
export type AccessLog = {
  id: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  ip: string | null;
  user_agent: string | null;
  /** `ok` yoki rad etish sababi — bloklangan urinishlar ham yoziladi. */
  outcome: string | null;
  created_at: string;
};
export type ActiveProcess = {
  list_id: string;
  title: string;
  company: string;
  status: string;
};
export type JobBody = {
  company_name: string;
  company_id?: string | null;
  title: string;
  target_program_id: string;
  min_gpa: number;
  min_language_level?: string | null;
  // Majburiy va afzal (3-bosqich). Server katalog orqali kanonik nomga keltiradi.
  required_skills: string[];
  preferred_skills?: string[];
  description: string;
  // Reja §7: ko'rinish HAYOT TSIKLIDAN alohida.
  visibility: string;
  headcount?: number | null;
  deadline?: string | null;
  region_id?: string | null;
  work_mode?: string | null;
};
export type Job = JobBody & {
  id: string;
  status: string;
  created_by: string;
  owner_id?: string | null;
  target_program?: CatalogRef | null;
  // Kanalga joylanganmi (reja §7). Bo'sh = hali joylanmagan.
  channel_message_id?: string | null;
  channel_posted_at?: string | null;
  // Nomzodlik bosqichlari soni (nollarsiz) — faqat ro'yxatda keladi.
  stage_counts?: Record<string, number>;
  // Signal: ko'rilmagan korxona fikri, natijasi yozilmagan o'tgan suhbat.
  feedback_new?: number;
  interviews_overdue?: number;
};
export const VISIBILITIES = ["PUBLIC", "PRIVATE"] as const;
export const JOB_WORK_MODES = ["ONSITE", "REMOTE", "HYBRID", "ANY"] as const;
// ── Korxonalar ─────────────────────────────────────────────────────────────
export type CompanyContact = {
  id: string;
  full_name: string;
  position: string | null;
  phone: string | null;
  email: string | null;
  is_primary: boolean;
  notes: string | null;
};
export type Company = {
  id: string;
  name: string;
  legal_name: string | null;
  industry: CatalogRef | null;
  region: CatalogRef | null;
  website: string | null;
  address: string | null;
  description: string | null;
  partnership_status: string;
  mou_signed_on: string | null;
  internal_notes: string | null;
  owner_id: string | null;
  archived_at: string | null;
  contacts: CompanyContact[];
  /** Soliq to'lovchi raqami (9 ta raqam) va kvotalar (0030). */
  stir: string | null;
  practice_quota: number;
  job_quota: number;
};
export type CompanyBody = {
  stir?: string | null;
  practice_quota?: number;
  job_quota?: number;
  name: string;
  legal_name?: string | null;
  industry_id?: string | null;
  region_id?: string | null;
  website?: string | null;
  address?: string | null;
  description?: string | null;
  partnership_status: string;
  internal_notes?: string | null;
};
// Korxona bilan aloqa tarixi (migratsiya 0018). Tarix tahrirlanmaydi —
// faqat keyingi qadam "bajarildi" deb belgilanadi.
export const INTERACTION_KINDS = ["CALL", "MEETING", "EMAIL", "MESSAGE", "VISIT", "OTHER"] as const;
export type CompanyInteraction = {
  id: string;
  kind: string;
  occurred_at: string;
  summary: string;
  contact_id: string | null;
  contact_name: string | null;
  next_step: string | null;
  next_step_due: string | null;
  next_step_done_at: string | null;
  author: string | null;
  created_at: string;
};
export type CompanyInteractionBody = {
  kind: string;
  summary: string;
  contact_id?: string | null;
  next_step?: string | null;
  next_step_due?: string | null;
};
export const PARTNERSHIP_STATUSES = [
  "PROSPECT",
  "NEGOTIATING",
  "ACTIVE",
  "PAUSED",
  "ENDED",
] as const;

// ── Bandlik arizalari navbati ──────────────────────────────────────────────
export type WorkbenchItem = {
  id: string;
  qadam?: string;
  // Korxona qadamida: xodim o'zi yozgan erkin matn (tarjima qilinmaydi).
  keyingi_qadam?: string;
  talaba?: string | null;
  tur?: string;
  holat?: string;
  muddat?: string | null;
  kechikkan?: boolean;
  bosqich?: string;
  vakansiya?: string | null;
  korxona?: string | null;
  taqdim_etilgan?: string | null;
  korxona_id?: string;
  nomzodlik_id?: string;
  qaror?: string;
  izoh?: string | null;
  hujjat_turi?: string;
  talaba_id?: string;
};
export type Workbench = {
  vaqt: string;
  arizalarim: { jami: number; kechikkan: number; elementlar: WorkbenchItem[] };
  // Son TO'LIQ, ro'yxat esa navbat boshidagi 10 ta — ikkalasi bitta shartdan.
  egasiz_navbat: { jami: number; elementlar: WorkbenchItem[] };
  kuzatuv: { jami: number; menikilar: number; elementlar: WorkbenchItem[] };
  hujjatlar: { jami: number; elementlar: WorkbenchItem[] };
  korxona_javobi_kutilmoqda: { kunlar: number; jami: number; elementlar: WorkbenchItem[] };
  // Korxona bilan kelishilgan, muddati kelgan qadamlar (migratsiya 0018).
  korxona_qadamlari: { jami: number; kechikkan: number; elementlar: WorkbenchItem[] };
  // 4-bosqich: ko'rilmagan korxona fikri va yaqin suhbatlar.
  korxona_fikri: { jami: number; elementlar: WorkbenchItem[] };
  suhbatlar: { jami: number; kechikkan: number; elementlar: WorkbenchItem[] };
  // Shu xodimning muddati o'tgan ishlari (butun bo'lim emas).
  kechikkan: number;
};
export type StaffRequest = {
  id: string;
  student_id: string;
  student_name: string | null;
  student_id_number: string | null;
  program: CatalogRef | null;
  type: string;
  status: string;
  interests: string | null;
  work_mode: string | null;
  available_from: string | null;
  note: string | null;
  staff_reply: string | null;
  internal_notes: string | null;
  assigned_to: string | null;
  submitted_at: string | null;
  due_at: string | null;
  closed_at: string | null;
  closure_reason: string | null;
  // Talabaning hujjatlari — FAQAT tafsilot so'rovida to'ladi
  // (navbatda bo'sh: har qator uchun presigned havola yasash qimmat).
  documents?: StaffRequestDoc[];
  /** Yopish rahbar tasdig'ini kutmoqda (0025). */
  pending_approval?: PendingApproval | null;
  // Talaba haqida — navbatning o'zida (egasi, 2026-10-06).
  course_year?: number | null;
  current_gpa?: number | null;
  phone_number?: string | null;
  language_level?: string | null;
  registry_verified?: boolean;
  has_telegram?: boolean;
  assignee_name?: string | null;
  preferred_region?: CatalogRef | null;
};
export const REQUEST_TYPES = ["JOB", "INTERNSHIP", "TRAINEESHIP"] as const;
/** Arizalar bo'limi: bandlik (ish + stajirovka) va amaliyot — bir ro'yxatning ikki ko'rinishi. */
export type RequestScope = "employment" | "practice";
export const REQUEST_SCOPE_TYPES: Record<RequestScope, readonly (typeof REQUEST_TYPES)[number][]> = {
  employment: ["JOB", "TRAINEESHIP"],
  practice: ["INTERNSHIP"],
};
/** Amal rahbar tasdig'ini kutmoqda — ariza/ro'yxat qatoridagi qisqa belgi (0025). */
export type PendingApproval = {
  id: string;
  kind: string;
  status: string;
  created_at: string;
};
export type StaffRequestDoc = {
  id: string;
  doc_type: string;
  status: string;
  is_shareable: boolean;
  download_url: string | null;
  created_at: string;
};
export const REQUEST_STATUSES = [
  "SUBMITTED",
  "IN_REVIEW",
  "NEEDS_INFO",
  "ELIGIBLE_POOL",
  "CLOSED",
] as const;

export type ShortlistResult = {
  scored: number;
  shortlisted: number;
  skipped_no_ai: number;
  /** FON rejimida toʻladi (sinxron yoʻlda boʻsh). */
  task_id?: string | null;
  state?: string | null;
};
export type ShortlistStatus = {
  task_id: string;
  state: string;
  result: { scored?: number; shortlisted?: number; skipped_no_ai?: number } | null;
  note: string | null;
  /** FAQAT `PROGRESS` holatida toʻladi (foiz serverda hisoblanadi). */
  done: number | null;
  total: number | null;
  percent: number | null;
};
export type Candidate = {
  application_id: string;
  student_id: string;
  student_name: string;
  student_id_number: string;
  program?: CatalogRef | null;
  current_gpa: number | null;
  graduation_year: number | null;
  /** Hisoblangan (0023): 1..4, 5 = bitirgan. */
  course_year?: number | null;
  language_level: string | null;
  verified_skills: string[];
  match_score: number | null;
  ai_reasoning: string | null;
  ai_shortlisted_at?: string | null;
  candidacy_status: string;
  explanation?: Explanation | null;
  interviews?: Interview[];
  employer_feedback?: EmployerFeedback[];
  outcome_reason_code?: string | null;
  offer_details?: OfferDetails | null;
};
// ── Izohli saralash (3-bosqich) ────────────────────────────────────────────
// MET — dalil bor; CLAIMED — talaba aytgan; UNKNOWN — ma'lumot YO'Q ("mos
// emas" EMAS); NOT_MET — ma'lum qiymat past yoki xodim shunday belgilagan.
export const MATCH_STATUSES = ["MET", "CLAIMED", "UNKNOWN", "NOT_MET"] as const;
export const VERDICTS = ["SUITABLE", "NEEDS_INFO", "NOT_SUITABLE"] as const;
export type DocChecks = {
  read: boolean;
  suspicious: boolean;
  staff_reviewed: boolean;
  source_verified: boolean;
};
export type Evidence = {
  type: string; // certificate | project | record | self | cv | staff
  id?: string | null;
  label?: string | null;
  url?: string | null;
  checks?: DocChecks | null;
};
export type AssessmentOverride = {
  status: string;
  note: string;
  author: string | null;
  at: string | null;
};
export type MatchItem = {
  key: string;
  kind: "RULE" | "REQUIRED" | "PREFERRED";
  label: string;
  status: string;
  system_status: string;
  required?: string | number | null;
  actual?: string | number | null;
  evidence: Evidence[];
  override: AssessmentOverride | null;
};
export type Explanation = {
  rules: MatchItem[];
  skills: MatchItem[];
  missing: string[];
  verdict: AssessmentOverride | null;
};
export type DecisionEvent = {
  at: string;
  kind: "status" | "assessment";
  key: string | null;
  old_status: string | null;
  status: string;
  note: string | null;
  author: string | null;
  source: string | null;
};
export type ReviewRow = {
  id: string;
  student_name: string;
  student_id_number: string;
  doc_type: string;
  // NEEDS_REVIEW (AI shubha qildi) | AI_VERIFIED (xodim tasdig'ini kutmoqda).
  status: string;
  ai_confidence_score: number | null;
  ai_extracted_data: Record<string, unknown>;
  ai_anomaly_detected: boolean;
  review_notes: string | null;
  // To'rt holat ALOHIDA (3-bosqich).
  checks?: DocChecks;
  download_url: string;
};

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
export const CEFR = ["", "A1", "A2", "B1", "B2", "C1", "C2"] as const;
export const JOB_STATUSES = ["DRAFT", "ACTIVE", "CLOSED", "ARCHIVED"] as const;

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
