import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  catalogLabel,
  REQUEST_TYPES,
  WORK_MODES,
  type RequestType,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { toast } from "@/components/ui/sonner";
import { NextSteps, useNextSteps } from "@/components/Career";

/* Radix `Select` bo'sh satrni qiymat deb qabul qilmaydi ("tanlanmagan"
   holati shu bilan belgilanadi), shuning uchun "yo'q" uchun alohida
   belgi kerak. */
const NONE = "__none__";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

/**
 * Bandlik arizasi — talaba ekrani.
 *
 * Bot bilan BIR XIL endpointlarni ishlatadi (reja §6). Forma ochilganda
 * `POST /requests/me/draft/{type}` chaqiriladi: agar talaba arizani BOTDA
 * boshlagan bo'lsa, o'sha qoralama qaytadi va maydonlar to'ldirilgan holda
 * ko'rinadi — hech narsa qaytadan so'ralmaydi.
 */
export function Requests() {
  const { t, i18n } = useTranslation();
  const { data: rows, loading, reload } = useApi(() => api.myRequests(), []);
  const { data: regions } = useApi(() => api.regions(), []);
  // Tasdiqlanmagan talaba — forma o'rniga sabab (botda ham menyu yopiq).
  const { next, locked } = useNextSteps();

  const [type, setType] = useState<RequestType>("JOB");
  const [form, setForm] = useState({
    interests: "",
    preferred_region_id: "",
    work_mode: "",
    available_from: "",
    note: "",
  });

  // Foydalanuvchi FORMAGA TEGDIMI.
  //
  // `useState` EMAS, `useRef`: qiymat ASINXRON javob kelgan PAYTDA
  // o'qilishi kerak. State bo'lsa effekt yopilmasi (closure) o'zi
  // ishga tushgan renderdagi ESKI qiymatni ko'rardi va tekshiruv
  // hech narsa qilmasdi.
  const dirtyRef = useRef(false);
  // Forma SERVERDAGI qoralamadan to'ldirildimi.
  //
  // Eslatma ("botda boshlangan arizangiz davom etmoqda") shartи ilgari
  // `form.interests` edi — ya'ni talaba MATNNI O'ZI yozganda ham
  // chiqardi va yolg'on gapirardi.
  const [fromDraft, setFromDraft] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  // Qoralama saqlandimi — "saqlandi" belgisi uchun. Tur almashsa yoki
  // forma yana tahrirlansa TOZALANADI (eskirgan belgi yolg'on gapirardi).
  const [saved, setSaved] = useState(false);
  // Serverdagi qoralamaning id'si (bo'lsa). Saqlashda qator YO'Q bo'lsa
  // avval ochiladi, keyin yoziladi.
  const draftIdRef = useRef<string | null>(null);
  // Serverdan kelgan qoralama qiymatlari. Saqlashda faqat SHUNDAN
  // FARQ QILADIGANI yuboriladi — pastdagi izohga qarang.
  const loadedRef = useRef<Record<string, string>>({});

  // Tur o'zgarganda serverdagi qoralamani OLIB KELAMIZ — botda boshlangan
  // ariza shu yerda davom etadi.
  useEffect(() => {
    let cancelled = false;
    // Yangi TUR = boshqa ariza: uning saqlangan qoralamasi yuklanishi
    // kerak, shuning uchun belgi shu yerda TOZALANADI.
    dirtyRef.current = false;
    setFromDraft(false);
    setSaved(false);
    draftIdRef.current = null;
    loadedRef.current = {};
    void api
      .peekDraft(type)
      .then((d) => {
        if (cancelled) return;
        // FOYDALANUVCHI YOZGANINI YOZIB YUBORMAYMIZ.
        //
        // Bu so'rov ASINXRON: talaba turni almashtirib, javob kelguncha
        // maydonlarni to'ldirishga kirishadi. Shartsiz `setForm` esa
        // uning yozganini JIMGINA o'chirib, server qoralamasi (odatda
        // bo'sh) bilan almashtirardi — brauzer sinovida shu holat
        // aniqlandi: "MEN YOZGAN MATN" iz ham qoldirmay yo'qoldi.
        if (dirtyRef.current) {
          setErr("");
          return;
        }
        // `null` = bu tur bo'yicha qoralama YO'Q -> forma bo'sh.
        setFromDraft(d != null);
        draftIdRef.current = d?.request_id ?? null;
        loadedRef.current = (d?.draft_data ?? {}) as Record<string, string>;
        const saved = (d?.draft_data ?? {}) as Record<string, string | undefined>;
        setForm({
          interests: saved.interests ?? "",
          preferred_region_id: saved.preferred_region_id ?? "",
          work_mode: saved.work_mode ?? "",
          available_from: saved.available_from ?? "",
          note: saved.note ?? "",
        });
        setErr("");
      })
      .catch((e) => {
        if (cancelled) return;
        setErr(e instanceof ApiError ? e.message : t("common.error"));
      });
    return () => {
      cancelled = true;
    };
  }, [type, t]);

  const set = (patch: Partial<typeof form>) => {
    dirtyRef.current = true;
    setSaved(false);
    setForm((p) => ({ ...p, ...patch }));
  };

  /**
   * Qoralamani SERVERGA saqlaydi.
   *
   * NEGA KERAK: web formasi faqat React state'da yashardi — sahifa
   * yangilansa yoki brauzer yopilsa yozilgan hamma narsa YO'QOLARDI.
   * Bot esa har javobdan keyin saqlaydi, ya'ni ikki kanal bir xil
   * emas edi (tashqi tekshiruv topilmasi).
   *
   * NEGA AVTOMATIK EMAS: forma ochilishi DB'ga yozmasligi kerak (bo'sh
   * qator yaratmaydi), va har tugma bosilishida so'rov yuborish talaba
   * bilmagan holda qator ochishga olib kelardi. Saqlash ATAYLAB bo'ladi.
   *
   * Arizani yuborish ham qoralamani o'zi oladi — bu tugma yuborishga
   * TAYYOR BO'LMAGAN, keyinroq davom ettiriladigan holat uchun.
   */
  /**
   * Serverdagi qoralamadan FARQ QILADIGAN maydonlar.
   *
   * Saqlash tugmasi SHUNGA qaraydi, "formada qiymat bormi" ga emas.
   * Ilgari shart `form` da bo'sh bo'lmagan qiymat borligini tekshirardi,
   * ya'ni talaba HAMMA maydonni o'chirsa tugma o'chib qolar va eski
   * qoralama serverda qolaverardi — butunlay bo'shatib bo'lmasdi
   * (tashqi tekshiruv topilmasi).
   */
  const patchOf = (f: typeof form) =>
    Object.fromEntries(
      Object.entries(f).filter(([k, v]) => (loadedRef.current[k] ?? "") !== v),
    ) as Record<string, string>;
  const hasChanges = Object.keys(patchOf(form)).length > 0;

  const saveDraft = async () => {
    setBusy(true);
    setErr("");
    try {
      if (draftIdRef.current == null) {
        // Qator hali yo'q — ochamiz (bot ham shu endpointni ishlatadi;
        // mavjud bo'lsa yangisi YARATILMAYDI, mavjudi qaytadi).
        const opened = await api.openDraft(type);
        draftIdRef.current = opened.request_id;
      }
      // FAQAT O'ZGARGAN maydonlar yuboriladi — BO'SHATILGANI HAM.
      //
      // Ilgari shart `v !== ""` edi, ya'ni bo'sh maydon so'rovdan tushib
      // qolardi. Server esa `patch` ni mavjud qoralama bilan QO'SHADI,
      // demak talaba izohni o'chirib "Saqlash" bossa eski izoh bazada
      // qolar va sahifa qayta ochilganda yana chiqardi.
      //
      // Hamma maydonni shartsiz yuborish ham to'g'ri emas: talaba
      // orada BOTDA javob bergan bo'lsa, sahifadagi eskirgan bo'sh
      // qiymat uni bosib ketardi. Shuning uchun taqqoslash — serverdan
      // KELGAN qiymat bilan. Teginilmagan bo'sh maydon yuborilmaydi
      // (aks holda u "so'raldi va o'tkazib yuborildi" deb belgilanib,
      // bot uni boshqa so'ramay qo'yardi).
      const patch = patchOf(form);
      if (Object.keys(patch).length > 0) {
        await api.saveDraft(draftIdRef.current, patch);
        // Saqlangandan keyin "kelgan qiymat" ham yangilanadi, aks holda
        // ikkinchi bosishda o'sha patch qayta yuborilardi.
        loadedRef.current = { ...loadedRef.current, ...patch };
      }
      setSaved(true);
      toast.success(t("requests.draftSaved"));
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  const submit = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.submitRequest({
        type,
        interests: form.interests || null,
        preferred_region_id: form.preferred_region_id || null,
        work_mode: form.work_mode || null,
        available_from: form.available_from || null,
        note: form.note || null,
      });
      dirtyRef.current = false;
      setFromDraft(false);
      setSaved(false);
      // Yuborilgan ariza endi qoralama EMAS: eski id bilan saqlashga
      // urinish serverda 409 berardi ("tahrirlab bo'lmaydi").
      draftIdRef.current = null;
      loadedRef.current = {};
      setForm({
        interests: "",
        preferred_region_id: "",
        work_mode: "",
        available_from: "",
        note: "",
      });
      reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("requests.newTitle")} />
      {locked && next && <NextSteps limit={1} data={next} />}
      {!locked && next && (
        <Card>
          <CardHeader>
            <CardTitle>{t("requests.formTitle")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div>
              <Label>{t("requests.type")}</Label>
              <SelectField
                value={type}
                onValueChange={(v) => setType(v as RequestType)}
                options={REQUEST_TYPES.map((v) => ({
                  value: v,
                  label: t(`requests.type_${v}`),
                }))}
              />
            </div>

            {/* Botda boshlangan qoralama topilsa — talabaga aytamiz, aks holda
                u javoblari qayerdan kelganini tushunmasdi. */}
            {fromDraft && <p className="text-xs text-muted-foreground">{t("requests.continued")}</p>}

            <div>
              <Label>{t("requests.interests")}</Label>
              <Textarea
                value={form.interests}
                onChange={(e) => set({ interests: e.target.value })}
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label>{t("requests.region")}</Label>
                {/* Bo'sh qiymat Radix'da "" bo'la olmaydi (u "tanlanmagan"
                    degani), shuning uchun ALOHIDA `NONE` belgisi. */}
                <SelectField
                  value={form.preferred_region_id || NONE}
                  onValueChange={(v) => set({ preferred_region_id: v === NONE ? "" : v })}
                  options={[
                    { value: NONE, label: "—" },
                    ...(regions ?? []).map((r) => ({ value: r.id, label: r.label })),
                  ]}
                />
              </div>
              <div>
                <Label>{t("requests.mode")}</Label>
                <SelectField
                  value={form.work_mode || NONE}
                  onValueChange={(v) => set({ work_mode: v === NONE ? "" : v })}
                  options={[
                    { value: NONE, label: "—" },
                    ...WORK_MODES.map((m) => ({ value: m, label: t(`requests.mode_${m}`) })),
                  ]}
                />
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <Label>{t("requests.availableFrom")}</Label>
                <Input
                  type="date"
                  value={form.available_from}
                  onChange={(e) => set({ available_from: e.target.value })}
                />
              </div>
            </div>

            <div>
              <Label>{t("requests.note")}</Label>
              <Textarea value={form.note} onChange={(e) => set({ note: e.target.value })} />
            </div>

            {err && (
              <Alert variant="destructive">
                <AlertDescription>{err}</AlertDescription>
              </Alert>
            )}
            {/* Qoralama saqlangani — sahifada ham, TOAST bilan ham: forma
                uzun, tugma esa pastda; tasdiq ko'rinmay qolmasin. */}
            {saved && (
              <Alert variant="success">
                <AlertDescription>{t("requests.draftSaved")}</AlertDescription>
              </Alert>
            )}
            <div className="flex gap-2">
              <Button
                className="flex-1"
                variant="secondary"
                onClick={saveDraft}
                disabled={busy || !hasChanges}
              >
                {t("requests.saveDraft")}
              </Button>
              <Button
                className="flex-1"
                onClick={submit}
                disabled={busy || !form.interests.trim()}
              >
                {t("requests.submit")}
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>{t("requests.mineTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading && <p className="text-sm text-muted-foreground">{t("common.loading")}</p>}
          {!loading && !rows?.length && (
            <p className="text-sm text-muted-foreground">{t("requests.none")}</p>
          )}
          {rows?.map((r) => (
            <div key={r.id} className="rounded-lg border border-border p-3">
              <div className="flex items-center gap-2">
                <span className="font-medium text-foreground">{t(`requests.type_${r.type}`)}</span>
                {/* XOM ENUM EMAS: "ELIGIBLE_POOL" talabaga hech qanday
                    ma'no bermaydi. Applications.tsx da bu qoida bor edi,
                    shu ekranda esa tushib qolgan — brauzer sinovida
                    talabaga "SUBMITTED" deb ko'rindi. */}
                <Badge className="ml-auto">{t(`request.status.${r.status}`)}</Badge>
              </div>
              {r.interests && <p className="mt-1 text-sm text-muted-foreground">{r.interests}</p>}
              {r.preferred_region && (
                <p className="mt-1 text-xs text-muted-foreground">
                  {catalogLabel(r.preferred_region, i18n.language)}
                </p>
              )}
              {/* Xodimning TASHQI javobi. Ichki izohlar API javobida umuman
                  yo'q — backend alohida sxema ishlatadi. */}
              {r.staff_reply && (
                <p className="mt-2 rounded bg-muted p-2 text-sm text-foreground">
                  💬 {r.staff_reply}
                </p>
              )}
              {r.closure_reason && (
                <p className="mt-1 text-xs text-muted-foreground">🔒 {r.closure_reason}</p>
              )}
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
