import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, type Consent } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardContent } from "@/components/ui/card";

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

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {data && !data.length && (
        <p className="rounded-xl border border-dashed border-line bg-surface/50 p-8 text-center text-sm text-muted">
          {t("consent.empty")}
        </p>
      )}

      {active.length > 0 && (
        <p className="rounded-lg bg-canvas p-3 text-xs text-slate-600">
          {t("consent.revokeWarning")}
        </p>
      )}

      {data?.map((c) => (
        <Row key={c.id} consent={c} onChanged={reload} />
      ))}
    </div>
  );
}

function Row({ consent, onChanged }: { consent: Consent; onChanged: () => void }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const revoked = Boolean(consent.revoked_at);

  const revoke = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.revokeConsent(consent.id);
      onChanged();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "error");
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
    <Card>
      <CardContent className="space-y-2 py-3 text-sm">
        <div className="flex items-center gap-2">
          <span className="font-medium">{scope}</span>
          {revoked ? (
            <Badge className="ml-auto">{t("consent.revoked")}</Badge>
          ) : (
            <Badge className="ml-auto">{t("consent.active")}</Badge>
          )}
        </div>

        <p className="text-xs text-slate-500">
          {t("consent.fieldsTitle")}:{" "}
          {consent.allowed_fields.map((f) => t(`consent.field_${f}`)).join(", ")}
        </p>
        <p className="text-xs text-slate-400">
          {new Date(consent.granted_at).toLocaleString()}
          {consent.channel ? ` · ${consent.channel}` : ""}
        </p>

        {err && <p className="text-xs text-red-600">{err}</p>}

        {!revoked && (
          <Button size="sm" variant="outline" disabled={busy} onClick={revoke}>
            {t("consent.revokeAction")}
          </Button>
        )}
      </CardContent>
    </Card>
  );
}
