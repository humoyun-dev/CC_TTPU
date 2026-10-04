import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type Consent, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { ShieldCheck } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Empty } from "@/components/ui/empty";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { fmtDateTime } from "@/lib/utils";

/**
 * Talabaning roziliklari (reja §8).
 *
 * Bekor qilinganlari ham KO'RSATILADI: talaba "qachon berdim, qachon bekor
 * qildim" tarixini ko'rishi kerak, va yashirilgan yozuv "hech qachon
 * bermaganman" degan noto'g'ri taassurot berardi.
 */
export function Consents() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.consents(), []);
  const active = data?.filter((c) => !c.revoked_at) ?? [];

  return (
    <div className="space-y-4">
      <PageHeader title={t("consent.title")} />

      {loading && <SkeletonRows rows={3} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {data && !data.length && (
        <Empty
          icon={<ShieldCheck />}
          title={t("consent.empty")}
          description={t("consent.emptyHint")}
        />
      )}

      {/* Bekor qilish kafolatining CHEGARASI — doimo ko'rinadigan izoh:
          talaba nimani bekor qila olishini va nimani yo'qligini oldindan
          bilishi kerak. */}
      {active.length > 0 && (
        <Alert variant="info">
          <AlertDescription>{t("consent.revokeWarning")}</AlertDescription>
        </Alert>
      )}

      {data && data.length > 0 && (
        <Register>
          {data.map((c, i) => (
            <Row key={c.id} consent={c} index={i} onChanged={reload} />
          ))}
        </Register>
      )}
    </div>
  );
}

function Row({
  consent,
  index,
  onChanged,
}: {
  consent: Consent;
  index: number;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const revoked = Boolean(consent.revoked_at);

  const revoke = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.revokeConsent(consent.id);
      toast.success(t("consent.revokedToast"));
      onChanged();
    } catch (e) {
      const m = errorText(e);
      setErr(m);
      toast.error(m);
    } finally {
      setBusy(false);
    }
  };

  // Doira: vakansiya bo'yicha bo'lsa aynan shu lavozim, aks holda butun
  // korxona. Talaba nimaga rozi bo'lganini aniq ko'rishi kerak.
  const scope = consent.job_title
    ? t("consent.scopeJob", {
        job: consent.job_title,
        company: consent.company_name ?? "—",
      })
    : t("consent.scopeCompany", { company: consent.company_name ?? "—" });

  return (
    <RegisterRow index={index} className="space-y-2 text-sm">
      <div className="flex items-center gap-2">
        <span className="font-medium">{scope}</span>
        <Badge variant={revoked ? "default" : "success"} className="ml-auto">
          {revoked ? t("consent.revoked") : t("consent.active")}
        </Badge>
      </div>

      <p className="text-xs text-muted-foreground">
        {t("consent.fieldsTitle")}:{" "}
        {consent.allowed_fields.map((f) => t(`consent.field_${f}`)).join(", ")}
      </p>
      <p className="flex flex-wrap gap-x-4 text-xs text-muted-foreground/70">
        <span>{fmtDateTime(consent.granted_at)}</span>
        {/* Kanal — kod (`web` | `bot`), foydalanuvchiga matn sifatida. */}
        {consent.channel && (
          <span>{t(`consent.channel_${consent.channel}`, { defaultValue: consent.channel })}</span>
        )}
      </p>

      {err && (
        <Alert variant="destructive">
          <AlertDescription>{err}</AlertDescription>
        </Alert>
      )}

      {/* Bekor qilish — QAYTARIB BO'LMAYDIGAN amal, shuning uchun
          tasdiqlash oynasi. Bir bosishda bekor qilinsa, talaba
          tasodifan bosib qo'yishi mumkin edi. */}
      {!revoked && (
        <Dialog>
          <DialogTrigger asChild>
            <Button size="sm" variant="outline">
              {t("consent.revokeAction")}
            </Button>
          </DialogTrigger>
          <DialogContent className="max-w-md">
            <DialogHeader>
              <DialogTitle>{t("consent.revokeAction")}</DialogTitle>
              <DialogDescription>{scope}</DialogDescription>
            </DialogHeader>
            <p className="text-[13px] text-muted-foreground">{t("consent.revokeWarning")}</p>
            <DialogFooter>
              {/* "Bekor qilish" EMAS: yonidagi tugma "Rozilikni bekor qilish" —
                  o'zbekchada ikkalasi ham "bekor qilish" edi va talaba adashardi. */}
              <DialogClose asChild>
                <Button variant="outline">{t("consent.keep")}</Button>
              </DialogClose>
              <DialogClose asChild>
                <Button variant="destructive" disabled={busy} onClick={revoke}>
                  {t("consent.revokeAction")}
                </Button>
              </DialogClose>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </RegisterRow>
  );
}
