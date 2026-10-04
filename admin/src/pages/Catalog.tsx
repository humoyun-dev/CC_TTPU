import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  CATALOG_TYPES,
  type CatalogItem,
  type CatalogItemBody,
  errorText,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, Label } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/* Sinonimlar vergul bilan: "python3, py" -> ["python3", "py"]. Server ularni
   kichik harfga keltiradi va takrorini olib tashlaydi. */
const splitAliases = (text: string) =>
  text.split(",").map((a) => a.trim()).filter(Boolean);

const empty = (type: string): CatalogItemBody => ({
  type,
  code: "",
  name_uz: "",
  name_ru: "",
  name_en: "",
  sort_order: 0,
});

/**
 * Katalog boshqaruvi — yo'nalish / viloyat / soha ro'yxatlari.
 *
 * Nega bu ekran kerak: yo'nalishlar ro'yxati loyiha boshida MA'LUM EMAS va
 * har yili o'zgaradi (shu sababli migratsiya 0006 da ENUM'dan `catalog_items`
 * ga ko'chirildi). Ekran bo'lmasa "keyinchalik to'ldiriladi" amalda qo'lda
 * `curl` degani bo'lardi.
 *
 * O'CHIRISH tugmasi YO'Q: yozuvga talabalar va vakansiyalar havola qiladi va
 * DB'da RESTRICT turadi. Faqat nofaol qilish mumkin — nofaol yozuv yangi
 * tanlovlarda chiqmaydi, lekin eski qatorlar buzilmaydi.
 */
export function Catalog() {
  const { t } = useTranslation();
  const [type, setType] = useState<string>(CATALOG_TYPES[0]);
  const [showInactive, setShowInactive] = useState(false);
  const { data, loading, error, reload } = useApi(
    () => api.catalogItems(type, showInactive),
    [type, showInactive],
  );

  const [form, setForm] = useState<CatalogItemBody>(empty(CATALOG_TYPES[0]));
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<CatalogItemBody>) => setForm((p) => ({ ...p, ...patch }));
  // Sinonimlar XOM matn bo'lib turadi, saqlashda bo'linadi. Ilgari qiymat
  // massivdan qayta yig'ilardi va yozilgan vergul darhol yo'qolardi (A12).
  const [aliasText, setAliasText] = useState("");

  const pickType = (next: string) => {
    setType(next);
    setForm(empty(next));
    setAliasText("");
  };

  const create = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.createCatalogItem({
        ...form,
        type,
        ...(type === "SKILL" ? { aliases: splitAliases(aliasText) } : {}),
      });
      setForm(empty(type));
      setAliasText("");
      reload();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("catalog.title")} />

      <div className="flex flex-wrap items-center gap-2">
        {CATALOG_TYPES.map((ct) => (
          <Button
            key={ct}
            size="sm"
            variant={ct === type ? "default" : "outline"}
            onClick={() => pickType(ct)}
          >
            {t(`catalog.type_${ct}`)}
          </Button>
        ))}
        <label className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
<Checkbox checked={showInactive} onCheckedChange={(v) => setShowInactive(v === true)} />
          {t("catalog.showInactive")}
        </label>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t("catalog.newTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-3 md:grid-cols-3">
          <div>
            <Label>{t("catalog.code")}</Label>
            <Input
              value={form.code}
              placeholder="COMPUTER_ENG"
              onChange={(e) => set({ code: e.target.value.toUpperCase() })}
            />
            {/* Kod — barqaror mashina kaliti; server faqat A-Z 0-9 _ qabul
                qiladi va uni o'zi kattalashtiradi. */}
            <p className="mt-1 text-xs text-muted-foreground">{t("catalog.codeHint")}</p>
          </div>
          <div>
            <Label>{t("catalog.nameUz")}</Label>
            <Input value={form.name_uz} onChange={(e) => set({ name_uz: e.target.value })} />
          </div>
          <div>
            <Label>{t("catalog.sortOrder")}</Label>
            <Input
              type="number"
              value={String(form.sort_order ?? 0)}
              onChange={(e) => set({ sort_order: Number(e.target.value) || 0 })}
            />
          </div>
          <div>
            <Label>{t("catalog.nameRu")}</Label>
            <Input
              value={form.name_ru ?? ""}
              onChange={(e) => set({ name_ru: e.target.value })}
            />
          </div>
          <div>
            <Label>{t("catalog.nameEn")}</Label>
            <Input
              value={form.name_en ?? ""}
              onChange={(e) => set({ name_en: e.target.value })}
            />
          </div>
          {type === "SKILL" && (
            <div className="col-span-full">
              <Label>{t("catalog.aliases")}</Label>
              <Input
                value={aliasText}
                placeholder="python3, py"
                onChange={(e) => setAliasText(e.target.value)}
              />
              <p className="mt-1 text-xs text-muted-foreground">{t("catalog.aliasesHint")}</p>
            </div>
          )}
          <div className="flex items-end">
            <Button
              className="w-full"
              disabled={busy || !form.code.trim() || !form.name_uz.trim()}
              onClick={create}
            >
              {t("catalog.add")}
            </Button>
          </div>
          {err && <p className="col-span-full text-xs text-destructive">{err}</p>}
        </CardContent>
      </Card>

      {loading && <SkeletonRows rows={4} />}
      {error && <p className="text-sm text-destructive">{error}</p>}
      {data && !data.length && (
        <p className="text-sm text-muted-foreground">{t("catalog.empty")}</p>
      )}

      <div className="space-y-2">
        {data?.map((item) => (
          <Row key={item.id} item={item} onChanged={reload} />
        ))}
      </div>
    </div>
  );
}

