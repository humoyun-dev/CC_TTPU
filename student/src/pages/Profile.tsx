import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function Profile() {
  const { t } = useTranslation();
  const { data: p, loading, reload } = useApi(() => api.profile(), []);
  const [name, setName] = useState("");
  const [level, setLevel] = useState("");

  if (loading) return <p className="p-6 text-sm text-slate-500">{t("common.loading")}</p>;
  if (!p) return <p className="p-6 text-sm text-red-600">{t("common.error")}</p>;

  const addSkill = async () => {
    if (!name.trim()) return;
    await api.addSkill(name.trim(), level.trim() || "—");
    setName("");
    setLevel("");
    await reload();
  };

  return (
    <div className="mx-auto max-w-lg space-y-4 px-4 py-6">
      <Card>
        <CardHeader>
          <CardTitle>{t("profile.title")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-1 text-sm">
          <div className="font-medium">
            {p.first_name} {p.last_name}
          </div>
          <div className="text-slate-500">
            {p.student_id_number} · {p.department}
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
