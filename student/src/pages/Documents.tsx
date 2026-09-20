import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const TYPES = ["LANGUAGE_CERTIFICATE", "ENGINEERING_CERTIFICATE", "RESUME_CV"];
const badge = (s: string) =>
  s === "AI_VERIFIED" ? "green" : s === "REJECTED" ? "red" : s === "NEEDS_REVIEW" ? "yellow" : "default";

export function Documents() {
  const { t } = useTranslation();
  const { data, loading, reload } = useApi(() => api.documents(), []);
  const [type, setType] = useState(TYPES[0]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const upload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    setErr("");
    try {
      await api.uploadDocument(type, file);
      if (fileRef.current) fileRef.current.value = "";
      await reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("documents.upload")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <Label>{t("documents.type")}</Label>
            <Select value={type} onChange={(e) => setType(e.target.value)}>
              {TYPES.map((v) => (
                <option key={v} value={v}>
                  {t(`doctype.${v}`)}
                </option>
              ))}
            </Select>
          </div>
          <input
            ref={fileRef}
            type="file"
            accept="image/*,application/pdf"
            capture="environment"
            className="block w-full rounded-lg border border-dashed border-line bg-canvas p-3 text-sm text-slate-600 file:mr-3 file:rounded-md file:border-0 file:bg-brand-600 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-white hover:file:bg-brand-700"
          />
          {err && <p className="text-xs text-red-600">{err}</p>}
          <Button size="sm" onClick={upload} disabled={busy}>
            {t("documents.send")}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("documents.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {loading && <p className="text-slate-500">{t("common.loading")}</p>}
          {!loading && (data?.length ?? 0) === 0 && (
            <p className="text-slate-400">{t("documents.empty")}</p>
          )}
          {data?.map((d) => (
            <div key={d.id} className="flex items-center justify-between border-b py-2 last:border-0">
              <div>
                <div>{t(`doctype.${d.doc_type}`)}</div>
                {d.review_notes && (
                  <div className="text-xs text-slate-500">{d.review_notes}</div>
                )}
              </div>
              {/* XOM ENUM EMAS: talaba "NEEDS_REVIEW" nimani anglatishini
                  bilmaydi. Applications.tsx da bu qoida bor, shu ekranda
                  tushib qolgan edi (brauzer sinovida aniqlandi). */}
              <Badge variant={badge(d.status)}>{t(`doc.status.${d.status}`)}</Badge>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
