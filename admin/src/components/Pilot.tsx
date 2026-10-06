import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, type PilotComparison, type ReportPayload, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { fmtDate } from "@/lib/utils";

type Metric = Record<string, unknown>;

const STATUS_VARIANT: Record<string, "success" | "destructive" | "default" | "warning"> = {
  MET: "success",
  NOT_MET: "destructive",
  UNKNOWN: "default",
  MANUAL: "warning",
  MEASURED: "default",
};

function fmt(v: unknown) {
  return v === null || v === undefined ? "—" : String(v);
}

/** Raqam ortidagi yozuvlar — PII'siz (ID, vakansiya, sana). */
function Records({ metric, params }: { metric: string; params: Record<string, string> }) {
  const { t } = useTranslation();
  const { data, loading, error } = useApi(() => api.pilotRecords(metric, params), [metric]);
  if (loading) return <p className="text-xs text-muted-foreground">{t("common.loading")}</p>;
  if (error) return <p className="text-xs text-destructive">{error}</p>;
  if (!data?.rows.length) return <p className="text-xs text-muted-foreground">{t("pilot.noRecords")}</p>;
  return (
    <ul className="mt-1 max-h-48 space-y-0.5 overflow-auto rounded-md bg-muted p-2 text-xs">
      {data.rows.map((r) => (
        <li key={r.id} className="flex gap-2">
          <code className="text-muted-foreground">{r.id.slice(0, 8)}</code>
          <span className="flex-1">{r.label}</span>
          <span className="text-muted-foreground">{r.at ? fmtDate(r.at) : "—"}</span>
        </li>
      ))}
    </ul>
  );
}

function MetricBlock({
  title,
  source,
  lines,
  drill,
  params,
}: {
  title: string;
  source?: unknown;
  lines: [string, unknown][];
  drill?: string;
  params: Record<string, string>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-md border p-3">
      <p className="text-sm font-medium">{title}</p>
      <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {lines.map(([k, v]) => (
          <span key={k}>
            <span className="text-muted-foreground">{t(`pilot.${k}`, k)}:</span>{" "}
            <b className="tabular-nums">{fmt(v)}</b>
          </span>
        ))}
      </div>
      {/* MANBA — raqam qayerdan kelgani (qabul mezoni: yozuvlarga bog'langan). */}
      {source ? <p className="mt-1 text-[11px] text-muted-foreground">{t("pilot.source")}: {String(source)}</p> : null}
      {drill && (
        <>
          <Button size="sm" variant="ghost" className="mt-1 h-7 px-2" onClick={() => setOpen((v) => !v)}>
            {open ? "▾" : "▸"} {t("pilot.records")}
          </Button>
          {open && <Records metric={drill} params={params} />}
        </>
      )}
    </div>
  );
}

/**
 * Pilot bahosi (reja 6-bosqich): joriy ko'rsatkichlar (har raqam manbasi va
 * noma'lumlari bilan), raqam ortidagi yozuvlar, suratlar va reja maqsadlari
 * bilan taqqoslash.
 */
