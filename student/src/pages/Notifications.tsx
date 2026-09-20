import { useTranslation } from "react-i18next";
import { api } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardContent } from "@/components/ui/card";

/**
 * Ilova ichidagi bildirishnomalar (reja §9).
 *
 * YETKAZILMAGAN xabarlar HAM ko'rinadi va bu eng muhim qismi: Telegram
 * bog'lanmagan bo'lsa (SKIPPED) yoki pochta rad etgan bo'lsa (FAILED)
 * talaba xabarni boshqa hech qayerdan ko'rmaydi. Faqat yuborilganlarni
 * ko'rsatsak, ro'yxat aynan kerak bo'lgan paytda bo'sh bo'lardi.
 */
export function Notifications() {
  const { t, i18n } = useTranslation();
  const { data, loading, error, reload } = useApi(
    () => api.notifications(),
    // TIL o'zgarsa QAYTA so'raladi: matn SERVERDA renderlanadi
    // (foydalanuvchining profil tilida). Bo'sh bog'liqlik bilan til
    // almashtirilganda ro'yxat eski tilda qolib ketardi.
    [i18n.language],
  );
  const unread = data?.filter((n) => !n.read).length ?? 0;

  async function markAll() {
    await api.markNotificationsRead();
    reload();
  }

  return (
    <div className="space-y-4">
      <PageHeader title={t("notif.title")} />

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {error && <p className="text-sm text-red-600">{error}</p>}
      {data && !data.length && (
        <p className="rounded-xl border border-dashed border-line bg-surface/50 p-8 text-center text-sm text-muted">
          {t("notif.empty")}
        </p>
      )}

      {unread > 0 && (
        <Button size="sm" variant="outline" onClick={markAll}>
          {t("notif.markAll")}
        </Button>
      )}

      {data?.map((n) => (
        <Card key={n.id}>
          <CardContent className="space-y-1 py-3">
            <div className="flex items-start gap-2">
              {!n.read && <Badge variant="green">{t("notif.new")}</Badge>}
              <p className="flex-1 text-sm">{n.text}</p>
            </div>
            <div className="text-xs text-slate-500">
              {new Date(n.created_at).toLocaleString()}
              {/* Yetkazilmagan bo'lsa SABABI aytiladi: talaba botni
                  bog'lashi kerakligini shu yerdan tushunadi. */}
              {/* FAQAT Telegram uchun. `PLATFORM` qatori ham `SKIPPED`
                  bo'ladi (yuborish kerak emas — u shu ro'yxatda ko'rinishi
                  bilan yetkazilgan), ya'ni kanalni tekshirmasak
                  foydalanuvchiga "botni bog'lang" degan YOLG'ON maslahat
                  chiqardi. */}
              {n.channel === "TELEGRAM" && n.delivery_status === "SKIPPED" && (
                <span className="ml-2 text-warning">{t("notif.notDelivered")}</span>
              )}
              {n.delivery_status === "FAILED" && (
                <span className="ml-2 text-warning">{t("notif.deliveryFailed")}</span>
              )}
            </div>
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