function Row({ item, onChanged }: { item: CatalogItem; onChanged: () => void }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({
    name_uz: item.name_uz,
    name_ru: item.name_ru ?? "",
    name_en: item.name_en ?? "",
    sort_order: item.sort_order,
    aliases: (item.aliases ?? []).join(", "),
  });
  const [err, setErr] = useState("");

  const act = (fn: () => Promise<unknown>) => async () => {
    setErr("");
    try {
      await fn();
      onChanged();
    } catch (e) {
      setErr(errorText(e));
    }
  };

  return (
    <Card>
      <CardContent className="space-y-2 py-3 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <code className="rounded bg-muted px-1.5 py-0.5 text-xs">{item.code}</code>
          <span className="font-medium text-foreground">{item.name_uz}</span>
          <span className="text-xs text-muted-foreground">
            {[item.name_ru, item.name_en].filter(Boolean).join(" · ")}
          </span>
          <Badge className="ml-auto">#{item.sort_order}</Badge>
          {!item.is_active && <Badge>{t("catalog.inactive")}</Badge>}
        </div>
        {item.type === "SKILL" && !!item.aliases?.length && (
          <p className="text-xs text-muted-foreground">
            {t("catalog.aliases")}: {item.aliases.join(", ")}
          </p>
        )}

        {editing && (
          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <Input
              value={draft.name_uz}
              onChange={(e) => setDraft({ ...draft, name_uz: e.target.value })}
            />
            <Input
              value={draft.name_ru}
              onChange={(e) => setDraft({ ...draft, name_ru: e.target.value })}
            />
            <Input
              value={draft.name_en}
              onChange={(e) => setDraft({ ...draft, name_en: e.target.value })}
            />
            <Input
              type="number"
              value={String(draft.sort_order)}
              onChange={(e) =>
                setDraft({ ...draft, sort_order: Number(e.target.value) || 0 })
              }
            />
            {item.type === "SKILL" && (
              <Input
                className="col-span-full"
                placeholder={t("catalog.aliases")}
                value={draft.aliases}
                onChange={(e) => setDraft({ ...draft, aliases: e.target.value })}
              />
            )}
          </div>
        )}

        {err && <p className="text-xs text-destructive">{err}</p>}

        <div className="flex gap-2">
          {editing ? (
            <>
              <Button
                size="sm"
                disabled={!draft.name_uz.trim()}
                onClick={act(async () => {
                  await api.updateCatalogItem(item.id, {
                    name_uz: draft.name_uz,
                    name_ru: draft.name_ru || null,
                    name_en: draft.name_en || null,
                    sort_order: draft.sort_order,
                    ...(item.type === "SKILL" ? { aliases: splitAliases(draft.aliases) } : {}),
                  });
                  setEditing(false);
                })}
              >
                {t("common.save")}
              </Button>
              <Button size="sm" variant="outline" onClick={() => setEditing(false)}>
                {t("common.cancel")}
              </Button>
            </>
          ) : (
            <Button size="sm" variant="outline" onClick={() => setEditing(true)}>
              {t("catalog.edit")}
            </Button>
          )}
          {/* O'CHIRISH YO'Q — faqat faollikni almashtirish (DB'da RESTRICT). */}
          <Button
            size="sm"
            variant="outline"
            onClick={act(() => api.updateCatalogItem(item.id, { is_active: !item.is_active }))}
          >
            {item.is_active ? t("catalog.deactivate") : t("catalog.activate")}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
