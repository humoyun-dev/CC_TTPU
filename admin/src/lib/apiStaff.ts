import { req } from "./api";

/** Xodimlar bo'limi (`/admin/staff`, 0025). Talaba bu yerda boshqarilmaydi. */
export const STAFF_ROLES = ["PLACEMENT_OFFICER", "DEPARTMENT_HEAD", "SUPER_ADMIN"] as const;
export type StaffRole = (typeof STAFF_ROLES)[number];

/** Qoidalar backendda (`staff_service.workload`): yopilgan/hujjat/natija — oxirgi 30 kun. */
export type Workload = {
  open_assigned: number;
  overdue: number;
  closed_30d: number;
  documents_reviewed_30d: number;
  outcomes_30d: number;
};

export type StaffRow = {
  id: string;
  username: string | null;
  full_name: string | null;
  corporate_email: string | null;
  role: StaffRole;
  is_active: boolean;
  totp_enabled: boolean;
  last_login_at: string | null;
  created_at: string;
  workload: Workload;
};

/** Bir martalik parol o'rnatish havolasi — faqat shu javobda ko'rinadi. */
export type SetupLink = { setup_link: string; expires_at: string };

export type StaffBody = {
  username: string;
  full_name: string;
  corporate_email: string | null;
  role: StaffRole;
};

const post = <T,>(path: string, body?: unknown) =>
  req<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

export const apiStaff = {
  list: (f: { role?: string; active?: string; q?: string } = {}) => {
    const qs = new URLSearchParams(
      Object.entries(f).filter(([, v]) => v) as [string, string][],
    ).toString();
    return req<StaffRow[]>(`/admin/staff${qs ? `?${qs}` : ""}`);
  },
  create: (b: StaffBody) => post<SetupLink & { user: StaffRow }>("/admin/staff", b),
  update: (
    id: string,
    b: Partial<Omit<StaffBody, "username">> & { is_active?: boolean },
  ) => req<StaffRow>(`/admin/staff/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  resetPassword: (id: string) => post<SetupLink>(`/admin/staff/${id}/reset-password`),
  reset2fa: (id: string) => post<StaffRow>(`/admin/staff/${id}/reset-2fa`),
  logout: (id: string) => post<StaffRow>(`/admin/staff/${id}/logout`),
  reassign: (id: string, toUserId: string) =>
    post<{ moved: number }>(`/admin/staff/${id}/reassign`, { to_user_id: toUserId }),
  /** Havoladan parol o'rnatish. Javobdagi token ATAYLAB ishlatilmaydi — kirish sahifasi 2FA ni boshqaradi. */
  setPassword: (tokenValue: string, newPassword: string) =>
    post<unknown>("/auth/set-password", { token: tokenValue, new_password: newPassword }),
};
