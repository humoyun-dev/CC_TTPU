import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  catalogLabel,
  REQUEST_STATUSES,
  type StaffRequest,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * Bandlik arizalari navbati — xodim ekrani.
 *
 * `internal_notes` FAQAT shu yerda ko'rinadi: talaba javobida u umuman yo'q
 * (backend alohida sxema ishlatadi), shuning uchun uni xodim ekranida
 * ko'rsatish xavfsiz.
 */
export function Requests() {
  const { t, i18n } = useTranslation();
  const [status, setStatus] = useState("");
  const [mine, setMine] = useState(false);
  const { data, loading, reload } = useApi(
    () => api.requests({ status: status || undefined, mine }),
    [status, mine],
  );
  const [open, setOpen] = useState<StaffRequest | null>(null);
  const [err, setErr] = useState("");

  return (
    <div className="space-y-4">
      <PageHeader title={t("requests.title")} />

      <Card>
        <CardContent className="grid grid-cols-3 items-end gap-3 pt-6">
          <div>
            <Label>{t("requests.status")}</Label>
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">{t("requests.allStatuses")}</option>
              {REQUEST_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </Select>
          </div>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
            {t("requests.onlyMine")}
          </label>
          <Button variant="outline" onClick={reload}>
            {t("common.refresh")}
          </Button>
        </CardContent>
      </Card>

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {!loading && !data?.length && <p className="text-sm text-muted">{t("requests.empty")}</p>}

      {data?.map((r) => (
        <Card key={r.id}>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              {r.student_name ?? "—"}
              <span className="font-normal text-muted">
                {r.student_id_number} · {catalogLabel(r.program, i18n.language)}
              </span>
              <Badge className="ml-auto">{r.status}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            <p>
              <span className="text-muted">{t("requests.type")}:</span> {r.type}
              {r.work_mode ? ` · ${r.work_mode}` : ""}
              {r.available_from ? ` · ${r.available_from}` : ""}
            </p>
            {r.interests && <p>{r.interests}</p>}
            {r.note && <p className="text-muted">{r.note}</p>}
            {r.internal_notes && (
              <p className="rounded bg-canvas p-2 text-xs text-muted">
                🔒 {t("requests.internal")}: {r.internal_notes}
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
                      setErr(e instanceof ApiError ? e.message : "error");
                    }
                  }}
                >
                  {t("requests.claim")}
                </Button>
              )}
              <Button size="sm" onClick={() => setOpen(r)}>
                {t("requests.review")}
              </Button>
            </div>
          </CardContent>
        </Card>
      ))}

      {err && <p className="text-xs text-danger">{err}</p>}
      {open && <ReviewForm request={open} onDone={() => { setOpen(null); reload(); }} />}
    </div>
  );
}

function ReviewForm({ request, onDone }: { request: StaffRequest; onDone: () => void }) {
  const { t } = useTranslation();
  // TAFSILOT alohida yuklanadi — talabaning hujjatlari FAQAT shu yerda
  // keladi (navbat javobida ular bo'sh). Xodim CV'ni ko'rmasdan qaror
  // qabul qilishga majbur edi: hujjat alohida navbatda yotardi.
  const { data: detail } = useApi(() => api.requestDetail(request.id), [request.id]);
  const docs = detail?.documents ?? [];
  const [status, setStatus] = useState(request.status);
  const [reply, setReply] = useState(request.staff_reply ?? "");
  const [notes, setNotes] = useState(request.internal_notes ?? "");
  const [closure, setClosure] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  // CLOSED uchun sabab MAJBURIY — server ham rad etadi, lekin tugmani oldindan
  // o'chirib qo'yish xatoni kutmasdan ko'rsatadi.
  const needsReason = status === "CLOSED";

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("requests.review")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div>
          <Label>{t("requests.status")}</Label>
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            {REQUEST_STATUSES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </Select>
        </div>
        {docs.length > 0 && (
          <div className="rounded-lg border border-line p-3">
            <Label>{t("requests.documents")}</Label>
            <ul className="mt-1 space-y-1 text-sm">
              {docs.map((d) => (
                <li key={d.id} className="flex items-center gap-2">
                  <span>{t(`doctype.${d.doc_type}`, { defaultValue: d.doc_type })}</span>
                  <Badge>{d.status}</Badge>
                  {d.is_shareable && (
                    <span className="text-xs text-muted">{t("requests.docShareable")}</span>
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
                    <span className="ml-auto text-xs text-muted">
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
          <p className="mt-1 text-xs text-muted">{t("requests.replyHint")}</p>
        </div>
        <div>
          <Label>{t("requests.internal")}</Label>
          <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
          <p className="mt-1 text-xs text-muted">{t("requests.internalHint")}</p>
        </div>
        {needsReason && (
          <div>
            <Label>{t("requests.closureReason")}</Label>
            <Input value={closure} onChange={(e) => setClosure(e.target.value)} />
          </div>
        )}
        {err && <p className="text-xs text-danger">{err}</p>}
        <Button
          className="w-full"
          disabled={busy || (needsReason && !closure.trim())}
          onClick={async () => {
            setBusy(true);
            setErr("");
            try {
              await api.reviewRequest(request.id, {
                status,
                staff_reply: reply || null,
                internal_notes: notes || null,
                closure_reason: closure || null,
              });
              onDone();
            } catch (e) {
              setErr(e instanceof ApiError ? e.message : "error");
            } finally {
              setBusy(false);
            }
          }}
        >
          {t("requests.save")}
        </Button>
      </CardContent>
    </Card>
  );
}
