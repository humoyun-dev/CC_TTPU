import { req, type StaffStudentProfile } from "./api";

/** Xodim talabani tahrirlaydi (qaror LG) — har javob yangilangan profil. */
const base = (id: string) => `/admin/students/${id}`;
const send = (method: string, body?: unknown) =>
  body === undefined ? { method } : { method, body: JSON.stringify(body) };
type P = Promise<StaffStudentProfile>;

export const studentEditApi = {
  patch: (id: string, fields: Record<string, unknown>, expected: string): P =>
    req(base(id), send("PATCH", { ...fields, expected_updated_at: expected })),
  addSkill: (id: string, name: string, verified: boolean): P =>
    req(`${base(id)}/skills`, send("POST", { name, verified })),
  setSkill: (id: string, skillId: string, verified: boolean): P =>
    req(`${base(id)}/skills/${skillId}`, send("PATCH", { verified })),
  removeSkill: (id: string, skillId: string): P => req(`${base(id)}/skills/${skillId}`, send("DELETE")),
  addLanguage: (id: string, code: string, level: string): P =>
    req(`${base(id)}/languages`, send("POST", { code, level })),
  setLanguage: (id: string, langId: string, body: { level?: string; verified?: boolean }): P =>
    req(`${base(id)}/languages/${langId}`, send("PATCH", body)),
  removeLanguage: (id: string, langId: string): P => req(`${base(id)}/languages/${langId}`, send("DELETE")),
  addProject: (id: string, title: string): P => req(`${base(id)}/projects`, send("POST", { title, skills: [] })),
  patchProject: (id: string, projectId: string, body: Record<string, unknown>): P =>
    req(`${base(id)}/projects/${projectId}`, send("PATCH", body)),
  removeProject: (id: string, projectId: string): P => req(`${base(id)}/projects/${projectId}`, send("DELETE")),
  employment: (id: string, status: string, company_name: string, position: string): P =>
    req(`${base(id)}/employment`, send("POST", {
      status, company_name: company_name || null, position: position || null,
    })),
};
