import { req } from "./api";

/** Bilim bazasi (qaror LE) — `/admin/knowledge`. */
export type KnowledgeDoc = {
  id: string;
  title: string;
  audience: "STUDENT" | "STAFF";
  source: "UPLOAD" | "GUIDE";
  status: "PENDING" | "READY" | "FAILED";
  error: string | null;
  chunk_count: number;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
  indexed_at: string | null;
};
export type AskSource = { n: number; title: string; document_id: string; text: string };
export type AskTurn = { role: "user" | "assistant"; content: string };

function form(fields: Record<string, string | Blob | undefined>): FormData {
  const f = new FormData();
  for (const [k, v] of Object.entries(fields)) if (v !== undefined) f.append(k, v);
  return f;
}

export const knowledgeApi = {
  list: () => req<KnowledgeDoc[]>("/admin/knowledge/documents"),
  upload: (title: string, audience: string, file: File) =>
    req<KnowledgeDoc>("/admin/knowledge/documents", {
      method: "POST",
      body: form({ title, audience, file }),
    }),
  update: (id: string, p: { title?: string; audience?: string; file?: File }) =>
    req<KnowledgeDoc>(`/admin/knowledge/documents/${id}`, { method: "PUT", body: form(p) }),
  reindex: (id: string) =>
    req<KnowledgeDoc>(`/admin/knowledge/documents/${id}/reindex`, { method: "POST" }),
  remove: (id: string) => req<void>(`/admin/knowledge/documents/${id}`, { method: "DELETE" }),
  ask: (question: string, history: AskTurn[]) =>
    req<{ reply: string; sources: AskSource[] }>("/admin/knowledge/ask", {
      method: "POST",
      body: JSON.stringify({ question, history }),
    }),
};
