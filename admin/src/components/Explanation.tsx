import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  MATCH_STATUSES,
  VERDICTS,
  type DecisionEvent,
  type Evidence,
  type Explanation as ExplanationData,
  type MatchItem,
  errorText,
} from "@/lib/api";
import { Badge } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { DocChecks } from "@/components/DocChecks";
import { fmtDateTime } from "@/lib/utils";

/* UNKNOWN — neytral rang, QIZIL EMAS: ma'lumot yo'qligi "mos emas" degani
   emas (reja 3-bosqich). Qizil faqat ma'lum qiymat past bo'lsa. */
const STATUS_VARIANT: Record<string, "success" | "warning" | "default" | "destructive"> = {
  MET: "success",
  CLAIMED: "warning",
  UNKNOWN: "default",
  NOT_MET: "destructive",
  SUITABLE: "success",
  NEEDS_INFO: "warning",
  NOT_SUITABLE: "destructive",
};

export function StatusBadge({ status }: { status: string }) {
  const { t } = useTranslation();
  return <Badge variant={STATUS_VARIANT[status] ?? "default"}>{t(`match.status_${status}`)}</Badge>;
}

function itemLabel(it: MatchItem, t: (k: string) => string) {
  return it.kind === "RULE" ? t(`match.rule_${it.label}`) : it.label;
}

/** Qisqa xulosa — nomzod qatorida DOIM ko'rinadi. */
export function ExplanationSummary({ data }: { data: ExplanationData }) {
  const { t } = useTranslation();
  const items = [...data.rules, ...data.skills];
  const count = (s: string) => items.filter((it) => it.status === s).length;
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-xs">
      {data.verdict && <StatusBadge status={data.verdict.status} />}
      {MATCH_STATUSES.map((s) =>
        count(s) ? (
          <span key={s} className="inline-flex items-center gap-1">
            <StatusBadge status={s} /> {count(s)}
          </span>
        ) : null,
      )}
      {data.missing.length > 0 && (
        <span className="text-muted-foreground">
          · {t("match.missing")}:{" "}
          {data.missing
            .map((k) => items.find((it) => it.key === k))
            .filter(Boolean)
            .map((it) => itemLabel(it as MatchItem, (x) => t(x)))
            .join(", ")}
        </span>
      )}
    </div>
  );
}

function EvidenceChip({ ev, onChanged }: { ev: Evidence; onChanged: () => void }) {
  const { t } = useTranslation();
  const [ref, setRef] = useState("");
  const [open, setOpen] = useState(false);
  const [err, setErr] = useState("");

  if (ev.type === "certificate") {
    return (
      <span className="inline-flex flex-wrap items-center gap-1">
        <span className="font-medium">📄 {ev.label}</span>
        <DocChecks checks={ev.checks} />
        {ev.id && !ev.checks?.source_verified && (
          open ? (
            <span className="inline-flex items-center gap-1">
              <Input
                className="h-6 w-56 text-xs"
                placeholder={t("match.sourceRef")}
                value={ref}
                onChange={(e) => setRef(e.target.value)}
              />
              <Button
                size="sm"
                className="h-6 px-2 text-xs"
                disabled={ref.trim().length < 3}
                onClick={async () => {
                  setErr("");
                  try {
                    await api.sourceVerifyDocument(ev.id as string, ref);
                    setOpen(false);
                    onChanged();
                  } catch (e) {
                    setErr(errorText(e));
                  }
                }}
              >
                {t("common.save")}
              </Button>
            </span>
          ) : (
            <Button size="sm" variant="ghost" className="h-6 px-2 text-xs" onClick={() => setOpen(true)}>
              {t("match.sourceVerify")}
            </Button>
          )
        )}
        {err && <span className="text-destructive">{err}</span>}
      </span>
    );
  }
  if (ev.type === "project") {
    return (
      <span>
        🛠{" "}
        {ev.url ? (
          <a className="underline" href={ev.url} target="_blank" rel="noreferrer">
            {ev.label}
          </a>
        ) : (
          ev.label
        )}
      </span>
    );
  }
  // self | cv | staff | record
  return <span className="text-muted-foreground">{t(`match.evidence_${ev.type}`, { v: ev.label })}</span>;
}

