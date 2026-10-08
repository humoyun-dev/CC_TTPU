import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { BookOpen } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { useAuth } from "@/lib/auth";
import { errorText } from "@/lib/api";
import { knowledgeApi, type AskSource, type AskTurn, type KnowledgeDoc } from "@/lib/apiKnowledge";
import { useApi } from "@/lib/useApi";
import { fmtDateTime } from "@/lib/utils";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Empty } from "@/components/ui/empty";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";

type Tab = "docs" | "ask";

/**
 * Bilim bazasi (qaror LE): hujjatlar va xodim savol-javobi. Talaba
 * yordamchisi tartib savollariga FAQAT shu hujjatlardan javob beradi.
 */
export function Knowledge() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const canManage = perms.includes("KNOWLEDGE_MANAGE");
  const [tab, setTab] = useState<Tab>(canManage ? "docs" : "ask");

  return (
    <div className="space-y-4">
      <PageHeader title={t("knowledge.title")} subtitle={t("knowledge.subtitle")} />
      <Tabs value={tab} onValueChange={(v) => setTab(v as Tab)}>
        <TabsList>
          {canManage && <TabsTrigger value="docs">{t("knowledge.tabDocs")}</TabsTrigger>}
          {perms.includes("KNOWLEDGE_ASK") && (
            <TabsTrigger value="ask">{t("knowledge.tabAsk")}</TabsTrigger>
          )}
        </TabsList>
      </Tabs>
      {tab === "docs" && canManage ? <Documents /> : <Ask />}
    </div>
  );
}

const STATUS_VARIANT = { READY: "success", PENDING: "default", FAILED: "destructive" } as const;

function Documents() {
  const { t } = useTranslation();
  const { data, loading, error, reload } = useApi(() => knowledgeApi.list(), []);
  const pending = (data ?? []).some((d) => d.status === "PENDING");

  // Indekslash fonda (worker tiki, ~1 daqiqa) — kutayotgan bor ekan yangilab turamiz.
  useEffect(() => {
    if (!pending) return;
    const id = window.setInterval(() => void reload(), 5000);
    return () => window.clearInterval(id);
  }, [pending, reload]);

  return (
    <div className="space-y-4">
      <UploadForm onDone={reload} />
      {loading && !data && <SkeletonRows rows={3} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {data && !data.length && <Empty icon={<BookOpen />} title={t("knowledge.empty")} />}
      {data && data.length > 0 && (
        <Register>
          {data.map((d, i) => (
            <DocRow key={d.id} d={d} index={i} onDone={reload} />
          ))}
        </Register>
      )}
    </div>
  );
}

function UploadForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation();
  const [title, setTitle] = useState("");
  const [audience, setAudience] = useState("STUDENT");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  const submit = async () => {
    if (!file || !title.trim()) return;
    setBusy(true);
    try {
      await knowledgeApi.upload(title.trim(), audience, file);
      toast.success(t("knowledge.uploaded"));
      setTitle("");
      setFile(null);
      if (input.current) input.current.value = "";
      onDone();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3 rounded-lg border bg-card p-4">
      <Alert>
        <AlertDescription>{t("knowledge.privacyWarning")}</AlertDescription>
      </Alert>
      <div className="grid gap-3 md:grid-cols-[1fr_12rem]">
        <div className="space-y-1.5">
          <Label htmlFor="kb-title">{t("knowledge.docTitle")}</Label>
          <Input id="kb-title" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="kb-aud">{t("knowledge.audience")}</Label>
          <Select id="kb-aud" value={audience} onChange={(e) => setAudience(e.target.value)}>
            <option value="STUDENT">{t("knowledge.aud_STUDENT")}</option>
            <option value="STAFF">{t("knowledge.aud_STAFF")}</option>
          </Select>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {/* Brauzerning o'z "Choose File" matni tarjima qilinmaydi — yashirin
            input va o'zimizning tugma. */}
        <input
          ref={input}
          type="file"
          accept=".pdf,.docx,.txt,.md"
          aria-label={t("knowledge.file")}
          onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          className="hidden"
        />
        <Button variant="outline" onClick={() => input.current?.click()}>
          {t("knowledge.chooseFile")}
        </Button>
        <span className="text-sm text-muted-foreground">{file ? file.name : t("knowledge.file")}</span>
        <Button onClick={submit} disabled={busy || !file || !title.trim()}>
          {t("knowledge.upload")}
        </Button>
      </div>
    </div>
  );
}

function DocRow({ d, index, onDone }: { d: KnowledgeDoc; index: number; onDone: () => void }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const replace = useRef<HTMLInputElement>(null);
  const guide = d.source === "GUIDE";

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(ok);
      onDone();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  };

  return (
    <RegisterRow index={index} className="space-y-1.5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{d.title}</span>
        <Badge variant={STATUS_VARIANT[d.status]}>{t(`knowledge.status_${d.status}`)}</Badge>
        <Badge>{t(`knowledge.aud_${d.audience}`)}</Badge>
        {guide && <Badge>{t("knowledge.guide")}</Badge>}
      </div>
      <p className="text-xs text-muted-foreground">
        {t("knowledge.chunks", { n: d.chunk_count })} · {fmtDateTime(d.updated_at)}
        {d.created_by_name ? ` · ${d.created_by_name}` : ""}
      </p>
      {d.status === "FAILED" && d.error && (
        <p className="text-xs text-destructive">{t(`knowledge.error_${d.error}`)}</p>
      )}
      {!guide && (
        <div className="flex flex-wrap gap-2 pt-1">
          <input
            ref={replace}
            type="file"
            accept=".pdf,.docx,.txt,.md"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              // Qiymat tozalanadi — o'sha nomli (tahrirlangan) faylni qayta tanlash ham ishlasin.
              e.target.value = "";
              if (f) void run(() => knowledgeApi.update(d.id, { file: f }), t("knowledge.replaced"));
            }}
          />
          <Button size="sm" variant="outline" disabled={busy} onClick={() => replace.current?.click()}>
            {t("knowledge.replace")}
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() =>
              run(
                () => knowledgeApi.update(d.id, { audience: d.audience === "STUDENT" ? "STAFF" : "STUDENT" }),
                t("knowledge.saved"),
              )
            }
          >
            {t(d.audience === "STUDENT" ? "knowledge.makeStaff" : "knowledge.makeStudent")}
          </Button>
          {d.status === "FAILED" && (
            <Button size="sm" variant="outline" disabled={busy}
              onClick={() => run(() => knowledgeApi.reindex(d.id), t("knowledge.queued"))}>
              {t("knowledge.reindex")}
            </Button>
          )}
          {confirming ? (
            <Button size="sm" variant="destructive" disabled={busy}
              onClick={() => run(() => knowledgeApi.remove(d.id), t("knowledge.deleted"))}>
              {t("knowledge.confirmDelete")}
            </Button>
          ) : (
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirming(true)}>
              {t("knowledge.delete")}
            </Button>
          )}
        </div>
      )}
    </RegisterRow>
  );
}

