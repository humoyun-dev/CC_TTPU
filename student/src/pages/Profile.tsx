import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, catalogLabel, errorText, type Project } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/sonner";
import { Input, Label } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { NextSteps } from "@/components/Career";
import { webApp } from "@/lib/telegram";

export function Profile() {
  const { t, i18n } = useTranslation();
  const { me, refresh } = useAuth();
  const { data: p, loading, reload } = useApi(() => api.profile(), []);
  const [name, setName] = useState("");
  const [level, setLevel] = useState("");
  const [tgLink, setTgLink] = useState("");
  const [tgErr, setTgErr] = useState("");
  // Pochta — IXTIYORIY (0017). Ikki qadam: manzil -> pochtadagi kod.
  const [email, setEmail] = useState("");
  const [emailCode, setEmailCode] = useState("");
  const [emailStep, setEmailStep] = useState<"idle" | "code">("idle");
  const [emailErr, setEmailErr] = useState("");
  // Qo'shish kutilayotganda tugma o'chadi — ikki bosish bitta ko'nikmani
  // ikki marta qo'shardi (St1).
  const [skillBusy, setSkillBusy] = useState(false);

  if (loading) return <p className="p-6 text-sm text-muted-foreground">{t("common.loading")}</p>;
  if (!p) return <p className="p-6 text-sm text-destructive">{t("common.error")}</p>;

  const addSkill = async () => {
    if (!name.trim()) return;
    setSkillBusy(true);
    try {
      await api.addSkill(name.trim(), level.trim() || "—");
      setName("");
      setLevel("");
      await reload();
      // Ko'nikma ro'yxat OXIRIGA qo'shiladi — ekranda ko'rinmay qolishi
      // mumkin, shuning uchun tasdiq alohida aytiladi.
      toast.success(t("profile.skillAdded"));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSkillBusy(false);
    }
  };

  // Bir martalik deep-link. Parol Telegramga HECH QACHON yuborilmaydi —
  // foydalanuvchi shu havolani ochadi, bot tokenni ishlatadi.
  const linkTelegram = async () => {
    setTgErr("");
    try {
      const r = await api.telegramLink();
      // deep_link bo'sh = serverda TELEGRAM_BOT_USERNAME sozlanmagan. Jim
      // qolsak tugma hech narsa qilmaydigandek ko'rinardi.
      if (!r.deep_link) {
        setTgErr(t("profile.telegramNotConfigured"));
        return;
      }
      setTgLink(r.deep_link);
      const tg = webApp();
      if (r.deep_link && tg?.openTelegramLink) tg.openTelegramLink(r.deep_link);
      await refresh();
    } catch (e) {
      setTgErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  const sendEmailCode = async () => {
    setEmailErr("");
    try {
      await api.addEmail(email.trim());
      setEmailStep("code");
    } catch (e) {
      setEmailErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  const confirmEmail = async () => {
    setEmailErr("");
    try {
      await api.confirmEmail(email.trim(), emailCode.trim());
      setEmailStep("idle");
      setEmail("");
      setEmailCode("");
      await refresh();
      toast.success(t("profile.emailAdded"));
    } catch (e) {
      setEmailErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("profile.title")} />
      <NextSteps />
      <Card>
        <CardContent className="space-y-1 text-sm">
          <div className="font-medium">
            {p.first_name} {p.last_name}
          </div>
          <div className="text-muted-foreground">
            {p.student_id_number} · {catalogLabel(p.program, i18n.language)}
          </div>
          <div className="text-muted-foreground">
            GPA {p.current_gpa ?? "—"}
            {p.course_year != null &&
              ` · ${p.course_year === 5 ? t("profile.graduated") : t("profile.course", { n: p.course_year })}`}
            {p.graduation_year != null &&
              (p.course_year === 5
                ? ` · ${t("profile.graduatedIn", { year: `${p.graduation_year - 1} - ${p.graduation_year}` })}`
                : ` · ${t("profile.graduates", { year: p.graduation_year })}`)}
          </div>
          <div className="text-muted-foreground">
            {t("profile.languageLevel")}: {p.language_level ?? "—"}
          </div>
          {p.bio && <p className="pt-1 text-foreground/80">{p.bio}</p>}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("profile.telegram")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {me?.telegram_id ? (
            <p className="text-muted-foreground">
              {t("profile.telegramLinked")}{" "}
              <span className="font-medium text-foreground">#{me.telegram_id}</span>
            </p>
          ) : (
            <>
              <p className="text-muted-foreground">{t("profile.telegramHint")}</p>
              <Button size="sm" onClick={linkTelegram}>
                {t("profile.linkTelegram")}
              </Button>
              {tgLink && (
                <p className="break-all text-xs">
                  <a
                    href={tgLink}
                    target="_blank"
                    rel="noreferrer"
                    className="font-medium text-brand-700 hover:underline"
                  >
                    {tgLink}
                  </a>
                </p>
              )}
              {tgErr && <p className="text-xs text-destructive">{tgErr}</p>}
            </>
          )}
        </CardContent>
      </Card>

      {/* Pochta — IXTIYORIY zaxira kanal (0017). Ro'yxatdan o'tishda
          so'ralmaydi; bu yerda qo'shilsa, Telegram yo'qolganda parolni
          tiklash yo'li ochiq qoladi. */}
      <Card>
        <CardHeader>
          <CardTitle>{t("profile.email")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {me?.corporate_email ? (
            <p className="text-muted-foreground">
              <span className="font-medium text-foreground">{me.corporate_email}</span>
              {me.email_verified ? (
                <Badge variant="success" className="ml-2">
                  {t("profile.emailVerified")}
                </Badge>
              ) : null}
            </p>
          ) : emailStep === "idle" ? (
            <>
              <p className="text-muted-foreground">{t("profile.emailHint")}</p>
              <div className="flex gap-2">
                <Input
                  value={email}
                  placeholder="ism.familiya@turin.uz"
                  onChange={(e) => setEmail(e.target.value)}
                />
                <Button size="sm" onClick={sendEmailCode} disabled={!email.trim()}>
                  {t("profile.emailSendCode")}
                </Button>
              </div>
            </>
          ) : (
            <>
              <p className="text-muted-foreground">{t("profile.emailCodeSent", { email })}</p>
              <div className="flex gap-2">
                <Input
                  value={emailCode}
                  inputMode="numeric"
                  placeholder="000000"
                  onChange={(e) => setEmailCode(e.target.value)}
                />
                <Button size="sm" onClick={confirmEmail} disabled={emailCode.trim().length !== 6}>
                  {t("profile.emailConfirm")}
                </Button>
              </div>
              <button
                type="button"
                className="text-xs text-muted-foreground hover:text-foreground"
                onClick={() => setEmailStep("idle")}
              >
                ← {t("profile.emailChange")}
              </button>
            </>
          )}
          {emailErr && <p className="text-xs text-destructive">{emailErr}</p>}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("profile.skills")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {p.skills.length === 0 && <span className="text-xs text-muted-foreground/70">—</span>}
            {p.skills.map((s) => (
              <Badge key={s.id} variant={s.is_verified ? "success" : "default"}>
                {s.skill_name}
                {s.is_verified ? ` — ${t("profile.verified")}` : ""}
                {/* CV'dan olingani belgilanadi: AI noto'g'ri o'qigan bo'lsa
                    talaba uni ko'rib o'chiradi (reja 3-bosqich). */}
                {s.source === "CV" && ` · ${t("profile.fromCv")}`}
                <button
                  type="button"
                  className="ml-1 hover:text-destructive"
                  aria-label={t("profile.removeSkill")}
                  onClick={async () => {
                    try {
                      await api.deleteSkill(s.id);
                      await reload();
                    } catch (e) {
                      toast.error(errorText(e));
                    }
                  }}
                >
                  ×
                </button>
              </Badge>
            ))}
          </div>
          {p.skills.some((s) => s.source === "CV") && (
            <p className="text-xs text-muted-foreground">{t("profile.fromCvHint")}</p>
          )}
          <div className="flex gap-2">
            <div className="flex-1">
              <Label>{t("profile.skillName")}</Label>
              <Input value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="w-32">
              <Label>{t("profile.proficiency")}</Label>
              <Input value={level} onChange={(e) => setLevel(e.target.value)} />
            </div>
          </div>
          <Button size="sm" onClick={addSkill} disabled={skillBusy}>
            {t("profile.addSkill")}
          </Button>
        </CardContent>
      </Card>

      <Projects projects={p.projects ?? []} onChanged={reload} />
    </div>
  );
}

const splitSkills = (text: string) =>
  text.split(",").map((s) => s.trim()).filter(Boolean);

/**
 * Loyihalar — ko'nikmaning DALILI (reja 3-bosqich). Xodim nomzodni
 * baholaganda "Python — loyihada ko'rsatilgan" deb ko'radi: bu "talaba
 * o'zi yozgan"dan kuchliroq (aniq ish, havola bor).
 */
function Projects({ projects, onChanged }: { projects: Project[]; onChanged: () => void }) {
  const { t } = useTranslation();
  const [form, setForm] = useState({ title: "", url: "", skills: "", description: "" });
  const [err, setErr] = useState("");

  const add = async () => {
    setErr("");
    try {
      await api.addProject({
        title: form.title.trim(),
        url: form.url.trim() || null,
        description: form.description.trim() || null,
        skills: splitSkills(form.skills),
      });
      setForm({ title: "", url: "", skills: "", description: "" });
      onChanged();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("profile.projects")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xs text-muted-foreground">{t("profile.projectsHint")}</p>
        {projects.length === 0 && <span className="text-xs text-muted-foreground/70">—</span>}
        {projects.map((pr) => (
          <div key={pr.id} className="flex items-start gap-2 rounded-md border p-2 text-sm">
            <div className="flex-1 space-y-0.5">
              <div className="font-medium">
                {pr.url ? (
                  <a className="underline" href={pr.url} target="_blank" rel="noreferrer">
                    {pr.title}
                  </a>
                ) : (
                  pr.title
                )}
              </div>
              {pr.description && <p className="text-xs text-muted-foreground">{pr.description}</p>}
              <div className="flex flex-wrap gap-1">
                {pr.skills.map((s) => (
                  <Badge key={s}>{s}</Badge>
                ))}
              </div>
            </div>
            <button
              type="button"
              className="text-muted-foreground hover:text-destructive"
              aria-label={t("profile.removeProject")}
              onClick={async () => {
                try {
                  await api.deleteProject(pr.id);
                  onChanged();
                } catch (e) {
                  toast.error(errorText(e));
                }
              }}
            >
              ×
            </button>
          </div>
        ))}
        <div className="grid gap-2 sm:grid-cols-2">
          <div>
            <Label>{t("profile.projectTitle")}</Label>
            <Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </div>
          <div>
            <Label>{t("profile.projectUrl")}</Label>
            <Input value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} />
          </div>
          <div className="sm:col-span-2">
            <Label>{t("profile.projectSkills")}</Label>
            <Input
              value={form.skills}
              placeholder="Python, AutoCAD"
              onChange={(e) => setForm({ ...form, skills: e.target.value })}
            />
          </div>
          <div className="sm:col-span-2">
            <Label>{t("profile.projectDescription")}</Label>
            <Input
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
            />
          </div>
        </div>
        {err && <p className="text-xs text-destructive">{err}</p>}
        <Button size="sm" disabled={!form.title.trim()} onClick={add}>
          {t("profile.addProject")}
        </Button>
      </CardContent>
    </Card>
  );
}
