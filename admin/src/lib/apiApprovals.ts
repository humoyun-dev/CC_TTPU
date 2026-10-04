import { req } from "./api";

/** Rahbar tasdig'i (0025) — `/admin/approvals`. */
export type ApprovalTarget = {
  // ariza
  student_name: string | null;
  student_id_number: string | null;
  request_type: string | null;
  request_status: string | null;
  // ro'yxat
  title: string | null;
  company_name: string | null;
  job_title: string | null;
  list_status: string | null;
  member_count: number | null;
  consented_count: number | null;
};

export type Approval = {
  id: string;
  kind: "REQUEST_CLOSURE" | "LIST_SHARE";
  status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
  target_type: string;
  target_id: string;
  /** Muzlatilgan amal: yopishda `reason`/`staff_reply`/`internal_notes`; tasdiqdan keyin `result`. */
  payload: {
    reason?: string;
    staff_reply?: string | null;
    internal_notes?: string | null;
    student_ids?: string[];
    result?: { shared?: number; blocked?: string[]; status?: string };
  };
  requested_by: string;
  requester_name: string | null;
  decided_by: string | null;
  decider_name: string | null;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
  target: ApprovalTarget | null;
};

export const approvalsApi = {
  list: (q: { status?: string; kind?: string } = {}) => {
    const p = new URLSearchParams({ limit: "200" });
    if (q.status) p.set("status", q.status);
    if (q.kind) p.set("kind", q.kind);
    return req<Approval[]>(`/admin/approvals?${p}`);
  },
  summary: () => req<{ pending: number }>("/admin/approvals/summary"),
  approve: (id: string, note?: string) =>
    req<Approval>(`/admin/approvals/${id}/approve`, {
      method: "POST",
      body: JSON.stringify({ note: note || null }),
    }),
  reject: (id: string, note: string) =>
    req<Approval>(`/admin/approvals/${id}/reject`, {
      method: "POST",
      body: JSON.stringify({ note }),
    }),
  cancel: (id: string) => req<Approval>(`/admin/approvals/${id}/cancel`, { method: "POST" }),
};
