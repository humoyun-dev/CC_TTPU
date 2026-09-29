import { useTranslation } from "react-i18next";
import { EMPLOYMENT_STATUSES, type CatalogOption, type OnboardingBody } from "@/lib/api";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { localIsoDate } from "@/lib/utils";

/**
 * Talaba profili maydonlari — IKKI joyda ishlatiladi.
 *
 * Ro'yxatdan o'tishda (0017 dan keyin forma AUTENTIFIKATSIYADAN OLDIN
 * to'ldiriladi) va profil to'ldirilmagan hisobda. Ilgari forma faqat
 * ikkinchi joyda bor edi; nusxa ko'chirsak, maydon qo'shilganda ulardan
 * biri jimgina orqada qolardi va ikki kanal turli ma'lumot yig'ardi.
 */
export function ProfileForm({
  value: f,
  onChange,
  programs,
  programsLoading,
}: {
  value: OnboardingBody;
  onChange: <K extends keyof OnboardingBody>(k: K, v: OnboardingBody[K]) => void;
  programs: CatalogOption[] | null;
  programsLoading: boolean;
}) {
  const { t } = useTranslation();
  return (
    <>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <Label>{t("onboarding.firstName")}</Label>
          <Input value={f.first_name} onChange={(e) => onChange("first_name", e.target.value)} />
        </div>
        <div>
          <Label>{t("onboarding.lastName")}</Label>
          <Input value={f.last_name} onChange={(e) => onChange("last_name", e.target.value)} />
        </div>
      </div>
      <div>
        <Label>{t("onboarding.birthDate")}</Label>
        {/* Reestr tasdig'i ID + ism + SANA bo'yicha (0022). Ilgari web
            formada sana yo'q edi va web'dan kelgan talaba faqat ID + ism
            bilan tasdiqlanardi — botdagidan zaifroq qoida. */}
        <Input
          type="date"
          min="1950-01-01"
          max={localIsoDate()}
          value={f.birth_date ?? ""}
          onChange={(e) => onChange("birth_date", e.target.value || null)}
        />
        <p className="mt-1 text-[11px] text-muted-foreground">{t("onboarding.birthDateHint")}</p>
      </div>
      <div>
        <Label>{t("onboarding.studentId")}</Label>
        <Input
          value={f.student_id_number}
          onChange={(e) => onChange("student_id_number", e.target.value)}
        />
        {/* Talaba ID endi WEB'GA KIRISH nomi ham (0017) — buni aytmasak,
            talaba keyin nima bilan kirishini bilmasdi. */}
        <p className="mt-1 text-[11px] text-muted-foreground">{t("onboarding.studentIdHint")}</p>
      </div>
      <div>
        <Label>{t("onboarding.program")}</Label>
        <SelectField
          value={f.program_id}
          disabled={programsLoading || !programs?.length}
          placeholder={programs?.length ? undefined : t("onboarding.programEmpty")}
          onValueChange={(v) => onChange("program_id", v)}
          options={(programs ?? []).map((pr) => ({ value: pr.id, label: pr.label }))}
        />
      </div>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <Label>{t("onboarding.gpa")}</Label>
          <Input
            type="number"
            step="0.01"
            value={f.current_gpa ?? ""}
            onChange={(e) => onChange("current_gpa", e.target.value === "" ? null : Number(e.target.value))}
          />
        </div>
        <div>
          <Label>{t("onboarding.gradYear")}</Label>
          <Input
            type="number"
            value={f.graduation_year ?? ""}
            onChange={(e) => onChange("graduation_year", e.target.value === "" ? null : Number(e.target.value))}
          />
        </div>
      </div>
      <div>
        <Label>{t("onboarding.employmentStatus")}</Label>
        <SelectField
          value={f.employment_status}
          onValueChange={(v) => onChange("employment_status", v)}
          options={EMPLOYMENT_STATUSES.map((s) => ({ value: s, label: t(`employment.${s}`) }))}
        />
      </div>
      {/* Bandlik holati SO'ROVNOMA javobi (qaror K): u muayyan sanadagi
          holatni bildiradi va hisobotlarda shu asosda sanaladi. Shuning
          uchun "ishlayapti" deganda QAYERDA ekani ham so'raladi — aks
          holda hisobotda "band" deb turadi, lekin tasdiqlanmagan. */}
      {(f.employment_status === "EMPLOYED" || f.employment_status === "SELF_EMPLOYED") && (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <Label>{t("onboarding.employmentCompany")}</Label>
            <Input
              value={f.employment_company ?? ""}
              onChange={(e) => onChange("employment_company", e.target.value)}
            />
          </div>
          <div>
            <Label>{t("onboarding.employmentPosition")}</Label>
            <Input
              value={f.employment_position ?? ""}
              onChange={(e) => onChange("employment_position", e.target.value)}
            />
          </div>
        </div>
      )}
      {f.employment_status === "SEEKING" && (
        <div>
          <Label>{t("onboarding.seekingGoal")}</Label>
          <Input
            value={f.seeking_goal ?? ""}
            onChange={(e) => onChange("seeking_goal", e.target.value)}
          />
        </div>
      )}
      <div>
        <Label>{t("onboarding.phone")}</Label>
        <Input
          value={f.phone_number ?? ""}
          onChange={(e) => onChange("phone_number", e.target.value)}
        />
      </div>
      <div>
        <Label>{t("onboarding.bio")}</Label>
        <Textarea value={f.bio ?? ""} onChange={(e) => onChange("bio", e.target.value)} />
      </div>
    </>
  );
}

/** Ro'yxatdan o'tish/profil formasining boshlang'ich qiymatlari. */
export function emptyProfile(): OnboardingBody {
  return {
    student_id_number: "",
    first_name: "",
    last_name: "",
    program_id: "",
    current_gpa: null,
    graduation_year: null,
    phone_number: "",
    birth_date: null,
    bio: "",
    // Standart "ish izlayapti": platformaning maqsadi shu va talaba
    // boshqasini tanlashi mumkin. BO'SH QOLDIRILMAYDI — backend majburiy
    // deb talab qiladi va bo'sh qiymat 422 berardi.
    employment_status: "SEEKING",
    employment_company: "",
    employment_position: "",
    seeking_goal: "",
  };
}
