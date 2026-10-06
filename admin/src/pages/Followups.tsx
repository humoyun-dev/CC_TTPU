import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type StaffFollowUp, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { fmtDate } from "@/lib/utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ListCapNote } from "@/components/ui/empty";

/**
 * Kuzatuv navbati (reja §11) — limitdan keyin xodimga o'tgan vazifalar.
 *
 * Bu yerga IKKI sababdan tushiladi va ular ARALASHMASLIGI kerak:
 *   - talaba javob bermadi (`last_answer === null`);
 *   - talaba «ishni boshladim» dedi (`last_answer === true`) — holatni
 *     faqat xodim qayd etadi, chunki `STARTED` uchun korxona, lavozim va
 *     sana shart.
 *
 * Shuning uchun `flag_reason` har qatorda KO'RSATILADI: sabab bo'lmasa
 * xodim nima qilishini bilmaydi.
 */
export function Followups() {
  const { t } = useTranslation();
  const [mine, setMine] = useState(false);
  const [overdue, setOverdue] = useState(false);
  const { data, loading, error, reload } = useApi(
    () => api.followups({ mine, overdue_only: overdue }),
    [mine, overdue],
  );

  return (
    <div className="space-y-4">
      <PageHeader title={t("followup.title")} />

      <div className="flex flex-wrap items-center gap-3 text-xs">
        <label className="flex items-center gap-2 text-muted-foreground">
          <Checkbox checked={mine} onCheckedChange={(v) => setMine(v === true)} />
          {t("followup.mine")}
        </label>
        <label className="flex items-center gap-2 text-muted-foreground">
<Checkbox checked={overdue} onCheckedChange={(v) => setOverdue(v === true)} />
          {t("followup.overdueOnly")}
        </label>
      </div>

      {loading && <SkeletonRows rows={3} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {data && !data.length && <p className="text-sm text-muted-foreground">{t("followup.empty")}</p>}

      {data?.map((row) => (
        <Row key={row.id} row={row} onChanged={reload} />
      ))}
    </div>
  );
}

function Row({ row, onChanged }: { row: StaffFollowUp; onChanged: () => void }) {
  const { t } = useTranslation();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  const resolve = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.resolveFollowup(row.id, note);
      onChanged();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  // `null` va `false` FARQ QILADI: "javob yo'q" va "yo'q" javobi boshqa
  // holatlar (reja §11). Ikkisini bir xil ko'rsatish xodimni chalg'itardi.
  const answer =
    row.last_answer === null
      ? t("followup.noReply")
      : row.last_answer
        ? t("followup.answeredYes")
        : t("followup.answeredNo");

  return (
    <Card className={row.overdue ? "border-destructive/40" : undefined}>
      <CardContent className="space-y-2 py-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium text-foreground">{row.student_name}</span>
          <span className="text-xs text-muted-foreground">{row.student_id_number}</span>
          <span className="text-xs text-muted-foreground">
            {row.company} · {row.position}
          </span>
          <Badge>{t(`followup.stage_${row.stage}`)}</Badge>
          <Badge>{answer}</Badge>
          <Badge>{t(`candidacy.${row.candidacy_status}`)}</Badge>
          {row.overdue && <Badge>⏰ {t("followup.overdue")}</Badge>}
        </div>

        {row.flag_reason && (
          <p className="rounded bg-muted p-2 text-xs text-foreground/80">{row.flag_reason}</p>
        )}
        <p className="text-xs text-muted-foreground">
          {t("followup.attempts")}: {row.attempt}
          {row.due_at ? ` · ${t("followup.due")}: ${fmtDate(row.due_at)}` : ""}
        </p>

        {err && <p className="text-xs text-destructive">{err}</p>}
        <div className="flex flex-wrap gap-2">
          <Input
            className="max-w-md"
            placeholder={t("followup.notePlaceholder") ?? ""}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <Button size="sm" disabled={busy || !note.trim()} onClick={resolve}>
            {t("followup.resolve")}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
