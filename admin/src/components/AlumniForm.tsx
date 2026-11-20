import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, DEGREE_LEVELS, errorText, type AlumniProfile, type DegreeLevel } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { toast } from "@/components/ui/sonner";
import { DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";

export const EMPTY_ALUMNI: AlumniProfile = {
  workplace: "",
  position: "",
  contact: "",
  study_place: "",
  access_granted: false,
  comment: "",
  degree_level: null,
};

/**
 * Bitiruvchi (alumni) ma'lumoti: ish joyi, kontakt, magistr/PhD, dostup va izoh.
 * Ma'lumotni xodim kiritadi (bitiruvchi bilan bog'lanib) — talaba profiliga aralashmaydi.
 */
export function AlumniForm({
  studentId,
  name,
  init,
  degree,
  onDone,
}: {
  studentId: string;
  name: string;
  init: AlumniProfile | null | undefined;
  /** Oxirgi daraja `students.degree_level` dan: profil qatori bo'lmasa ham bor. */
  degree?: DegreeLevel | null;
  onDone: (saved?: AlumniProfile) => void;
}) {
  const { t } = useTranslation();
  const [f, setF] = useState<AlumniProfile>(() => ({ ...EMPTY_ALUMNI, ...(init ?? {}), degree_level: init?.degree_level ?? degree ?? null }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (patch: Partial<AlumniProfile>) => setF((cur) => ({ ...cur, ...patch }));

  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      const { updated_at: _u, ...body } = f;
      const saved = await api.saveAlumniProfile(studentId, body);
      toast.success(t("alumni.saved"));
      onDone(saved);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <DialogHeader>
        <DialogTitle>{t("alumni.formTitle", { name })}</DialogTitle>
        <DialogDescription>{t("alumni.formHint")}</DialogDescription>
      </DialogHeader>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <Label>{t("alumni.f.workplace")}</Label>
          <Input value={f.workplace} maxLength={255} onChange={(e) => set({ workplace: e.target.value })} />
        </div>
        <div>
          <Label>{t("alumni.f.position")}</Label>
          <Input value={f.position} maxLength={255} onChange={(e) => set({ position: e.target.value })} />
        </div>
        <div className="col-span-2">
          <Label>{t("alumni.f.contact")}</Label>
          <Input
            value={f.contact}
            maxLength={255}
            placeholder={t("alumni.f.contactPh")}
            onChange={(e) => set({ contact: e.target.value })}
          />
        </div>
        <div>
          <Label>{t("alumni.f.degree")}</Label>
          <SelectField
            value={f.degree_level ?? "NONE"}
            onValueChange={(v) => set({ degree_level: v === "NONE" ? null : (v as DegreeLevel) })}
            options={[
              { value: "NONE", label: "—" },
              ...DEGREE_LEVELS.map((d) => ({ value: d, label: t(`alumni.degree.${d}`) })),
            ]}
          />
          <p className="mt-1 text-xs text-muted-foreground">{t("alumni.f.degreeHint")}</p>
        </div>
        <div>
          <Label>{t("alumni.f.studyPlace")}</Label>
          <Input value={f.study_place} maxLength={255} onChange={(e) => set({ study_place: e.target.value })} />
        </div>
        <div className="col-span-2">
          <Label>{t("alumni.f.comment")}</Label>
          <Textarea rows={3} maxLength={4000} value={f.comment} onChange={(e) => set({ comment: e.target.value })} />
        </div>
        <label className="col-span-2 flex items-start gap-2 text-sm">
          <Checkbox
            className="mt-0.5"
            checked={f.access_granted}
            onCheckedChange={(v) => set({ access_granted: v === true })}
          />
          <span>
            {t("alumni.f.access")}
            <span className="block text-xs text-muted-foreground">{t("alumni.f.accessHint")}</span>
          </span>
        </label>
      </div>
      {err && <p className="text-xs text-destructive">{err}</p>}
      <DialogFooter>
        <Button variant="outline" onClick={() => onDone()}>
          {t("common.cancel")}
        </Button>
        <Button disabled={busy} onClick={save}>
          {t("common.save")}
        </Button>
      </DialogFooter>
    </>
  );
}
