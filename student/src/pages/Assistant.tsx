import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, ApiError, type ChatTurn } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// backend CHAT_HISTORY_LIMIT (8) * 2 — user+model juftliklari; server ham cheklaydi
const CHAT_WINDOW = 16;

export function Assistant() {
  const { t } = useTranslation();
  const [mode, setMode] = useState<"career" | "interview">("career");
  const [history, setHistory] = useState<ChatTurn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async () => {
    const content = text.trim();
    if (!content) return;
    const next: ChatTurn[] = [...history, { role: "user", content }];
    setHistory(next);
    setText("");
    setBusy(true);
    try {
      const r = await api.chat(next.slice(-CHAT_WINDOW), mode);
      setHistory([...next, { role: "assistant", content: r.reply }]);
    } catch (e) {
      setHistory([
        ...next,
        { role: "assistant", content: e instanceof ApiError ? e.message : t("common.error") },
      ]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto flex h-[calc(100vh-3.5rem)] max-w-2xl flex-col px-4 py-4">
      <div className="mb-3 flex items-center gap-2">
        <h2 className="flex-1 text-lg font-semibold">{t("assistant.title")}</h2>
        {(["career", "interview"] as const).map((m) => (
          <Button
            key={m}
            size="sm"
            variant={mode === m ? "default" : "outline"}
            onClick={() => setMode(m)}
          >
            {t(`assistant.${m}`)}
          </Button>
        ))}
      </div>
      <div className="flex-1 space-y-2 overflow-y-auto rounded-lg border bg-white p-3">
        {history.map((m, i) => (
          <div
            key={i}
            className={
              "max-w-[85%] rounded-lg px-3 py-2 text-sm " +
              (m.role === "user"
                ? "ml-auto bg-slate-900 text-white"
                : "bg-slate-100 text-slate-800")
            }
          >
            {m.content}
          </div>
        ))}
        {busy && <div className="text-xs text-slate-400">…</div>}
      </div>
      <div className="mt-3 flex gap-2">
        <Input
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && send()}
          placeholder={t("assistant.placeholder")}
        />
        <Button onClick={send} disabled={busy}>
          {t("assistant.send")}
        </Button>
      </div>
    </div>
  );
}
