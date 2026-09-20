import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, catalogLabel } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Profile() {
  const { t, i18n } = useTranslation();
  const { me, refresh } = useAuth();
  const { data: p, loading, reload } = useApi(() => api.profile(), []);
  const [name, setName] = useState("");
  const [level, setLevel] = useState("");
  const [tgLink, setTgLink] = useState("");
  const [tgErr, setTgErr] = useState("");

  if (loading) return <p className="p-6 text-sm text-slate-500">{t("common.loading")}</p>;
  if (!p) return <p className="p-6 text-sm text-red-600">{t("common.error")}</p>;

  const addSkill = async () => {
    if (!name.trim()) return;
    await api.addSkill(name.trim(), level.trim() || "—");
    setName("");
    setLevel("");
    await reload();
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
      const tg = (window as { Telegram?: { WebApp?: { openTelegramLink?: (u: string) => void } } })
        .Telegram?.WebApp;
      if (r.deep_link && tg?.openTelegramLink) tg.openTelegramLink(r.deep_link);
      await refresh();
    } catch (e) {
      setTgErr(e instanceof ApiError ? e.message : t("common.error"));
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("profile.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1 text-sm">
          <div className="font-medium">
            {p.first_name} {p.last_name}
          </div>
          <div className="text-slate-500">
            {p.student_id_number} · {catalogLabel(p.program, i18n.language)}
          </div>
          <div className="text-slate-500">
            GPA {p.current_gpa} · {p.graduation_year}
          </div>
          <div className="text-slate-500">
            {t("profile.languageLevel")}: {p.language_level ?? "—"}
          </div>
          {p.bio && <p className="pt-1 text-slate-700">{p.bio}</p>}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("profile.telegram")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {me?.telegram_id ? (
            <p className="text-slate-600">
              {t("profile.telegramLinked")}{" "}
              <span className="font-medium text-ink">#{me.telegram_id}</span>
            </p>
          ) : (
            <>
              <p className="text-slate-600">{t("profile.telegramHint")}</p>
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
              {tgErr && <p className="text-xs text-red-600">{tgErr}</p>}
            </>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("profile.skills")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {p.skills.length === 0 && <span className="text-xs text-slate-400">—</span>}
            {p.skills.map((s) => (
              <Badge key={s.id} variant={s.is_verified ? "green" : "default"}>
                {s.skill_name}
                {s.is_verified ? ` — ${t("profile.verified")}` : ""}
              </Badge>
            ))}
          </div>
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
          <Button size="sm" onClick={addSkill}>
            {t("profile.addSkill")}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
