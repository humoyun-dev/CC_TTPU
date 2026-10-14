import { downloadFile, req } from "./api";

/** Talabalar reestri (qaror LH) — `/admin/registry`. */
export type RegistryStatus = {
  active: number;
  archived: number;
  duplicate_ids: number;
  unverified_students: number;
  needs_attention: number;
  with_birth_date: number;
  last_import: { at: string; by: string | null; file: string | null } | null;
};
export type RegistryError = { row: number | null; column: string | null; message: string };
/** Xato bo'lsa `token`, `errors`, `error_total`, `ignored_columns` dan boshqasi `null`. */
export type RegistryPreview = {
  token: string;
  errors: RegistryError[];
  error_total: number;
  /** Tanilmagan sarlavhalar — bu ustunlar hisobga olinmadi. */
  ignored_columns: string[];
  rows: number | null;
  current_active: number | null;
  new_ids: number | null;
  deactivated: number | null;
  large_drop: boolean | null;
  verified_missing: number | null;
  will_verify: { student_id: string; student_id_number: string; full_name: string }[] | null;
  warnings: {
    duplicate_ids: string[];
    duplicate_total: number;
    collapsed: number;
    without_birth_date: number;
  } | null;
};
export type RegistryResult = { inserted: number; deactivated: number; verified: number; batch: string };

function form(fields: Record<string, string | Blob>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) f.append(k, v);
  return f;
}

export const registryApi = {
  status: () => req<RegistryStatus>("/admin/registry"),
  preview: (file: File) =>
    req<RegistryPreview>("/admin/registry/preview", { method: "POST", body: form({ file }) }),
  importFile: (file: File, token: string, acceptDrop: boolean) =>
    req<RegistryResult>("/admin/registry/import", {
      method: "POST",
      body: form({ file, token, accept_drop: String(acceptDrop) }),
    }),
  downloadTemplate: () => downloadFile("/admin/registry/template", "ttpu_reestr_shablon.xlsx"),
};
