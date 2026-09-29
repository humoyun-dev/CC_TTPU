import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Send } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/input";
import { toast } from "@/components/ui/sonner";
import { DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";

/** Xabar oluvchi — ro'yxat qatori ham, profil ham shu ikki maydonni beradi. */
export type Recipient = { student_id: string; student_name: string };

/**
 * Tanlangan talabalarga botda xabar (0022). Talabalar ro'yxati va profil
 * sahifasi bir xil oynani ishlatadi — matn, hisoblagich, natija xabari.
 */
export function StudentMessageForm({ to, onDone }: { to: Recipient[]; onDone: () => void }) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      const r = await api.messageStudents(to.map((x) => x.student_id), text.trim());
      toast.success(t("students.messageQueued", { n: r.queued }));
      if (r.no_telegram.length) toast.warning(t("students.noTelegram", { ids: r.no_telegram.join(", ") }));
      onDone();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <DialogHeader>
        <DialogTitle>{t("students.messageTitle", { n: to.length })}</DialogTitle>
      </DialogHeader>
      <p className="text-xs text-muted-foreground">
        {to.slice(0, 5).map((x) => x.student_name).join(", ")}
        {to.length > 5 ? ` +${to.length - 5}` : ""}
      </p>
      <Textarea
        rows={5}
        maxLength={1000}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={t("students.messageHint")}
      />
      <p className="text-right text-xs text-muted-foreground">{text.length}/1000</p>
      <DialogFooter>
        <Button disabled={busy || !text.trim()} onClick={send}>
          <Send />
          {t("students.send")}
        </Button>
      </DialogFooter>
    </>
  );
}
