import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, catalogLabel, LIST_LIMIT, type OpenRegistration, type StudentRow, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { toast } from "@/components/ui/sonner";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { fmtDateTime } from "@/lib/utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ListCapNote } from "@/components/ui/empty";

/**
 * Ro'yxatdan o'tish (0022).
 *
 * «Chala qolganlar» — botda anketani yarim yo'lda tashlagan talabalar. Har
 * javob bazada, shuning uchun xodim qayerda to'xtaganini va telefonini ko'radi,
 * qo'ng'iroq qilib qolgan qadamni UNING NOMIDAN to'ldiradi (bot bilan bir xil
 * server tekshiruvi — `PATCH /admin/registrations/{id}`).
 *
 * «Tasdiqlanmaganlar» — reestrda topilmagan talaba markazga keladi, xodim
 * hujjatini ko'rib «Tasdiqlash» ni bosadi: botda menyu ochiladi.
 */
export function Registrations() {
  const { t } = useTranslation();
  const [tab, setTab] = useState("open");
  return (
    <div className="space-y-4">
      <PageHeader title={t("regs.title")} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="open">{t("regs.open")}</TabsTrigger>
          <TabsTrigger value="unverified">{t("regs.unverified")}</TabsTrigger>
        </TabsList>
      </Tabs>
      {tab === "open" ? <OpenList /> : <UnverifiedList />}
    </div>
  );
}

function LoadError({ error }: { error: string }) {
  return (
    <Alert variant="destructive">
      <AlertDescription>{error}</AlertDescription>
    </Alert>
  );
}

function OpenList() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => api.openRegistrations(), []);
  if (loading) return <SkeletonRows rows={3} />;
  if (error) return <LoadError error={error} />;
  if (data && !data.length) return <p className="text-sm text-muted-foreground">{t("regs.noOpen")}</p>;
  return (
    <div className="space-y-2">
      <ListCapNote count={data?.length} />
      {data?.map((r) => (
        <OpenRow key={r.user_id} row={r} onChanged={reload} />
      ))}
    </div>
  );
}

const TEXT_STEPS = ["first_name", "last_name", "student_id_number", "phone", "company", "position", "other_note", "suggestion"];
const CHOICES: Record<string, string[]> = {
  gender: ["MALE", "FEMALE"],
  course: ["1", "2", "3", "4", "GRADUATED"],
  employment: ["EMPLOYED", "SELF_EMPLOYED", "STUDYING", "UNEMPLOYED", "OTHER"],
};
const YES_NO = ["wants_help", "share_with_employers", "confirm", "identity_confirm"];
const FILES = ["employment_proof", "cv", "certificates"];
const SKIPPABLE = ["suggestion", "region_id", ...FILES];

function OpenRow({ row, onChanged }: { row: OpenRegistration; onChanged: () => void }) {
  const { t } = useTranslation();
  const a = row.answers as Record<string, string | undefined>;
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const step = row.step ?? "";
  const catalog = useApi(
    () => (step === "region_id" ? api.regions() : step === "program_id" ? api.programs() : Promise.resolve([])),
    [step],
  );

  const send = async (v: unknown) => {
    setBusy(true);
    try {
      await api.fillRegistration(row.user_id, step, v);
      setValue("");
      toast.success(t("regs.saved"));
      onChanged();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const name = [a.first_name, a.last_name].filter(Boolean).join(" ") || "—";
  return (
    <Card>
      <CardContent className="space-y-2 p-4 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{name}</span>
          {a.student_id_number && <span className="text-muted-foreground">{a.student_id_number}</span>}
          {a.phone && <a className="underline" href={`tel:${a.phone}`}>{a.phone}</a>}
          <Badge variant="warning">
            {t("regs.stoppedAt")}: {t(`regs.step.${step}`)}
          </Badge>
          {a.registry_check && a.registry_check !== "ok" && (
            <Badge>{t(`regs.registry.${a.registry_check}`)}</Badge>
          )}
          <span className="text-xs text-muted-foreground">
            {fmtDateTime(row.updated_at)}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {TEXT_STEPS.includes(step) && (
            <Input className="max-w-xs" value={value} onChange={(e) => setValue(e.target.value)} />
          )}
          {step === "birth_date" && (
            <Input type="date" className="max-w-xs" value={value} onChange={(e) => setValue(e.target.value)} />
          )}
          {(TEXT_STEPS.includes(step) || step === "birth_date") && (
            <Button size="sm" disabled={busy || !value.trim()} onClick={() => send(value.trim())}>
              {t("regs.save")}
            </Button>
          )}
          {step in CHOICES &&
            CHOICES[step].map((v) => (
              <Button key={v} size="sm" variant="outline" disabled={busy} onClick={() => send(v)}>
                {t(`regs.value.${v}`)}
              </Button>
            ))}
          {YES_NO.includes(step) && (
            <>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => send(true)}>
                {t("regs.yes")}
              </Button>
              <Button size="sm" variant="outline" disabled={busy} onClick={() => send(false)}>
                {t("regs.no")}
              </Button>
            </>
          )}
          {(step === "region_id" || step === "program_id") && (
            <>
              <SelectField
                className="max-w-xs"
                value={value}
                onValueChange={setValue}
                options={(catalog.data ?? []).map((o) => ({ value: o.id, label: o.label }))}
              />
              <Button size="sm" disabled={busy || !value} onClick={() => send(value)}>
                {t("regs.save")}
              </Button>
            </>
          )}
          {FILES.includes(step) && <span className="text-xs text-muted-foreground">{t("regs.fileInBot")}</span>}
          {SKIPPABLE.includes(step) && (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => send(FILES.includes(step) ? "done" : null)}>
              {t("regs.skip")}
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

function UnverifiedList() {
  const { t, i18n } = useTranslation();
  const { data, loading, error, reload } = useApi(
    () => api.searchStudents({ registry_verified: "false", limit: String(LIST_LIMIT) }),
    [],
  );
  const [busy, setBusy] = useState("");

  const verify = async (s: StudentRow) => {
    setBusy(s.student_id);
    try {
      await api.registryVerify(s.student_id);
      toast.success(t("regs.verified", { name: s.student_name }));
      reload();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  };

  if (loading) return <SkeletonRows rows={3} />;
  if (error) return <LoadError error={error} />;
  if (data && !data.length) return <p className="text-sm text-muted-foreground">{t("regs.noUnverified")}</p>;
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">{t("regs.verifyHint")}</p>
      <ListCapNote count={data?.length} />
      {data?.map((s) => (
        <Card key={s.student_id}>
          <CardContent className="flex flex-wrap items-center gap-2 p-4 text-sm">
            <span className="font-medium">{s.student_name}</span>
            <span className="text-muted-foreground">
              {s.student_id_number} · {catalogLabel(s.program, i18n.language)}
            </span>
            <Button size="sm" className="ml-auto" disabled={busy === s.student_id} onClick={() => verify(s)}>
              {t("regs.verify")}
            </Button>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
