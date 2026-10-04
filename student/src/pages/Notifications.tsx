import { useTranslation } from "react-i18next";
import { api, errorText } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Empty } from "@/components/ui/empty";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";
import { BellOff, CheckCheck } from "lucide-react";
import { fmtDateTime } from "@/lib/utils";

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
    try {
      await api.markNotificationsRead();
      toast.success(t("notif.allRead"));
      reload();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader title={t("notif.title")} />

      {loading && <SkeletonRows rows={4} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {data && !data.length && <Empty icon={<BellOff />} title={t("notif.empty")} />}

      {unread > 0 && (
        <Button size="sm" variant="outline" onClick={markAll}>
          <CheckCheck />
          {t("notif.markAll")}
        </Button>
      )}

      {/* Registr: bildirishnomalar VAQT bo'yicha o'qiladi — qatorlar
          ketma-ketlikni ko'rsatadi, alohida kartalar esa uzadi. */}
      {data && data.length > 0 && (
        <Register>
          {data.map((n, i) => (
            <RegisterRow key={n.id} index={i} className="space-y-1">
                <div className="flex items-start gap-2">
                  {!n.read && <Badge variant="signal">{t("notif.new")}</Badge>}
                  <p className="flex-1 text-sm">{n.text}</p>
                </div>
                <div className="text-xs text-muted-foreground">
                  {fmtDateTime(n.created_at)}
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
            </RegisterRow>
          ))}
        </Register>
      )}
    </div>
  );
}