function ItemRow({ it, onChanged }: { it: MatchItem; onChanged: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-0.5 py-1.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium text-foreground">{itemLabel(it, (x) => t(x))}</span>
        {(it.required != null || it.actual != null) && (
          <span className="text-muted-foreground">
            {t("match.required")}: {it.required ?? "—"} · {t("match.actual")}: {it.actual ?? "—"}
          </span>
        )}
        <span className="ml-auto inline-flex items-center gap-1">
          {/* Xodim tuzatgan bo'lsa — tizim bahosi ham ko'rinadi. */}
          {it.override && it.system_status !== it.status && (
            <span className="text-muted-foreground line-through">
              {t(`match.status_${it.system_status}`)}
            </span>
          )}
          <StatusBadge status={it.status} />
        </span>
      </div>
      {it.evidence.length > 0 && (
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
          {it.evidence.map((ev, i) => (
            <EvidenceChip key={`${ev.type}-${ev.id ?? i}`} ev={ev} onChanged={onChanged} />
          ))}
        </div>
      )}
      {it.override && (
        <p className="text-xs text-primary">
          ✎ {it.override.note} — {it.override.author ?? "—"}
        </p>
      )}
    </div>
  );
}

/**
 * Izohli saralash paneli (reja 3-bosqich): har talab, uning dalili va
 * yetishmayotgan ma'lumot. Xodim talab holatini yoki umumiy xulosani
 * sabab bilan tuzatadi; AI yakuniy "mos emas" xulosasini QO'YMAYDI.
 */
export function ExplanationPanel({
  candidacyId,
  data,
  onChanged,
}: {
  candidacyId: string;
  data: ExplanationData;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const items = [...data.rules, ...data.skills];
  const [key, setKey] = useState("verdict");
  const [status, setStatus] = useState<string>("NEEDS_INFO");
  const [note, setNote] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<DecisionEvent[] | null>(null);
  const statuses = key === "verdict" ? VERDICTS : MATCH_STATUSES;
  const keyLabel = (k: string | null) => {
    if (k === "verdict") return t("match.verdict");
    const found = items.find((it) => it.key === k);
    return found ? itemLabel(found, (x) => t(x)) : (k ?? "—");
  };

  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.assessCandidacy(candidacyId, { key, status, note });
      setNote("");
      setHistory(null);
      onChanged();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const group = (title: string, list: MatchItem[]) =>
    list.length > 0 && (
      <div>
        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{title}</div>
        <div className="divide-y">
          {list.map((it) => (
            <ItemRow key={it.key} it={it} onChanged={onChanged} />
          ))}
        </div>
      </div>
    );

  return (
    <div className="space-y-3 rounded-md border bg-card p-3 text-sm">
      {data.verdict && (
        <p className="text-xs">
          <StatusBadge status={data.verdict.status} /> {data.verdict.note} —{" "}
          {data.verdict.author ?? "—"}
        </p>
      )}
      {group(t("match.rules"), data.rules)}
      {group(t("match.required_skills"), data.skills.filter((s) => s.kind === "REQUIRED"))}
      {group(t("match.preferred_skills"), data.skills.filter((s) => s.kind === "PREFERRED"))}
      {data.missing.length > 0 && (
        <p className="rounded bg-muted px-2 py-1 text-xs text-muted-foreground">
          {t("match.missingHint")}
        </p>
      )}

      <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
        <SelectField
          value={key}
          onValueChange={(v) => {
            setKey(v);
            setStatus(v === "verdict" ? "NEEDS_INFO" : "MET");
          }}
          options={[
            { value: "verdict", label: t("match.verdict") },
            ...items.map((it) => ({ value: it.key, label: keyLabel(it.key) })),
          ]}
        />
        <SelectField
          value={status}
          onValueChange={setStatus}
          options={statuses.map((s) => ({ value: s, label: t(`match.status_${s}`) }))}
        />
        <Input placeholder={t("match.note")} value={note} onChange={(e) => setNote(e.target.value)} />
        <Button size="sm" disabled={busy || note.trim().length < 3} onClick={save}>
          {t("match.saveOverride")}
        </Button>
      </div>
      {err && <p className="text-xs text-destructive">{err}</p>}

      <Button
        size="sm"
        variant="ghost"
        onClick={async () => {
          setErr("");
          try {
            setHistory(history ? null : await api.candidacyHistory(candidacyId));
          } catch (e) {
            setErr(errorText(e));
          }
        }}
      >
        {history ? "▾" : "▸"} {t("match.history")}
      </Button>
      {history && (
        <div className="divide-y text-xs">
          {history.length === 0 && <p className="text-muted-foreground">{t("match.historyEmpty")}</p>}
          {history.map((h, i) => (
            <div key={i} className="flex flex-wrap gap-2 py-1">
              <span className="text-muted-foreground">{fmtDateTime(h.at)}</span>
              <span className="font-medium">
                {h.kind === "status"
                  ? `${h.old_status ? t(`candidacy.${h.old_status}`) : "—"} → ${t(`candidacy.${h.status}`)}`
                  : `${keyLabel(h.key)}: ${t(`match.status_${h.status}`)}`}
              </span>
              {h.note && <span>{h.note}</span>}
              <span className="ml-auto text-muted-foreground">{h.author ?? h.source}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
