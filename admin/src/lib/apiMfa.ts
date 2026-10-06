import { req } from "./api";

/**
 * Xodim 2FA (TOTP, migratsiya 0025) — `/auth/2fa`.
 *
 * Kirish oqimida bearer token YO'Q (`mfa_token` bilan ishlanadi), ya'ni
 * `req` dagi "401 = sessiya tugadi" qoidasi bu yerda ishga tushmaydi:
 * 401/429 — "parol bosqichiga qayting" degani. Noto'g'ri kod esa 400.
 */
export type MfaStage = "verify" | "setup";
export type MfaSetupData = { secret: string; otpauth_uri: string; qr_data_url: string };
/** Kodlar ochiq matnda FAQAT shu javobda keladi — keyin ko'rsatib bo'lmaydi. */
export type RecoveryCodesData = { recovery_codes: string[]; access_token: string | null };
export type MfaStatus = {
  enabled: boolean;
  enabled_at: string | null;
  /** Siyosat talab qiladi — o'chirish tugmasi ko'rsatilmaydi. */
  required: boolean;
  recovery_codes_left: number;
};

const post = <T>(path: string, body: object) =>
  req<T>(path, { method: "POST", body: JSON.stringify(body) });

export const apiMfa = {
  status: () => req<MfaStatus>("/auth/2fa/status"),
  verify: (mfa_token: string, code: string) =>
    post<{ access_token: string }>("/auth/2fa/verify", { mfa_token, code }),
  /** `mfaToken` bo'lmasa — joriy sessiya (Xavfsizlik sahifasi). */
  setup: (mfaToken?: string) =>
    post<MfaSetupData>("/auth/2fa/setup", mfaToken ? { mfa_token: mfaToken } : {}),
  enable: (code: string, mfaToken?: string) =>
    post<RecoveryCodesData>("/auth/2fa/enable", { code, mfa_token: mfaToken ?? null }),
  disable: (code: string) => post<{ detail: string }>("/auth/2fa/disable", { code }),
  regenerate: (code: string) => post<RecoveryCodesData>("/auth/2fa/recovery-codes", { code }),
};