type AskMsg = AskTurn & { sources?: AskSource[] };

function Ask() {
  const { t } = useTranslation();
  const [msgs, setMsgs] = useState<AskMsg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<string | null>(null);

  const send = async () => {
    const q = text.trim();
    if (!q || busy) return;
    const history: AskTurn[] = msgs.slice(-16).map(({ role, content }) => ({ role, content }));
    setMsgs([...msgs, { role: "user", content: q }]);
    setText("");
    setBusy(true);
    try {
      const r = await knowledgeApi.ask(q, history);
      setMsgs((m) => [...m, { role: "assistant", content: r.reply, sources: r.sources }]);
    } catch (e) {
      setMsgs((m) => [...m, { role: "assistant", content: errorText(e) }]);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="space-y-2 rounded-lg border bg-card p-4">
        {!msgs.length && <p className="text-sm text-muted-foreground">{t("knowledge.askEmpty")}</p>}
        {msgs.map((m, i) => (
          <div key={i} className={m.role === "user" ? "ml-auto max-w-[85%] text-right" : "max-w-[85%]"}>
            <p className="whitespace-pre-wrap rounded-md bg-muted px-3 py-2 text-sm">{m.content}</p>
            {m.sources && m.sources.length > 0 && (
              <div className="mt-1 space-y-1 text-xs">
                {m.sources.map((s) => {
                  const key = `${i}-${s.n}`;
                  return (
                    <div key={key}>
                      <button type="button" className="text-left underline" onClick={() => setOpen(open === key ? null : key)}>
                        [{s.n}] {s.title}
                      </button>
                      {open === key && (
                        <p className="mt-1 whitespace-pre-wrap rounded border p-2 text-muted-foreground">{s.text}</p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        ))}
        {busy && <p className="text-xs text-muted-foreground">…</p>}
      </div>
      <div className="flex gap-2">
        <Textarea
          value={text}
          rows={2}
          placeholder={t("knowledge.askPlaceholder")}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void send();
            }
          }}
        />
        <Button onClick={send} disabled={busy || !text.trim()}>
          {t("knowledge.askSend")}
        </Button>
      </div>
    </div>
  );
}
