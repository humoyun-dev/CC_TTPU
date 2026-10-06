import { useEffect, useId, useRef, useState, type Ref } from "react";
import { useTranslation } from "react-i18next";
import { Copy, Download, TriangleAlert } from "lucide-react";
import { toast } from "sonner";
import { ApiError, errorText } from "@/lib/api";
import { apiMfa, type MfaSetupData } from "@/lib/apiMfa";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, Label } from "@/components/ui/input";

/*
 * Xodim 2FA ning umumiy qismlari — kirish sahifasi (birinchi kirishdagi
 * majburiy sozlash) va Xavfsizlik sahifasi (ixtiyoriy yoqish) BIR XIL
 * komponentdan foydalanadi: ikki nusxa bo'lsa, biri tuzatilib ikkinchisi
 * eskirib qolardi. Karta YO'Q — chaqiruvchining yuzasi ichida chiziladi.
 */

async function copyText(text: string, okMsg: string, failMsg: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(okMsg);
  } catch {
    // Xavfsiz bo'lmagan kontekst (http) yoki brauzer ruxsat bermadi.
    toast.error(failMsg);
  }
}

/**
 * 6 xonali kod maydoni: raqamdan boshqasi kiritilmaydi, 6-raqamda o'zi yuboriladi.
 * So'rov paytida O'CHIRILMAYDI — aks holda xato koddan keyin fokus yo'qolardi
 * (takroriy yuborishni chaqiruvchidagi `busy` to'xtatadi). `inputRef` — xatodan
 * keyin chaqiruvchi fokusni shu yerga qaytaradi.
 */
export function CodeField({
  label,
  value,
  onChange,
  onComplete,
  autoFocus,
  invalid,
  inputRef,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  onComplete?: (v: string) => void;
  autoFocus?: boolean;
  invalid?: boolean;
  inputRef?: Ref<HTMLInputElement>;
}) {
  const { t } = useTranslation();
  const id = useId();
  return (
    <div>
      <Label htmlFor={id}>{label}</Label>
      <Input
        ref={inputRef}
        aria-invalid={invalid || undefined}
        id={id}
        value={value}
        onChange={(e) => {
          const v = e.target.value.replace(/\D/g, "").slice(0, 6);
          onChange(v);
          if (v.length === 6 && v !== value) onComplete?.(v);
        }}
        inputMode="numeric"
        autoComplete="one-time-code"
        pattern="[0-9]*"
        maxLength={6}
        autoFocus={autoFocus}
        className="h-10 text-center text-lg tracking-[0.4em]"
      />
      <p className="mt-1 text-[11px] text-muted-foreground">{t("mfa.codeHint")}</p>
    </div>
  );
}

/**
 * Kod xatosi — tugma ostidagi mayda qizil satr EMAS, ko'zga tashlanadigan blok.
 * Egasi (2026-10-06): xato kod maydonni tozalar, "Tasdiqlash" o'chib qolar va
 * mayda yozuv ko'rinmay, tugma "ishlamayapti" bo'lib tuyulardi.
 */
export function CodeError({ message, action }: { message: string; action?: React.ReactNode }) {
  return (
    <Alert variant="destructive" role="alert">
      <TriangleAlert />
      <AlertDescription>
        <p>{message}</p>
        {action}
      </AlertDescription>
    </Alert>
  );
}

/**
 * Tiklash kodlari — FAQAT bir marta ko'rsatiladi. Xodim saqlaganini
 * tasdiqlamaguncha davom etolmaydi: aks holda telefon yo'qolganda hisobga
 * qaytish yo'li qolmaydi.
 */
