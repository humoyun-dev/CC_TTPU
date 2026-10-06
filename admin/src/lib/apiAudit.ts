import { req } from "@/lib/api";

/** Faoliyat jurnali qatori (`GET /admin/audit`, 0025). */
export type AuditEntry = {
  id: string;
  actor_id: string | null;
  actor_email: string | null;
  actor_name: string | null;
  action: string;
  action_label: string | null;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown>;
  ip: string | null;
  created_at: string;
};

export const apiAudit = {
  list: (params: {
    prefix?: string;
    actor_id?: string;
    date_from?: string;
    date_to?: string;
    limit?: number;
    offset?: number;
  }) => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") p.set(k, String(v));
    }
    return req<AuditEntry[]>(`/admin/audit?${p}`);
  },
};
