import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { Download, MoreHorizontal, RefreshCw, Send, ShieldCheck, X } from "lucide-react";
import { api, ApiError, catalogLabel, type StudentRow } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { Checkbox } from "@/components/ui/checkbox";
import { toast } from "@/components/ui/sonner";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

// Kontekst panelidagi amallar — bir xil darajada (bittasi "asosiy" bo'lib ajralmaydi).
const ACTION = "text-brand-700 hover:bg-brand-100 hover:text-brand-800";

const EMPLOYMENT = ["SEEKING", "EMPLOYED", "NOT_SEEKING", "STUDYING", "SELF_EMPLOYED", "OTHER"];

/**
 * Talabalar bo'limi (0022) — botda ro'yxatdan o'tgan hamma talaba.
 *
 * Yangi ro'yxatdan o'tganlar tepada. Qatorni bosish profilga olib boradi:
 * shaxsiy ma'lumot, reestr bilan solishtirish, ariza va hujjatlar.
 */
export function Students() {
  const { t, i18n } = useTranslation();
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [programId, setProgramId] = useState("");
  const [regionId, setRegionId] = useState("");
  const [verified, setVerified] = useState("");
  const [employment, setEmployment] = useState("");
  const programs = useApi(() => api.programs(), []);
  const regions = useApi(() => api.regions(), []);
  const { data, loading, error, reload } = useApi(
    () =>
      api.searchStudents({
        newest_first: true,
        q: search || undefined,
        program_id: programId || undefined,
        region_id: regionId || undefined,
        registry_verified: verified || undefined,
        employment_status: employment || undefined,
      }),
    [search, programId, regionId, verified, employment],
  );

  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const canVerify = perms.includes("PROFILE_VERIFY");
  const canMessage = perms.includes("STUDENT_MESSAGE");
  const navigate = useNavigate();
  // Tanlov — faqat HOZIR ko'rinib turgan qatorlardan (filtr o'zgarsa yashiringan
  // talaba tasodifan amalga tushib qolmasin).
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const rows = data ?? [];
  const picked = rows.filter((r) => selected.has(r.student_id));
  const allPicked = rows.length > 0 && picked.length === rows.length;
  const [messageTo, setMessageTo] = useState<StudentRow[] | null>(null);
  const [busy, setBusy] = useState(false);

  const toggle = (id: string) =>
    setSelected((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };
  const verify = (list: StudentRow[]) =>
    run(async () => {
      const r = await api.bulkVerifyStudents(list.map((x) => x.student_id));
      toast.success(t("students.verifiedN", { n: r.verified, already: r.already }));
      setSelected(new Set());
      reload();
    });
  const exportCsv = (list: StudentRow[]) => run(() => api.exportStudentsCsv(list.map((x) => x.student_id)));

  const all = (label: string) => ({ value: "ALL", label });
  const pick = (set: (v: string) => void) => (v: string) => set(v === "ALL" ? "" : v);

  return (
    <div className="space-y-4">
      <PageHeader title={t("students.title")} />

      <Card>
        <CardContent className="flex flex-wrap items-end gap-3">
          <form
            className="w-64"
            onSubmit={(e) => {
              e.preventDefault();
              setSearch(q.trim());
            }}
          >
            <Label>{t("students.search")}</Label>
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("students.searchHint")} />
          </form>
          <div className="w-52">
            <Label>{t("students.program")}</Label>
            <SelectField
              value={programId || "ALL"}
              onValueChange={pick(setProgramId)}
              options={[all(t("students.all")), ...(programs.data ?? []).map((o) => ({ value: o.id, label: o.label }))]}
            />
          </div>
          <div className="w-48">
            <Label>{t("students.region")}</Label>
            <SelectField
              value={regionId || "ALL"}
              onValueChange={pick(setRegionId)}
              options={[all(t("students.all")), ...(regions.data ?? []).map((o) => ({ value: o.id, label: o.label }))]}
            />
          </div>
          <div className="w-44">
            <Label>{t("students.verification")}</Label>
            <SelectField
              value={verified || "ALL"}
              onValueChange={pick(setVerified)}
              options={[
                all(t("students.all")),
                { value: "true", label: t("students.verified") },
                { value: "false", label: t("students.unverified") },
              ]}
            />
          </div>
          <div className="w-48">
            <Label>{t("students.employment")}</Label>
            <SelectField
              value={employment || "ALL"}
              onValueChange={pick(setEmployment)}
              options={[all(t("students.all")), ...EMPLOYMENT.map((e) => ({ value: e, label: t(`students.emp.${e}`) }))]}
            />
          </div>
          <Button variant="outline" className="ml-auto" onClick={reload}>
            <RefreshCw />
            {t("common.refresh")}
          </Button>
        </CardContent>
      </Card>

      {loading && <SkeletonRows rows={5} />}
      {error && <p className="text-sm text-destructive">{error}</p>}
      {!loading && data && !data.length && <p className="text-sm text-muted-foreground">{t("students.empty")}</p>}

      {!loading && data && data.length > 0 && (
        <Card className="gap-0 overflow-hidden py-0">
          {/* Kontekst paneli (Material/Google Admin naqshi): jadvalning O'Z
              sarlavhasi. Balandligi doim bir xil — tanlanganda jadval sakramaydi;
              amallar bir xil darajada, ✕ va son chapda birga. */}
          <div
            className={cn(
              "flex h-12 items-center gap-1 border-b px-2 text-sm transition-colors",
              picked.length ? "bg-brand-50 text-brand-700" : "text-muted-foreground",
            )}
          >
            {picked.length ? (
              <>
                <Button
                  size="icon"
                  variant="ghost"
                  className="size-8 text-brand-700 hover:bg-brand-100"
                  aria-label={t("students.clearSelection")}
                  onClick={() => setSelected(new Set())}
                >
                  <X />
                </Button>
                <span className="mr-auto pl-1 font-medium">{t("students.selectedN", { n: picked.length })}</span>
                {canVerify && picked.some((r) => !r.registry_verified) && (
                  <Button size="sm" variant="ghost" className={ACTION} disabled={busy} onClick={() => verify(picked)}>
                    <ShieldCheck />
                    {t("regs.verify")}
                  </Button>
                )}
                {canMessage && (
                  <Button size="sm" variant="ghost" className={ACTION} disabled={busy} onClick={() => setMessageTo(picked)}>
                    <Send />
                    {t("students.message")}
                  </Button>
                )}
                <Button size="sm" variant="ghost" className={ACTION} disabled={busy} onClick={() => exportCsv(picked)}>
                  <Download />
                  {t("students.exportCsv")}
                </Button>
              </>
            ) : (
              <span className="pl-2">{t("students.totalN", { n: rows.length })}</span>
            )}
          </div>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-8">
                    <Checkbox
                      aria-label={t("students.selectAll")}
                      checked={allPicked ? true : picked.length ? "indeterminate" : false}
                      onCheckedChange={(v) => setSelected(new Set(v === true ? rows.map((r) => r.student_id) : []))}
                    />
                  </TableHead>
                  <TableHead>{t("students.name")}</TableHead>
                  <TableHead>{t("students.id")}</TableHead>
                  <TableHead>{t("students.program")}</TableHead>
                  <TableHead>{t("students.region")}</TableHead>
                  <TableHead>{t("students.phone")}</TableHead>
                  <TableHead>{t("students.employment")}</TableHead>
                  <TableHead>{t("students.verification")}</TableHead>
                  <TableHead>{t("students.registered")}</TableHead>
                  <TableHead className="w-8" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((s) => (
                  <TableRow
                    key={s.student_id}
                    data-state={selected.has(s.student_id) ? "selected" : undefined}
                    className={selected.has(s.student_id) ? "bg-brand-50/60 hover:bg-brand-50" : undefined}
                  >
                    <TableCell>
                      <Checkbox
                        aria-label={s.student_name}
                        checked={selected.has(s.student_id)}
                        onCheckedChange={() => toggle(s.student_id)}
                      />
                    </TableCell>
                    <TableCell className="font-medium">
                      <Link className="underline-offset-2 hover:underline" to={`/students/${s.student_id}`}>
                        {s.student_name}
                      </Link>
                    </TableCell>
                    <TableCell>{s.student_id_number}</TableCell>
                    <TableCell>{catalogLabel(s.program, i18n.language)}</TableCell>
                    <TableCell>{s.region ? catalogLabel(s.region, i18n.language) : "—"}</TableCell>
                    <TableCell>{s.phone_number ?? "—"}</TableCell>
                    <TableCell>{s.employment_status ? t(`students.emp.${s.employment_status}`) : "—"}</TableCell>
                    <TableCell>
                      {s.registry_verified ? (
                        <Badge variant="success">{t("students.verified")}</Badge>
                      ) : (
                        <Badge variant="warning">{t("students.unverified")}</Badge>
                      )}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {s.created_at ? new Date(s.created_at).toLocaleDateString(i18n.language) : "—"}
                    </TableCell>
                    <TableCell>
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button size="icon" variant="ghost" aria-label={t("students.actions")}>
                            <MoreHorizontal />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end">
                          <DropdownMenuItem onSelect={() => navigate(`/students/${s.student_id}`)}>
                            {t("students.openProfile")}
                          </DropdownMenuItem>
                          {canVerify && !s.registry_verified && (
                            <DropdownMenuItem onSelect={() => verify([s])}>{t("regs.verify")}</DropdownMenuItem>
                          )}
                          {canMessage && (
                            <DropdownMenuItem onSelect={() => setMessageTo([s])}>{t("students.message")}</DropdownMenuItem>
                          )}
                          <DropdownMenuItem onSelect={() => exportCsv([s])}>{t("students.exportCsv")}</DropdownMenuItem>
                        </DropdownMenuContent>
                      </DropdownMenu>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Dialog open={messageTo !== null} onOpenChange={(v) => !v && setMessageTo(null)}>
        <DialogContent className="max-w-lg">
          {messageTo && (
            <MessageForm
              to={messageTo}
              onDone={() => {
                setMessageTo(null);
                setSelected(new Set());
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function MessageForm({ to, onDone }: { to: StudentRow[]; onDone: () => void }) {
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
