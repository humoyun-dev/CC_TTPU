import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import {
  api,
  catalogLabel,
  REQUEST_STATUSES,
  REQUEST_SCOPE_TYPES,
  type RequestScope,
  type StaffRequest,
  errorText,
} from "@/lib/api";
import { courseLabel } from "@/lib/course";
import { cn, fmtDate } from "@/lib/utils";
import { approvalsApi } from "@/lib/apiApprovals";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import { Download, ExternalLink, RefreshCw, Search } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { toast } from "@/components/ui/sonner";
import { ListCapNote } from "@/components/ui/empty";
import { Badge, Card, CardContent, Register, RegisterRow } from "@/components/ui/card";

/**
 * Bandlik arizalari navbati — xodim ekrani.
 *
 * `internal_notes` FAQAT shu yerda ko'rinadi: talaba javobida u umuman yo'q
 * (backend alohida sxema ishlatadi), shuning uchun uni xodim ekranida
 * ko'rsatish xavfsiz.
 */
export function Requests({ scope = "employment" }: { scope?: RequestScope }) {
  const { t, i18n } = useTranslation();
  // Ish joyidan kelgan havola: `?mine=1` — filtr saqlanadi, `?id=` — o'sha
  // ariza darhol ochiladi. Ilgari "Ochish" filtrsiz ro'yxatga tashlardi va
  // koordinator arizani ism bo'yicha qayta qidirardi.
  const [params, setParams] = useSearchParams();
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [mine, setMine] = useState(params.get("mine") === "1");
  // Qidiruv — ism yoki talaba ID; har harfda so'rov ketmasin.
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const id = setTimeout(() => setQ(search), 300);
    return () => clearTimeout(id);
  }, [search]);
  // Bo'lim turlari. `?id=` bilan kelgan havola (ish joyi) boshqa bo'limdagi arizani ham
  // topishi kerak — shuning uchun id bor paytda bo'lim cheklovi yo'q.
  const scopeTypes = REQUEST_SCOPE_TYPES[scope];
  const focusIdNow = params.get("id");
  const types = focusIdNow ? undefined : scopeTypes;
  const { data, loading, error, reload } = useApi(
    () => api.requests({ status: status || undefined, type: type || undefined, types, mine, q }),
    [status, type, scope, focusIdNow, mine, q],
  );
  const [open, setOpen] = useState<StaffRequest | null>(null);
  const focusId = params.get("id");
  useEffect(() => {
    const r = focusId ? data?.find((x) => x.id === focusId) : undefined;
    if (!r) return;
    setOpen(r);
    // Bir marta: parametr olib tashlanmasa, oyna yopilib ro'yxat yangilanganda
    // ariza qayta ochilaverardi.
    setParams(
      (p) => {
        p.delete("id");
        return p;
      },
      { replace: true },
    );
  }, [focusId, data, setParams]);
  const [err, setErr] = useState("");
  const [exporting, setExporting] = useState(false);
  // Excel: bir ariza = bir qator (talaba + ariza + anketa); sahifadagi filtrlar bo'yicha (qaror LN).
  const exportXlsx = async () => {
    setExporting(true);
    try {
      await api.exportRequests({ status: status || undefined, type: type || undefined, types: scopeTypes, mine, q });
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setExporting(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t(scope === "practice" ? "requests.titlePractice" : "requests.title")} />

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3">
          <div className="min-w-56 flex-1">
            <Label htmlFor="req-search">{t("requests.search")}</Label>
            <div className="relative">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
              />
              <Input
                id="req-search"
                type="search"
                className="pl-8"
                placeholder={t("requests.searchPlaceholder")}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
          </div>
          <div className="w-44">
            <Label>{t("requests.type")}</Label>
            <SelectField
              value={type || "ALL"}
              onValueChange={(v) => setType(v === "ALL" ? "" : v)}
              options={[
                { value: "ALL", label: t("requests.allTypes") },
                ...scopeTypes.map((x) => ({ value: x, label: t(`requests.type_${x}`) })),
              ]}
            />
          </div>
          <div className="w-52">
            <Label>{t("requests.status")}</Label>
            <SelectField
              value={status || "ALL"}
              onValueChange={(v) => setStatus(v === "ALL" ? "" : v)}
              options={[
                { value: "ALL", label: t("requests.allStatuses") },
                ...REQUEST_STATUSES.map((s) => ({
                  value: s,
                  label: t(`requests.status_${s}`, { defaultValue: s }),
                })),
              ]}
            />
          </div>
          {/* Radix `Checkbox`: nativ katakcha uslubga bo'ysunmaydi va
              fokus ko'rsatkichi brauzerga qarab har xil chiziladi. */}
          <label className="flex h-9 items-center gap-2 text-sm">
            <Checkbox checked={mine} onCheckedChange={(v) => setMine(v === true)} />
            {t("requests.onlyMine")}
          </label>
          <Button variant="outline" className="ml-auto" disabled={exporting} onClick={exportXlsx}>
            <Download />
            {t("requests.exportXlsx")}
          </Button>
          <Button variant="outline" onClick={reload}>
            <RefreshCw />
            {t("common.refresh")}
          </Button>
        </CardContent>
      </Card>

      {loading && <p className="text-sm text-muted-foreground">{t("common.loading")}</p>}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {!loading && !error && !data?.length && <p className="text-sm text-muted-foreground">{t("requests.empty")}</p>}

      {/* Registr: navbat — ketma-ket ko'rib chiqiladigan qatorlar.
          Xom enum kodlari (`SUBMITTED`, `JOB`, `HYBRID`) endi tarjima
          qilinadi: baza kodini foydalanuvchiga ko'rsatish tizimni
          tugallanmagan qilib ko'rsatadi. */}
      {data && data.length > 0 && (
        <Register>
          {data.map((r) => (
            <RegisterRow key={r.id} className="space-y-2 text-sm">
              {/* 1-qator: KIM — ism profilga havola, kurs, yo'nalish, GPA, reestr. */}
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <Link
                  to={`/students/${r.student_id}`}
                  className="font-semibold text-foreground underline-offset-4 hover:text-brand-700 hover:underline"
                >
                  {r.student_name ?? "—"}
                </Link>
                <span className="text-xs tabular-nums text-muted-foreground">{r.student_id_number}</span>
                <span className="text-xs text-muted-foreground">{courseLabel(t, r.course_year)}</span>
                <span className="text-xs text-muted-foreground">
                  {catalogLabel(r.program, i18n.language)}
                </span>
                {r.current_gpa != null && (
                  <span className="text-xs tabular-nums text-muted-foreground">GPA {r.current_gpa.toFixed(2)}</span>
                )}
                {r.registry_verified ? (
                  <Badge variant="success">{t("requests.verified")}</Badge>
                ) : (
                  <Badge variant="warning">{t("requests.notVerified")}</Badge>
                )}
                {/* Yopish rahbar tasdig'ini kutmoqda (0025) — xato emas, kutish. */}
                {r.pending_approval && (
                  <Badge variant="warning" className="ml-auto">
                    {t("approvals.pendingBadge")}
                  </Badge>
                )}
                <Badge className={r.pending_approval ? "" : "ml-auto"}>
                  {t(`requests.status_${r.status}`)}
                </Badge>
              </div>
              {/* 2-qator: NIMA va QACHON — tur, sharoit, sanalar, mas'ul. */}
              <p className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground">
                <span className="font-medium text-foreground">{t(`requests.type_${r.type}`)}</span>
                {r.work_mode && <span>{t(`requests.mode_${r.work_mode}`)}</span>}
                {r.preferred_region && <span>{catalogLabel(r.preferred_region, i18n.language)}</span>}
                {r.available_from && (
                  <span>
                    {t("requests.availableFrom")}: {fmtDate(r.available_from)}
                  </span>
                )}
                {r.submitted_at && (
                  <span className="tabular-nums">
                    {t("requests.submitted")}: {fmtDate(r.submitted_at)}
                  </span>
                )}
                <DueMark r={r} />
                <span>
                  {t("requests.assignee")}:{" "}
                  <span className={cn("font-medium", r.assignee_name ? "text-foreground" : "")}>
                    {r.assignee_name ?? t("requests.unassigned")}
                  </span>
                </span>
              </p>
              {r.interests && <p className="line-clamp-2">{r.interests}</p>}
              {r.note && <p className="line-clamp-2 text-muted-foreground">{r.note}</p>}
              {r.internal_notes && (
                <p className="rounded-sm border border-border bg-muted px-2 py-1.5 text-xs text-muted-foreground">
                  {t("requests.internal")}: {r.internal_notes}
                </p>
              )}
              <div className="flex gap-2 pt-1">
                {!r.assigned_to && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={async () => {
                      setErr("");
                      try {
                        await api.claimRequest(r.id);
                        reload();
                      } catch (e) {
                        setErr(errorText(e));
                      }
                    }}
                  >
                    {t("requests.claim")}
                  </Button>
                )}
                <Button size="sm" onClick={() => setOpen(r)}>
                  {t("requests.review")}
                </Button>
                <Button size="sm" variant="ghost" asChild>
                  <Link to={`/students/${r.student_id}`}>{t("requests.openProfile")}</Link>
                </Button>
                {r.pending_approval && (
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={async () => {
                      setErr("");
                      try {
                        await approvalsApi.cancel(r.pending_approval!.id);
                        toast.success(t("approvals.withdrawnToast"));
                        reload();
                      } catch (e) {
                        setErr(errorText(e));
                      }
                    }}
                  >
                    {t("approvals.withdraw")}
                  </Button>
                )}
              </div>
            </RegisterRow>
          ))}
        </Register>
      )}

      {err && (
        <Alert variant="destructive">
          <AlertDescription>{err}</AlertDescription>
        </Alert>
      )}

      {/* Ko'rib chiqish — MODAL oyna. Ilgari forma sahifaning PASTIGA
          qo'shilardi: unga yetish uchun aylantirish kerak edi va u qaysi
          arizaga tegishli ekani ko'rinmasdi. */}
      <Dialog open={open !== null} onOpenChange={(v) => !v && setOpen(null)}>
        <DialogContent className="max-h-[90vh] max-w-3xl overflow-y-auto">
          {open && (
            <ReviewForm
              request={open}
              onDone={() => {
                setOpen(null);
                reload();
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

/**
 * Arizani ko'rib chiqish formasi. Talaba profilida ham ishlatiladi (0022):
 * u yerda ariza mazmuni tepada alohida chiziladi, shuning uchun `embedded`
 * sarlavhani yashiradi.
 */
export function ReviewForm({
  request,
  onDone,
  embedded = false,
}: {
  request: StaffRequest;
  onDone: () => void;
  embedded?: boolean;
}) {
  const { t } = useTranslation();
  // TAFSILOT alohida yuklanadi — talabaning hujjatlari FAQAT shu yerda
  // keladi (navbat javobida ular bo'sh). Xodim CV'ni ko'rmasdan qaror
  // qabul qilishga majbur edi: hujjat alohida navbatda yotardi.
  const { data: detail } = useApi(() => api.requestDetail(request.id), [request.id]);
  const docs = detail?.documents ?? [];
  const [status, setStatus] = useState(request.status);
  const [reply, setReply] = useState(request.staff_reply ?? "");
  const [notes, setNotes] = useState(request.internal_notes ?? "");
  // Yopilgan arizani tahrirlash: sabab o'zidan to'ldiriladi — xodim imloni
  // tuzatish uchun sababni qayta yozishga majbur bo'lmasin (server ham endi
  // yopilgan arizani qayta YOPMAYDI: `closed_at` va tarix o'zgarmaydi).
  const wasClosed = request.status === "CLOSED";
  const [closure, setClosure] = useState(wasClosed ? (request.closure_reason ?? "") : "");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  // CLOSED uchun sabab MAJBURIY — server ham rad etadi, lekin tugmani oldindan
  // o'chirib qo'yish xatoni kutmasdan ko'rsatadi.
  const needsReason = status === "CLOSED";
  // Yopish allaqachon rahbar tasdig'ini kutmoqda (0025): qayta yuborish yangi
  // narsa bermaydi (server o'sha so'rovni qaytaradi) — tugma o'chiriladi.
  const closeWaits = needsReason && Boolean(request.pending_approval);

  return (
    <>
      {!embedded && (
        <DialogHeader>
          <DialogTitle>{t("requests.review")}</DialogTitle>
          <DialogDescription>
            {request.student_name ?? "—"} · {request.student_id_number}
          </DialogDescription>
        </DialogHeader>
      )}
      {/* Profilda talaba allaqachon ko'rinib turadi — u yerda takrorlanmaydi. */}
      {!embedded && <RequestSummary r={detail ?? request} />}
      <div className="space-y-3">
        <div>
          <Label>{t("requests.status")}</Label>
          {/* Radix tanlovi: tanlangan qiymat belgilanadi, klaviatura
              bilan yurish va harf bo'yicha qidirish ishlaydi. */}
          <SelectField
            value={status}
            onValueChange={setStatus}
            options={REQUEST_STATUSES.map((s) => ({
              value: s,
              label: t(`requests.status_${s}`, { defaultValue: s }),
            }))}
          />
        </div>
        {docs.length > 0 && (
          <div className="rounded-md border p-3">
            <Label>{t("requests.documents")}</Label>
            <ul className="mt-1 space-y-1 text-sm">
              {docs.map((d) => (
                <li key={d.id} className="flex items-center gap-2">
                  <span>{t(`doctype.${d.doc_type}`, { defaultValue: d.doc_type })}</span>
                  <Badge variant={d.is_shareable ? "success" : "default"}>
                    {t(`students.docWhy.${d.status}`, { defaultValue: d.status })}
                  </Badge>
                  {d.is_shareable && (
                    <span className="text-xs text-muted-foreground">{t("requests.docShareable")}</span>
                  )}
                  {/* Havola bo'lmasligi mumkin: saqlash xizmati javob
                      bermasa server `null` qaytaradi va ekran baribir
                      ochiladi. */}
                  {d.download_url ? (
                    <a
                      className="ml-auto text-xs text-brand-700 underline"
                      href={d.download_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {t("requests.docOpen")}
                    </a>
                  ) : (
                    <span className="ml-auto text-xs text-muted-foreground">
                      {t("requests.docUnavailable")}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        <div>
          <Label>{t("requests.reply")}</Label>
          <Textarea value={reply} onChange={(e) => setReply(e.target.value)} />
          <p className="mt-1 text-xs text-muted-foreground">{t("requests.replyHint")}</p>
        </div>
        <div>
          <Label>{t("requests.internal")}</Label>
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
          <p className="mt-1 text-xs text-muted-foreground">{t("requests.internalHint")}</p>
        </div>
        {needsReason && !closeWaits && (
          <div>
            <Label>{t("requests.closureReason")}</Label>
            <Input value={closure} onChange={(e) => setClosure(e.target.value)} />
          </div>
        )}
        {closeWaits && (
          <Alert variant="warning">
            <AlertDescription>{t("approvals.closeWaits")}</AlertDescription>
          </Alert>
        )}
        {err && (
          <Alert variant="destructive">
            <AlertDescription>{err}</AlertDescription>
          </Alert>
        )}
      </div>
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="outline">{t("common.cancel")}</Button>
        </DialogClose>
        <Button
          disabled={busy || closeWaits || (needsReason && !wasClosed && !closure.trim())}
          onClick={async () => {
            setBusy(true);
            setErr("");
            try {
              const saved = await api.reviewRequest(request.id, {
                status,
                staff_reply: reply || null,
                internal_notes: notes || null,
                closure_reason: closure || null,
              });
              // Natija TOAST bilan: modal yopiladi, ya'ni forma ichidagi
              // "saqlandi" matni ko'rinmay qolardi. Yopish rahbar tasdig'iga
              // ketgan bo'lsa ariza HALI ochiq — buni aniq aytamiz.
              if (needsReason && saved.pending_approval) toast.info(t("approvals.sentForApproval"));
              else toast.success(t("requests.saved"));
              onDone();
            } catch (e) {
              const m = errorText(e);
              setErr(m);
              toast.error(m);
            } finally {
              setBusy(false);
            }
          }}
        >
          {t("requests.save")}
        </Button>
      </DialogFooter>
    </>
  );
}

/** Muddat: ochiq arizada o'tib ketgan bo'lsa — signal (amal kutilmoqda). */
function DueMark({ r }: { r: StaffRequest }) {
  const { t } = useTranslation();
  if (!r.due_at || r.status === "CLOSED") return null;
  const late = new Date(r.due_at).getTime() < Date.now();
  return late ? (
    <Badge variant="signal" className="tabular-nums">
      {t("requests.overdue")}: {fmtDate(r.due_at)}
    </Badge>
  ) : (
    <span className="tabular-nums">
      {t("requests.due")}: {fmtDate(r.due_at)}
    </span>
  );
}

/**
 * Ko'rib chiqish oynasi tepasi — talaba va ariza haqida HAMMASI bir joyda.
 *
 * Egasi (2026-10-06): oynada faqat ism va ID bor edi, talabaning o'zini
 * ochib bo'lmasdi — kurs, GPA, aloqa yoki to'liq profil uchun navbatdan
 * chiqib, talabani qayta qidirish kerak edi.
 */
function RequestSummary({ r }: { r: StaffRequest }) {
  const { t, i18n } = useTranslation();
  const fact = (label: string, value: React.ReactNode) => (
    <div className="min-w-0">
      <dt className="text-[11px] text-muted-foreground">{label}</dt>
      <dd className="truncate text-[13px] font-medium">{value ?? "—"}</dd>
    </div>
  );
  return (
    <div className="space-y-3 rounded-lg border bg-muted/40 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold">{r.student_name ?? "—"}</p>
        <Button size="sm" variant="outline" asChild>
          <Link to={`/students/${r.student_id}`}>
            {t("requests.openProfile")}
            <ExternalLink aria-hidden="true" />
          </Link>
        </Button>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 sm:grid-cols-4">
        {fact(t("requests.studentId"), <span className="tabular-nums">{r.student_id_number}</span>)}
        {fact(t("requests.course"), courseLabel(t, r.course_year))}
        {fact(t("requests.program"), catalogLabel(r.program, i18n.language))}
        {fact("GPA", r.current_gpa != null ? <span className="tabular-nums">{r.current_gpa.toFixed(2)}</span> : null)}
        {fact(
          t("requests.phone"),
          r.phone_number ? (
            <a className="tabular-nums text-brand-700 hover:underline" href={`tel:${r.phone_number}`}>
              {r.phone_number}
            </a>
          ) : null,
        )}
        {fact(t("requests.telegram"), r.has_telegram ? t("requests.telegramYes") : t("requests.telegramNo"))}
        {fact(t("requests.language"), r.language_level)}
        {fact(t("requests.registry"), r.registry_verified ? t("requests.verified") : t("requests.notVerified"))}
      </dl>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 border-t pt-2 sm:grid-cols-4">
        {fact(t("requests.type"), t(`requests.type_${r.type}`))}
        {fact(t("requests.workMode"), r.work_mode ? t(`requests.mode_${r.work_mode}`) : null)}
        {fact(t("requests.region"), r.preferred_region ? catalogLabel(r.preferred_region, i18n.language) : null)}
        {fact(t("requests.availableFrom"), r.available_from ? fmtDate(r.available_from) : null)}
        {fact(t("requests.submitted"), r.submitted_at ? fmtDate(r.submitted_at) : null)}
        {fact(t("requests.due"), r.due_at ? <DueMark r={r} /> : null)}
        {fact(t("requests.assignee"), r.assignee_name ?? t("requests.unassigned"))}
      </dl>
      {(r.interests || r.note) && (
        <div className="space-y-1 border-t pt-2 text-[13px]">
          {r.interests && (
            <p>
              <span className="text-muted-foreground">{t("requests.interests")}: </span>
              {r.interests}
            </p>
          )}
          {r.note && (
            <p>
              <span className="text-muted-foreground">{t("requests.note")}: </span>
              {r.note}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
