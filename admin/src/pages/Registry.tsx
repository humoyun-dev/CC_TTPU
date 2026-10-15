import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { FileSpreadsheet } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { ApiError, errorText } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { registryApi, type RegistryPreview, type RegistryResult } from "@/lib/apiRegistry";
import { useApi } from "@/lib/useApi";
import { fmtDateTime } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { toast } from "@/components/ui/sonner";

/**
 * Talabalar reestri (qaror LH): xodim shablonni yuklaydi — avval ko'rib chiqadi
 * (xatolar, kim tasdiqlanadi, nechta ID chiqadi), keyin reestrni almashtiradi.
 * Fayl brauzerda turadi: import o'sha fayl va ko'rib chiqish tokeni bilan ketadi.
 */
export function Registry() {
  const { t } = useTranslation();
  // Texnik admin talabani ocha olmaydi (qaror LG) — unga havola o'lik bo'lib qolmasin.
  const perms = useAuth().me?.permissions ?? [];
  const status = useApi(() => registryApi.status(), []);
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<RegistryPreview | null>(null);
  const [result, setResult] = useState<RegistryResult | null>(null);
  const [notice, setNotice] = useState("");
  const [acceptDrop, setAcceptDrop] = useState(false);
  const [busy, setBusy] = useState(false);

  const check = async (f: File) => {
    setBusy(true);
    setPreview(null);
    setResult(null);
    setAcceptDrop(false);
    try {
      setPreview(await registryApi.preview(f));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const apply = async () => {
    if (!file || !preview || busy) return;   // ikki marta bosishdan himoya
    setBusy(true);
    try {
      setResult(await registryApi.importFile(file, preview.token, acceptDrop));
      setPreview(null);
      setFile(null);
      setNotice("");
      void status.reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        // Reestr o'zgargan yoki tasdiq kerak — o'sha faylni qayta tekshiramiz.
        setNotice(e.message);
        await check(file);
        return;
      }
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const reset = () => {
    setPreview(null);
    setFile(null);
    setNotice("");
  };

  const s = status.data;
  return (
    <div className="space-y-4">
      <PageHeader title={t("registry.title")} subtitle={t("registry.subtitle")} />
      <Card>
        <CardHeader>
          <CardTitle>{t("registry.current")}</CardTitle>
        </CardHeader>
        <CardContent>
          {status.error ? (
            <Alert variant="destructive">
              <AlertDescription>{status.error}</AlertDescription>
            </Alert>
          ) : !s ? (
            <SkeletonRows rows={2} />
          ) : (
            <div className="space-y-3 text-sm">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <Stat label={t("registry.active")} value={s.active} />
                <Stat label={t("registry.withBirth")} value={s.with_birth_date} />
                <Stat label={t("registry.duplicates")} value={s.duplicate_ids} />
                <Stat
                  label={t("registry.unverified")}
                  value={s.unverified_students}
                  to={perms.includes("PROFILE_VERIFY") ? "/registrations" : undefined}
                />
              </div>
              <p className="text-muted-foreground">
                {s.last_import
                  ? t("registry.lastImport", {
                      at: fmtDateTime(s.last_import.at),
                      by: s.last_import.by ?? t("registry.system"),
                      file: s.last_import.file ?? "—",
                    })
                  : t("registry.never")}
              </p>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("registry.uploadTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <ol className="list-decimal space-y-1 pl-5 text-muted-foreground">
            <li>{t("registry.step1")}</li>
            <li>{t("registry.step2")}</li>
            <li>{t("registry.step3")}</li>
          </ol>
          <Alert variant="warning">
            <AlertDescription>{t("registry.fullListWarning")}</AlertDescription>
          </Alert>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="outline"
              onClick={() => void registryApi.downloadTemplate().catch((e) => toast.error(errorText(e)))}
            >
              <FileSpreadsheet /> {t("registry.template")}
            </Button>
            {/* Brauzerning "Choose File" matni tarjima qilinmaydi — yashirin input. */}
            <input
              ref={input}
              type="file"
              accept=".xlsx"
              className="hidden"
              aria-label={t("registry.chooseFile")}
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";   // tuzatilgan o'sha nomli faylni qayta tanlash ham ishlasin
                if (!f) return;
                setFile(f);
                setNotice("");
                void check(f);
              }}
            />
            <Button onClick={() => input.current?.click()} disabled={busy}>
              {t("registry.chooseFile")}
            </Button>
            {file && <span className="text-muted-foreground">{file.name}</span>}
            {busy && <span className="text-muted-foreground">{t("common.loading")}</span>}
          </div>
          {notice && (
            <Alert variant="info">
              <AlertDescription>{notice}</AlertDescription>
            </Alert>
          )}
          {preview && (
            <PreviewView
              p={preview}
              acceptDrop={acceptDrop}
              setAcceptDrop={setAcceptDrop}
              busy={busy}
              canOpenStudent={perms.includes("CANDIDATE_READ")}
              onCancel={reset}
              onApply={apply}
            />
          )}
          {result && (
            <Alert variant="success">
              <AlertDescription>
                {t("registry.done", {
                  inserted: result.inserted,
                  deactivated: result.deactivated,
                  verified: result.verified,
                })}
              </AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function Stat({ label, value, to }: { label: string; value: number; to?: string }) {
  const body = (
    <>
      <div className="text-2xl font-semibold tabular-nums">{value.toLocaleString()}</div>
      <div className="text-xs text-muted-foreground">{label}</div>
    </>
  );
  return to ? (
    <Link to={to} className="rounded-md border p-3 hover:bg-muted/50">
      {body}
    </Link>
  ) : (
    <div className="rounded-md border p-3">{body}</div>
  );
}

function PreviewView({
  p,
  acceptDrop,
  setAcceptDrop,
  busy,
  canOpenStudent,
  onCancel,
  onApply,
}: {
  p: RegistryPreview;
  acceptDrop: boolean;
  setAcceptDrop: (v: boolean) => void;
  busy: boolean;
  canOpenStudent: boolean;
  onCancel: () => void;
  onApply: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  // Tanilmagan sarlavha: masalan, sana ustuni boshqacha yozilgan — jim tushib qolmasin.
  const ignored = p.ignored_columns.length > 0 && (
    <Alert variant="warning">
      <AlertDescription>{t("registry.ignoredColumns", { cols: p.ignored_columns.join(", ") })}</AlertDescription>
    </Alert>
  );

  if (p.errors.length) {
    return (
      <div className="space-y-2">
        {ignored}
        <Alert variant="destructive">
          <AlertDescription>{t("registry.hasErrors", { n: p.error_total })}</AlertDescription>
        </Alert>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("registry.row")}</TableHead>
              <TableHead>{t("registry.column")}</TableHead>
              <TableHead>{t("registry.problem")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {p.errors.map((e, i) => (
              <TableRow key={i}>
                <TableCell className="tabular-nums">{e.row ?? "—"}</TableCell>
                <TableCell>{e.column ?? "—"}</TableCell>
                <TableCell>{e.message}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {p.error_total > p.errors.length && (
          <p className="text-xs text-muted-foreground">
            {t("registry.moreErrors", { n: p.error_total - p.errors.length })}
          </p>
        )}
      </div>
    );
  }

  // Xato bo'lmasa server barcha maydonni to'ldiradi.
  const w = p.warnings!;
  const verify = p.will_verify ?? [];
  return (
    <div className="space-y-3">
      {ignored}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label={t("registry.inFile")} value={p.rows ?? 0} />
        <Stat label={t("registry.newIds")} value={p.new_ids ?? 0} />
        <Stat label={t("registry.deactivated")} value={p.deactivated ?? 0} />
        <Stat label={t("registry.willVerify")} value={verify.length} />
      </div>
      {verify.length > 0 && (
        <div>
          <Button variant="outline" size="sm" onClick={() => setOpen(!open)}>
            {open ? t("registry.hideList") : t("registry.showList")}
          </Button>
          {open && (
            <ul className="mt-2 max-h-64 space-y-0.5 overflow-auto">
              {verify.map((s) => (
                <li key={s.student_id}>
                  {canOpenStudent ? (
                    <Link to={`/students/${s.student_id}`} className="hover:underline">
                      {s.full_name}
                    </Link>
                  ) : (
                    s.full_name
                  )}{" "}
                  <span className="text-muted-foreground">· {s.student_id_number}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {(p.verified_missing ?? 0) > 0 && (
        <p className="text-muted-foreground">{t("registry.verifiedMissing", { n: p.verified_missing })}</p>
      )}
      {w.duplicate_total > 0 && (
        <Alert variant="warning">
          <AlertDescription>
            {t("registry.duplicateWarning", { n: w.duplicate_total, ids: w.duplicate_ids.join(", ") })}
          </AlertDescription>
        </Alert>
      )}
      {w.collapsed > 0 && <p className="text-muted-foreground">{t("registry.collapsed", { n: w.collapsed })}</p>}
      {w.without_birth_date > 0 && (
        <p className="text-muted-foreground">{t("registry.noBirth", { n: w.without_birth_date })}</p>
      )}
      {p.large_drop && (
        <Alert variant="warning">
          <AlertDescription className="space-y-2">
            <p>{t("registry.largeDrop", { n: p.deactivated, total: p.current_active })}</p>
            <label className="flex items-center gap-2">
              <Checkbox checked={acceptDrop} onCheckedChange={(v) => setAcceptDrop(v === true)} />
              {t("registry.acceptDrop", { n: p.deactivated })}
            </label>
          </AlertDescription>
        </Alert>
      )}
      <div className="flex gap-2">
        <Button variant="outline" onClick={onCancel} disabled={busy}>
          {t("registry.cancel")}
        </Button>
        <Button onClick={onApply} disabled={busy || (p.large_drop === true && !acceptDrop)}>
          {t("registry.apply")}
        </Button>
      </div>
    </div>
  );
}
