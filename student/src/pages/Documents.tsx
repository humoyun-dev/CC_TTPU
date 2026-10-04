import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { CvReview } from "@/components/Career";
import { Button } from "@/components/ui/button";
import { FileCheck2, Upload } from "lucide-react";
import { Label } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import {
  Badge,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Register,
  RegisterRow,
} from "@/components/ui/card";
import { Alert, AlertDescription, LoadError } from "@/components/ui/alert";
import { Empty } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";

const TYPES = ["LANGUAGE_CERTIFICATE", "ENGINEERING_CERTIFICATE", "RESUME_CV"];
const badge = (s: string) =>
  s === "AI_VERIFIED"
    ? "success"
    : s === "REJECTED"
      ? "destructive"
      : s === "NEEDS_REVIEW"
        ? "warning"
        : "default";

export function Documents() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.documents(), []);
  const [type, setType] = useState(TYPES[0]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const [fileName, setFileName] = useState("");

  const upload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) return;
    setBusy(true);
    setErr("");
    try {
      await api.uploadDocument(type, file);
      if (fileRef.current) fileRef.current.value = "";
      setFileName("");
      await reload();
      toast.success(t("documents.uploaded"));
    } catch (e) {
      const m = e instanceof ApiError ? e.message : t("common.error");
      setErr(m);
      toast.error(m);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("documents.title")} />
      <CvReview />
      <Card>
        <CardHeader>
          <CardTitle>{t("documents.upload")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <Label>{t("documents.type")}</Label>
            <SelectField
              value={type}
              onValueChange={setType}
              options={TYPES.map((v) => ({ value: v, label: t(`doctype.${v}`) }))}
            />
          </div>
          {/* Brauzerning o'z tugmasi ("Choose File / No file chosen") BRAUZER tilida
              chiqardi — o'zbekcha sahifada inglizcha. Input yashirin, tugma bizniki. */}
          <label className="flex w-full cursor-pointer items-center gap-3 rounded-md border border-dashed bg-muted/50 p-4 text-sm text-muted-foreground transition-colors hover:border-primary/50 hover:bg-muted">
            <input
              ref={fileRef}
              type="file"
              // `capture` YO'Q: u mobil brauzerda fayl tanlovini chetlab kamerani
              // to'g'ridan-to'g'ri ochadi — telefondagi talaba PDF CV'ni umuman
              // yuklay olmasdi. Usiz telefon "Kamera / Fayllar" tanlovini beradi.
              accept="image/*,application/pdf"
              className="sr-only"
              onChange={(e) => setFileName(e.target.files?.[0]?.name ?? "")}
            />
            <span className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground">
              {t("documents.choose")}
            </span>
            <span className="truncate">{fileName || t("documents.noFile")}</span>
          </label>
          {err && (
            <Alert variant="destructive">
              <AlertDescription>{err}</AlertDescription>
            </Alert>
          )}
          <Button onClick={upload} disabled={busy}>
            <Upload />
            {t("documents.send")}
          </Button>
        </CardContent>
      </Card>

      {loading && <Skeleton className="h-24 w-full" />}
      {error && <LoadError error={error} onRetry={reload} />}
      {!loading && !error && (data?.length ?? 0) === 0 && (
        <Empty
          icon={<FileCheck2 />}
          title={t("documents.empty")}
          description={t("documents.emptyHint")}
        />
      )}
      {data && data.length > 0 && (
        <Register>
          {data.map((d, i) => (
            <RegisterRow
              key={d.id}
              index={i}
              className="flex items-center justify-between gap-3 text-sm"
            >
              <div className="min-w-0">
                <div className="font-medium">{t(`doctype.${d.doc_type}`)}</div>
                {d.review_notes && (
                  <div className="mt-0.5 text-xs text-muted-foreground">{d.review_notes}</div>
                )}
              </div>
              {/* XOM ENUM EMAS: talaba "NEEDS_REVIEW" nimani anglatishini
                  bilmaydi. Applications.tsx da bu qoida bor, shu ekranda
                  tushib qolgan edi (brauzer sinovida aniqlandi). */}
              <Badge variant={badge(d.status)}>{t(`doc.status.${d.status}`)}</Badge>
            </RegisterRow>
          ))}
        </Register>
      )}
    </div>
  );
}
