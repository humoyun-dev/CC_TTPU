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
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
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

  // Tur o'zgarganda serverdagi qoralamani OLIB KELAMIZ — botda boshlangan
  // ariza shu yerda davom etadi.
  useEffect(() => {
    let cancelled = false;
    // Yangi TUR = boshqa ariza: uning saqlangan qoralamasi yuklanishi
    // kerak, shuning uchun belgi shu yerda TOZALANADI.
    dirtyRef.current = false;
    setFromDraft(false);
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
    setForm((p) => ({ ...p, ...patch }));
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
      reload();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : t("common.error"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("requests.newTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <Label>{t("requests.type")}</Label>
            <Select value={type} onChange={(e) => setType(e.target.value as RequestType)}>
              {REQUEST_TYPES.map((v) => (
                <option key={v} value={v}>
                  {t(`requests.type_${v}`)}
                </option>
              ))}
            </Select>
          </div>

          {/* Botda boshlangan qoralama topilsa — talabaga aytamiz, aks holda
              u javoblari qayerdan kelganini tushunmasdi. */}
          {fromDraft && <p className="text-xs text-muted">{t("requests.continued")}</p>}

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
              <Select
                value={form.preferred_region_id}
                onChange={(e) => set({ preferred_region_id: e.target.value })}
              >
                <option value="">—</option>
                {regions?.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <Label>{t("requests.mode")}</Label>
              <Select value={form.work_mode} onChange={(e) => set({ work_mode: e.target.value })}>
                <option value="">—</option>
                {WORK_MODES.map((m) => (
                  <option key={m} value={m}>
                    {t(`requests.mode_${m}`)}
                  </option>
                ))}
              </Select>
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

          {err && <p className="text-xs text-danger">{err}</p>}
          <Button
            className="w-full"
            onClick={submit}
            disabled={busy || !form.interests.trim()}
          >
            {t("requests.submit")}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("requests.mineTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
          {!loading && !rows?.length && (
            <p className="text-sm text-muted">{t("requests.none")}</p>
          )}
          {rows?.map((r) => (
            <div key={r.id} className="rounded-lg border border-line p-3">
              <div className="flex items-center gap-2">
                <span className="font-medium text-ink">{t(`requests.type_${r.type}`)}</span>
                {/* XOM ENUM EMAS: "ELIGIBLE_POOL" talabaga hech qanday
                    ma'no bermaydi. Applications.tsx da bu qoida bor edi,
                    shu ekranda esa tushib qolgan — brauzer sinovida
                    talabaga "SUBMITTED" deb ko'rindi. */}
                <Badge className="ml-auto">{t(`request.status.${r.status}`)}</Badge>
              </div>
              {r.interests && <p className="mt-1 text-sm text-muted">{r.interests}</p>}
              {r.preferred_region && (
                <p className="mt-1 text-xs text-muted">
                  {catalogLabel(r.preferred_region, i18n.language)}
                </p>
              )}
              {/* Xodimning TASHQI javobi. Ichki izohlar API javobida umuman
                  yo'q — backend alohida sxema ishlatadi. */}
              {r.staff_reply && (
                <p className="mt-2 rounded bg-canvas p-2 text-sm text-ink">
                  💬 {r.staff_reply}
                </p>
              )}
              {r.closure_reason && (
                <p className="mt-1 text-xs text-muted">🔒 {r.closure_reason}</p>
              )}
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
