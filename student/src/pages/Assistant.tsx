import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, ApiError, type ChatSource, type ChatTurn } from "@/lib/api";
import { PageHeader } from "@/components/AppShell";
import { Markdown } from "@/components/Markdown";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// backend CHAT_HISTORY_LIMIT (8) * 2 — user+model juftliklari; server ham cheklaydi
const CHAT_WINDOW = 16;

type Msg = ChatTurn & { sources?: ChatSource[] };

export function Assistant() {
  const { t } = useTranslation();
  // `?job=<id>` — sinov suhbati TANLANGAN vakansiya uchun (5-bosqich): savollar
  // uning talablaridan tuziladi.
  const [params] = useSearchParams();
  const jobId = params.get("job");
  const [mode, setMode] = useState<"career" | "interview">(jobId ? "interview" : "career");
  const [history, setHistory] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async () => {
    const content = text.trim();
    if (!content) return;
    const next: Msg[] = [...history, { role: "user", content }];
    setHistory(next);
    setText("");
    setBusy(true);
    try {
      // Serverga faqat rol va matn — manbalar qayta yuborilmaydi.
      const turns: ChatTurn[] = next.slice(-CHAT_WINDOW).map(({ role, content }) => ({ role, content }));
      const r = await api.chat(turns, mode, mode === "interview" ? jobId : null);
      setHistory([...next, { role: "assistant", content: r.reply, sources: r.sources }]);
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
    <div className="flex h-[calc(100dvh-9rem)] min-h-[26rem] flex-col md:h-[calc(100dvh-8rem)]">
      <PageHeader
        title={t("assistant.title")}
        actions={
          <div className="flex gap-1.5">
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
        }
      />
      {jobId && mode === "interview" && (
        <p className="mb-2 text-xs text-muted-foreground">{t("career.interviewForJob")}</p>
      )}
      <div className="flex-1 space-y-2 overflow-y-auto rounded-md border border-border bg-card p-4">
        {/* Bo'sh ekran — taklif, bo'shliq emas: nimadan boshlashni
            aytmasa talaba oq maydonga qarab turadi. */}
        {history.length === 0 && !busy && (
          <p className="mx-auto max-w-[46ch] py-16 text-center text-sm text-muted-foreground">
            {t(`assistant.empty_${mode}`)}
          </p>
        )}
        {history.length === 0 && !busy && mode === "career" && (
          <p className="mx-auto max-w-[52ch] text-center text-xs text-muted-foreground">
            {t("assistant.memoryNotice")}
          </p>
        )}
        {history.map((m, i) => (
          <div
            key={i}
            className={
              "max-w-[85%] rounded-md px-3.5 py-2 text-sm " +
              (m.role === "user"
                ? "ml-auto whitespace-pre-wrap rounded-br-sm bg-brand-600 text-white"
                : "rounded-bl-sm bg-muted text-foreground")
            }
          >
            {/* Talaba xabari ODDIY MATN (whitespace-pre-wrap bilan) — u
                markdown yozmaydi va yozsa ham o'zi ko'rgani chiqishi kerak.
                AI javobi esa markdown bilan keladi. */}
            {m.role === "user" ? m.content : <Markdown text={m.content} />}
            {m.sources && m.sources.length > 0 && (
              <p className="mt-2 border-t border-border pt-1.5 text-xs text-muted-foreground">
                {t("assistant.sources")}:{" "}
                {m.sources.map((s) => `[${s.n}] ${s.title}`).join("; ")}
              </p>
            )}
          </div>
        ))}
        {busy && <div className="text-xs text-muted-foreground/70">…</div>}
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