export function PilotPanel({ data, params }: { data: ReportPayload; params: Record<string, string> }) {
  const { t } = useTranslation();
  const m = data as unknown as Record<string, Metric>;
  const s = m.saralash_vaqti ?? {};
  const f = m.korxona_fikri ?? {};
  const c = m.rozilik_yaxlitligi ?? {};
  const j = m.joylashish ?? {};
  const snaps = useApi(() => api.pilotSnapshots(), []);
  const [label, setLabel] = useState("");
  const [note, setNote] = useState("");
  const [snapId, setSnapId] = useState("");
  const [cmp, setCmp] = useState<PilotComparison | null>(null);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);

  const save = async () => {
    setErr("");
    setSaving(true);
    try {
      await api.savePilotSnapshot({
        label,
        note: note || null,
        date_from: params.date_from || null,
        date_to: params.date_to || null,
      });
      setLabel("");
      setNote("");
      snaps.reload();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setSaving(false);
    }
  };
  const compare = async (id: string) => {
    setSnapId(id);
    setErr("");
    try {
      setCmp(await api.comparePilot(id, params));
    } catch (e) {
      setErr(errorText(e));
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("pilot.current")}</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-2">
          <MetricBlock
            title={t("pilot.latency")}
            source={s.manba}
            lines={[["mediana_soat", s.mediana_soat], ["p90_soat", s.p90_soat],
                    ["o_lchangan", s.o_lchangan], ["noma_lum", s.noma_lum]]}
            drill="saralash_noma_lum"
            params={params}
          />
          <MetricBlock
            title={t("pilot.feedback")}
            source={f.manba}
            // `bekor_qilingan` — javobgacha bekor bo'lganlar: "fikr yo'q" ga ham,
            // foiz maxrajiga ham kirmaydi (fikr_bor + fikr_yo_q + bekor = taqdim etilgan).
            lines={[["foiz", f.foiz], ["fikr_bor", f.fikr_bor], ["fikr_yo_q", f.fikr_yo_q],
                    ["bekor_qilingan", f.bekor_qilingan],
                    ["havola_fikri", f.havola_fikri], ["taqdim_etilgan", f.taqdim_etilgan]]}
            drill="fikr_yo_q"
            params={params}
          />
          <MetricBlock
            title={t("pilot.consent")}
            source={c.manba}
            lines={[["roziliksiz_ochilish", c.roziliksiz_ochilish],
                    ["muvaffaqiyatli_ochilish", c.muvaffaqiyatli_ochilish]]}
            drill="roziliksiz_ochilish"
            params={params}
          />
          <MetricBlock
            title={t("pilot.placements")}
            source={j.manba}
            lines={[["tasdiqlangan", j.tasdiqlangan], ["korxona_aytgan", j.korxona_aytgan],
                    ["talaba_aytgan", j.talaba_aytgan], ["manbasi_noma_lum", j.manbasi_noma_lum]]}
            drill="joylashish"
            params={params}
          />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("pilot.snapshots")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <p className="text-xs text-muted-foreground">{t("pilot.snapshotHint")}</p>
          <div className="grid gap-2 md:grid-cols-[1fr_2fr_auto]">
            <div>
              <Label>{t("pilot.label")}</Label>
              <Input value={label} onChange={(e) => setLabel(e.target.value)} />
            </div>
            <div>
              <Label>{t("pilot.note")}</Label>
              <Input value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            <Button className="self-end" disabled={saving || !label.trim()} onClick={save}>
              {t("pilot.save")}
            </Button>
          </div>
          {!!snaps.data?.length && (
            <div className="flex flex-wrap items-end gap-2">
              <div className="min-w-64">
                <Label>{t("pilot.compareWith")}</Label>
                <SelectField
                  value={snapId || "__none__"}
                  onValueChange={(v) => v !== "__none__" && compare(v)}
                  options={[
                    { value: "__none__", label: "—" },
                    ...snaps.data.map((sn) => ({
                      value: sn.id,
                      label: `${sn.label} · ${fmtDate(sn.created_at)}`,
                    })),
                  ]}
                />
              </div>
            </div>
          )}
          {err && <p className="text-xs text-destructive">{err}</p>}

          {cmp && (
            <div className="space-y-2">
              <p className="text-xs text-muted-foreground">
                {t("pilot.baseline")}: <b>{cmp.boshlangich.label}</b> ({fmtDate(cmp.boshlangich.taken_at)})
              </p>
              <div className="divide-y rounded-md border">
                {cmp.maqsadlar.map((g) => (
                  <div key={g.key} className="flex flex-wrap items-center gap-3 px-3 py-2">
                    <span className="flex-1 font-medium">{t(`pilot.target_${g.key}`)}</span>
                    <span className="text-xs text-muted-foreground">
                      {t("pilot.goal")}: {g.target ?? t("pilot.noGoal")}
                    </span>
                    <span className="tabular-nums text-xs">
                      {fmt(g.baseline)} → <b>{fmt(g.current)}</b>
                      {g.delta_pct !== null ? ` (${g.delta_pct > 0 ? "+" : ""}${g.delta_pct}%)` : ""}
                    </span>
                    <Badge variant={STATUS_VARIANT[g.status]}>{t(`pilot.status_${g.status}`)}</Badge>
                  </div>
                ))}
              </div>
              {snaps.data?.find((sn) => sn.id === snapId)?.note && (
                <p className="rounded-md bg-muted p-2 text-xs">
                  {snaps.data.find((sn) => sn.id === snapId)?.note}
                </p>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

/** Saralash bosqichlari (6-bosqich): voronka + xodim xulosasi + sabablar + suhbatlar. */
export function ShortlistingBody({ data }: { data: ReportPayload }) {
  const { t } = useTranslation();
  const d = data as unknown as {
    ai_baholangan: number;
    saralangan: number;
    stages: { stage: string; count: number; pct_of_shortlisted: number | null }[];
    xodim_xulosasi: Record<string, number>;
    rad_sabablari: { reason: string; count: number }[];
    korxona_rad_sabablari: { reason: string; count: number }[];
    suhbatlar: Record<string, number>;
  };
  const top = d.saralangan || 0;
  const reasons = (list: { reason: string; count: number }[]) =>
    list.length ? (
      <div className="flex flex-wrap gap-1.5">
        {list.map((r) => (
          <Badge key={r.reason}>
            {t(`reason.${r.reason}`, r.reason)}: {r.count}
          </Badge>
        ))}
      </div>
    ) : (
      <p className="text-xs text-muted-foreground">—</p>
    );
  return (
    <Card>
      <CardContent className="space-y-3 py-3 text-sm">
        <div className="flex flex-wrap gap-2">
          <Badge>{t("pilot.aiScored")}: {d.ai_baholangan}</Badge>
          <Badge>{t("pilot.shortlisted")}: {d.saralangan}</Badge>
        </div>
        {d.stages.map((s) => (
          <div key={s.stage} className="flex items-center gap-3">
            <span className="w-32 shrink-0 text-xs text-muted-foreground">{t(`candidacy.${s.stage}`)}</span>
            <div className="h-4 flex-1 overflow-hidden rounded-sm bg-muted">
              <div className="h-full bg-primary" style={{ width: top ? `${(s.count / top) * 100}%` : "0%" }} />
            </div>
            <span className="w-24 text-right tabular-nums">
              <b>{s.count}</b>{" "}
              <span className="text-muted-foreground">
                {s.pct_of_shortlisted === null ? "—" : `${s.pct_of_shortlisted}%`}
              </span>
            </span>
          </div>
        ))}
        <div>
          <p className="text-xs font-medium text-muted-foreground">{t("pilot.verdicts")}</p>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(d.xodim_xulosasi).map(([k, v]) => (
              <Badge key={k}>
                {t(`pilot.verdict_${k}`)}: {v}
              </Badge>
            ))}
          </div>
        </div>
        <div>
          <p className="text-xs font-medium text-muted-foreground">{t("pilot.reasons")}</p>
          {reasons(d.rad_sabablari)}
        </div>
        <div>
          <p className="text-xs font-medium text-muted-foreground">{t("pilot.employerReasons")}</p>
          {reasons(d.korxona_rad_sabablari)}
        </div>
        <div>
          <p className="text-xs font-medium text-muted-foreground">{t("hiring.interviews")}</p>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(d.suhbatlar).map(([k, v]) => (
              <Badge key={k}>
                {t(`hiring.status_${k}`)}: {v}
              </Badge>
            ))}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