export function RecoveryCodesPanel({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const { t } = useTranslation();
  const ackId = useId();
  const [ack, setAck] = useState(false);
  const text = codes.join("\n");

  const download = () => {
    const body = `${t("mfa.fileHeader")}\n${new Date().toISOString().slice(0, 10)}\n\n${text}\n`;
    const url = URL.createObjectURL(new Blob([body], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "ttpu-tiklash-kodlari.txt";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-4">
      <Alert variant="warning">
        <AlertTitle>{t("mfa.codesTitle")}</AlertTitle>
        <AlertDescription>
          <p>{t("mfa.codesWarn")}</p>
        </AlertDescription>
      </Alert>
      <ol className="grid grid-cols-2 gap-x-6 gap-y-1.5 rounded-md border bg-muted px-4 py-3 text-sm tracking-wider">
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ol>
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          size="sm"
          onClick={() => copyText(text, t("mfa.copied"), t("mfa.copyFailed"))}
        >
          <Copy aria-hidden="true" />
          {t("mfa.copy")}
        </Button>
        <Button variant="outline" size="sm" onClick={download}>
          <Download aria-hidden="true" />
          {t("mfa.download")}
        </Button>
      </div>
      <div className="flex items-start gap-2">
        <Checkbox id={ackId} checked={ack} onCheckedChange={(v) => setAck(v === true)} />
        <Label htmlFor={ackId} className="mb-0 text-[13px] leading-snug text-foreground">
          {t("mfa.ack")}
        </Label>
      </div>
      <Button className="w-full" onClick={onDone} disabled={!ack}>
        {t("mfa.continue")}
      </Button>
    </div>
  );
}

/**
 * Sozlash: QR + qo'lda kiritiladigan kalit -> kod -> tiklash kodlari.
 *
 * `mfaToken` — kirish oqimi (sessiya yo'q); bo'lmasa joriy sessiya.
 * `onFatal` — kirish oqimida 401/429: chaqiriq o'ldi, parol bosqichiga
 * qaytish kerak. Xavfsizlik sahifasida berilmaydi (u yerda 401 haqiqiy
 * sessiya tugashi va uni `req` o'zi boshqaradi).
 */
export function MfaSetup({
  mfaToken,
  onDone,
  onFatal,
  onCancel,
  cancelLabel,
}: {
  mfaToken?: string;
  onDone: (accessToken: string | null) => void;
  onFatal?: (message: string) => void;
  /** Kodlar ko'rsatilgach yashiriladi — saqlash tasdig'ini chetlab o'tib bo'lmasin. */
  onCancel?: () => void;
  cancelLabel?: string;
}) {
  const { t } = useTranslation();
  const [data, setData] = useState<MfaSetupData | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<{ list: string[]; token: string | null } | null>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const codeRef = useRef<HTMLInputElement>(null);

  const fail = (e: unknown) => {
    if (onFatal && e instanceof ApiError && (e.status === 401 || e.status === 429)) {
      onFatal(e.message);
    } else {
      setMsg(errorText(e));
    }
  };

  const load = async () => {
    setMsg("");
    setCode("");
    try {
      setData(await apiMfa.setup(mfaToken));
    } catch (e) {
      fail(e);
    }
  };

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const enable = async (value = code) => {
    if (busy) return;
    // Tugma jimgina o'chib turmaydi: to'liq bo'lmagan kodda sababi aytiladi.
    if (value.length !== 6) {
      setMsg(t("mfa.needSix"));
      codeRef.current?.focus();
      return;
    }
    setBusy(true);
    setMsg("");
    try {
      const r = await apiMfa.enable(value, mfaToken);
      setCodes({ list: r.recovery_codes, token: r.access_token });
    } catch (e) {
      setCode("");
      fail(e);
      codeRef.current?.focus();
    } finally {
      setBusy(false);
    }
  };

  if (codes) {
    return <RecoveryCodesPanel codes={codes.list} onDone={() => onDone(codes.token)} />;
  }

  if (!data) {
    return msg ? (
      <div className="space-y-3">
        <p role="alert" className="text-xs text-destructive">{msg}</p>
        <Button variant="outline" size="sm" onClick={load}>
          {t("mfa.retry")}
        </Button>
      </div>
    ) : (
      <p className="text-[13px] text-muted-foreground">{t("mfa.loading")}</p>
    );
  }

  const grouped = data.secret.match(/.{1,4}/g)?.join(" ") ?? data.secret;
  return (
    <div className="space-y-4">
      <p className="text-[13px] text-muted-foreground">{t("mfa.scan")}</p>
      <img
        src={data.qr_data_url}
        alt={t("mfa.qrAlt")}
        width={176}
        height={176}
        className="size-44 rounded-md border bg-card p-1.5"
      />
      <div>
        <p className="mb-1.5 text-xs font-medium text-muted-foreground">{t("mfa.manual")}</p>
        <div className="flex items-center gap-2">
          <span className="min-w-0 flex-1 break-all rounded-md border bg-muted px-3 py-1.5 text-[13px] tracking-wider">
            {grouped}
          </span>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label={t("mfa.copyKey")}
            title={t("mfa.copyKey")}
            onClick={() => copyText(data.secret, t("mfa.copied"), t("mfa.copyFailed"))}
          >
            <Copy aria-hidden="true" />
          </Button>
        </div>
      </div>
      <CodeField
        label={t("mfa.enterCode")}
        value={code}
        onChange={(v) => {
          setCode(v);
          if (v) setMsg("");
        }}
        onComplete={enable}
        invalid={Boolean(msg)}
        inputRef={codeRef}
      />
      {msg && (
        <CodeError
          message={msg}
          // Sir muddati o'tgan yoki ilovaga noto'g'ri qo'shilgan bo'lsa —
          // yangi QR. Eski yozuvni ilovadan o'chirish kerakligi aytiladi.
          action={
            <Button
              variant="link"
              size="sm"
              className="h-auto whitespace-normal px-0 text-left"
              onClick={load}
            >
              {t("mfa.newQr")}
            </Button>
          }
        />
      )}
      <Button className="w-full" onClick={() => enable()} disabled={busy}>
        {busy ? t("mfa.checking") : t("mfa.confirm")}
      </Button>
      {onCancel && (
        <Button variant="link" size="sm" className="h-auto px-0" onClick={onCancel}>
          {cancelLabel}
        </Button>
      )}
    </div>
  );
}
