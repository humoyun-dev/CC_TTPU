import { useId, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { toast } from "sonner";
import { PageHeader } from "@/components/AppShell";
import { MfaSetup, RecoveryCodesPanel } from "@/components/mfa/MfaSetup";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { api, errorText } from "@/lib/api";
import { apiMfa } from "@/lib/apiMfa";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/useApi";
import { fmtDate } from "@/lib/utils";

// Backend `PASSWORD_MIN_LENGTH` — oldindan aytamiz, aks holda xodim xom 422 ni ko'rardi.
const PASSWORD_MIN = 8;

type Mode = "enable" | "regen" | "disable" | null;

/**
 * Xavfsizlik — xodimning o'z hisobi: 2FA holati, tiklash kodlari, parol.
 * Bitta Register ichida ikki qator (kartalar ichida karta yo'q).
 */
export function Security() {
  const { t } = useTranslation();
  const { refresh } = useAuth();
  const { data: st, error, loading, reload } = useApi(apiMfa.status, []);
  const [mode, setMode] = useState<Mode>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  const finish = () => {
    setMode(null);
    setCodes(null);
    void reload();
    void refresh(); // `me.totp_enabled`
  };

  let body;
  if (codes) {
    body = <RecoveryCodesPanel codes={codes} onDone={finish} />;
  } else if (mode === "enable") {
    body = (
      <MfaSetup
        onDone={() => {
          toast.success(t("security.enabledToast"));
          finish();
        }}
        onCancel={() => setMode(null)}
        cancelLabel={t("common.cancel")}
      />
    );
  } else if (mode === "regen") {
    body = (
      <CodeConfirm
        hint={t("security.regenHint")}
        action={t("security.regen")}
        onCancel={() => setMode(null)}
        onSubmit={async (code) => setCodes((await apiMfa.regenerate(code)).recovery_codes)}
      />
    );
  } else if (mode === "disable") {
    body = (
      <CodeConfirm
        hint={t("security.disableHint")}
        action={t("security.disable")}
        danger
        onCancel={() => setMode(null)}
        onSubmit={async (code) => {
          toast.success((await apiMfa.disable(code)).detail);
          finish();
        }}
      />
    );
  } else if (st?.enabled) {
    body = (
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" onClick={() => setMode("regen")}>
          {t("security.regen")}
        </Button>
        {!st.required && (
          <Button variant="ghost" size="sm" onClick={() => setMode("disable")}>
            {t("security.disable")}
          </Button>
        )}
      </div>
    );
  } else if (st) {
    body = (
      <Button size="sm" onClick={() => setMode("enable")}>
        {t("security.enable")}
      </Button>
    );
  }

  return (
    <>
      <PageHeader title={t("security.title")} subtitle={t("security.subtitle")} />
      <Register>
        <RegisterRow className="space-y-3 hover:bg-transparent">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <h2 className="text-sm font-semibold">{t("security.mfaTitle")}</h2>
              {st && (
                <p className="mt-0.5 max-w-[68ch] text-[13px] text-muted-foreground">
                  {st.enabled
                    ? `${t("security.since", { date: fmtDate(st.enabled_at) })} · ${t(
                        "security.codesLeft",
                        { count: st.recovery_codes_left },
                      )}`
                    : t("security.offHint")}
                </p>
              )}
              {st?.enabled && st.required && (
                <p className="mt-0.5 max-w-[68ch] text-[13px] text-muted-foreground">
                  {t("security.requiredHint")}
                </p>
              )}
            </div>
            {st && (
              <Badge variant={st.enabled ? "success" : "default"}>
                {st.enabled ? t("security.on") : t("security.off")}
              </Badge>
            )}
          </div>
          {loading && !st && <p className="text-[13px] text-muted-foreground">{t("common.loading")}</p>}
          {error && (
            <div className="flex items-center gap-3">
              <p role="alert" className="text-xs text-destructive">{error}</p>
              <Button variant="outline" size="sm" onClick={() => void reload()}>
                {t("mfa.retry")}
              </Button>
            </div>
          )}
          <div className="max-w-sm">{body}</div>
        </RegisterRow>
        <RegisterRow className="space-y-3 hover:bg-transparent">
          <div>
            <h2 className="text-sm font-semibold">{t("security.passwordTitle")}</h2>
            <p className="mt-0.5 max-w-[68ch] text-[13px] text-muted-foreground">
              {t("security.passwordHint")}
            </p>
          </div>
          <PasswordForm />
        </RegisterRow>
      </Register>
    </>
  );
}

/** Joriy kod (ilovadagi yoki tiklash kodi) bilan tasdiqlanadigan amal. */
function CodeConfirm({
  hint,
  action,
  danger,
  onSubmit,
  onCancel,
}: {
  hint: string;
  action: string;
  danger?: boolean;
  onSubmit: (code: string) => Promise<void>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const id = useId();
  const [code, setCode] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy || !code.trim()) return;
    setBusy(true);
    setMsg("");
    try {
      await onSubmit(code.trim());
    } catch (err) {
      setCode("");
      setMsg(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-[13px] text-muted-foreground">{hint}</p>
      <div>
        <Label htmlFor={id}>{t("security.currentCode")}</Label>
        <Input
          id={id}
          value={code}
          onChange={(e) => setCode(e.target.value)}
          autoComplete="one-time-code"
          autoCapitalize="none"
          spellCheck={false}
          maxLength={20}
          autoFocus
          className="tracking-wider"
        />
      </div>
      {msg && <p role="alert" className="text-xs text-destructive">{msg}</p>}
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          size="sm"
          variant={danger ? "destructive" : "default"}
          disabled={busy || !code.trim()}
        >
          {action}
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
      </div>
    </form>
  );
}

function PasswordForm() {
  const { t } = useTranslation();
  const { logout } = useAuth();
  const ids = { cur: useId(), next: useId(), rep: useId() };
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [rep, setRep] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (next.length < PASSWORD_MIN) return setMsg(t("security.passwordShort", { min: PASSWORD_MIN }));
    if (next !== rep) return setMsg(t("security.passwordMismatch"));
    setBusy(true);
    setMsg("");
    try {
      await api.changePassword(cur, next);
      // Server barcha sessiyalarni bekor qildi (shu jumladan joriysini) —
      // yashirin 401 kutmasdan, aniq aytib, kirish sahifasiga qaytaramiz.
      toast.success(t("security.passwordChanged"));
      logout();
    } catch (err) {
      setMsg(errorText(err));
      setBusy(false);
    }
  };

  return (
    <form className="max-w-sm space-y-3" onSubmit={submit}>
      <div>
        <Label htmlFor={ids.cur}>{t("security.currentPassword")}</Label>
        <Input
          id={ids.cur}
          type="password"
          value={cur}
          onChange={(e) => setCur(e.target.value)}
          autoComplete="current-password"
        />
      </div>
      <div>
        <Label htmlFor={ids.next}>{t("security.newPassword")}</Label>
        <Input
          id={ids.next}
          type="password"
          value={next}
          onChange={(e) => setNext(e.target.value)}
          autoComplete="new-password"
        />
      </div>
      <div>
        <Label htmlFor={ids.rep}>{t("security.repeatPassword")}</Label>
        <Input
          id={ids.rep}
          type="password"
          value={rep}
          onChange={(e) => setRep(e.target.value)}
          autoComplete="new-password"
        />
      </div>
      {msg && <p role="alert" className="text-xs text-destructive">{msg}</p>}
      <Button type="submit" size="sm" disabled={busy || !cur || !next || !rep}>
        {t("security.changePassword")}
      </Button>
    </form>
  );
}
