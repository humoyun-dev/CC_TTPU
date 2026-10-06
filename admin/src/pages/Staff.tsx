import { useState, type CSSProperties } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowRightLeft,
  Copy,
  KeyRound,
  LogOut,
  MoreHorizontal,
  Pencil,
  RefreshCw,
  Search,
  ShieldOff,
  UserCheck,
  UserPlus,
  Users,
  UserX,
  X,
} from "lucide-react";
import { errorText } from "@/lib/api";
import {
  apiStaff,
  STAFF_ROLES,
  type SetupLink,
  type StaffRole,
  type StaffRow,
} from "@/lib/apiStaff";
import { useApi } from "@/lib/useApi";
import { useAuth } from "@/lib/auth";
import { cn, fmtDateTime } from "@/lib/utils";
import { PageHeader } from "@/components/AppShell";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge, Register, RegisterRow } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Empty } from "@/components/ui/empty";
import { Input, Label } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/sonner";

/* Sarlavha va qatorlar BIR XIL ustunlarda. Amallar ustuni kengligi vakolatga
   bog'liq (rahbarda matnli tugma, texnik adminda menyu) — o'zgaruvchi orqali,
   chunki Tailwind sinf nomini yig'ib bo'lmaydi. */
const GRID = "lg:grid-cols-[minmax(0,1fr)_10rem_7.5rem_repeat(5,4.25rem)_var(--act)]";

type Confirm = { title: string; body: string; label: string; destructive?: boolean; run: () => Promise<void> };
type FormState = { row: StaffRow | null };

const nameOf = (s: StaffRow) => s.full_name || s.username || s.corporate_email || "—";

/**
 * Xodimlar (0025) — Register: kim, qaysi rolda, 2FA bormi, qachon kirgan va
 * qancha ish ko'tarib turibdi.
 *
 * Vakolatlar ikkiga bo'lingan (backend ham shunday qo'riqlaydi):
 *   - rahbar (`STAFF_TASK_ASSIGN`) — ro'yxat + "Ishlarini o'tkazish" (qaror R);
 *   - texnik admin (`USER_ADMIN`) — hisob: yaratish, tahrir, parol havolasi,
 *     2FA, sessiyalar, faollik. Biznes ishini taqsimlamaydi.
 */
export function Staff() {
  const { t } = useTranslation();
  const { me } = useAuth();
  const perms = me?.permissions ?? [];
  const isAdmin = perms.includes("USER_ADMIN");
  const canAssign = perms.includes("STAFF_TASK_ASSIGN");

  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [role, setRole] = useState("");
  const [active, setActive] = useState("");
  const { data, loading, error, reload } = useApi(
    () => apiStaff.list({ role, active, q: search }),
    [role, active, search],
  );

  const [form, setForm] = useState<FormState | null>(null);
  const [link, setLink] = useState<{ name: string; link: SetupLink } | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [moveFrom, setMoveFrom] = useState<StaffRow | null>(null);
  const [busy, setBusy] = useState(false);

  const rows = data ?? [];
  const filtered = Boolean(search || role || active);
  const resetFilters = () => {
    setQ("");
    setSearch("");
    setRole("");
    setActive("");
  };
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const giveLink = (s: StaffRow) =>
    run(async () => setLink({ name: nameOf(s), link: await apiStaff.resetPassword(s.id) }));
  const ask = (s: StaffRow, kind: "reset2fa" | "logout" | "deactivate") =>
    setConfirm({
      title: t(`staff.confirm.${kind}.title`),
      body: t(`staff.confirm.${kind}.body`, { name: nameOf(s) }),
      label: t(`staff.${kind}`),
      destructive: kind === "deactivate",
      run: async () => {
        if (kind === "reset2fa") await apiStaff.reset2fa(s.id);
        else if (kind === "logout") await apiStaff.logout(s.id);
        else await apiStaff.update(s.id, { is_active: false });
        toast.success(t(`staff.done.${kind}`));
        reload();
      },
    });
  const activate = (s: StaffRow) =>
    run(async () => {
      await apiStaff.update(s.id, { is_active: true });
      toast.success(t("staff.done.activate"));
      reload();
    });

  const actW = canAssign && isAdmin ? "12rem" : canAssign ? "10rem" : "2rem";

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("staff.title")}
        subtitle={t("staff.subtitle")}
        actions={
          isAdmin && (
            <Button onClick={() => setForm({ row: null })}>
              <UserPlus />
              {t("staff.add")}
            </Button>
          )
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <form
          className="relative w-full sm:w-60"
          onSubmit={(e) => {
            e.preventDefault();
            setSearch(q.trim());
          }}
        >
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            className="h-8 pl-8"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("staff.search")}
            aria-label={t("staff.search")}
          />
        </form>
        <SelectField
          size="sm"
          className="w-48"
          value={role || "ALL"}
          onValueChange={(v) => setRole(v === "ALL" ? "" : v)}
          options={[
            { value: "ALL", label: t("staff.allRoles") },
            ...STAFF_ROLES.map((r) => ({ value: r, label: t(`staff.role.${r}`) })),
          ]}
        />
        <SelectField
          size="sm"
          className="w-40"
          value={active || "ALL"}
          onValueChange={(v) => setActive(v === "ALL" ? "" : v)}
          options={[
            { value: "ALL", label: t("staff.anyStatus") },
            { value: "true", label: t("staff.activeOnly") },
            { value: "false", label: t("staff.inactive") },
          ]}
        />
        {filtered && (
          <Button size="sm" variant="ghost" className="h-8 text-muted-foreground" onClick={resetFilters}>
            <X />
            {t("staff.resetFilters")}
          </Button>
        )}
        <Button
          size="icon-sm"
          variant="ghost"
          className="ml-auto text-muted-foreground"
          aria-label={t("common.refresh")}
          title={t("common.refresh")}
          onClick={reload}
        >
          <RefreshCw />
        </Button>
      </div>

      {loading && !data ? (
        <SkeletonRows rows={5} />
      ) : error ? (
        <Alert variant="destructive">
          <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
            {error}
            <Button size="sm" variant="outline" onClick={reload}>
              {t("common.refresh")}
            </Button>
          </AlertDescription>
        </Alert>
      ) : !rows.length ? (
        <Empty
          icon={<Users />}
          title={filtered ? t("staff.emptyFiltered") : t("staff.empty")}
          description={filtered ? undefined : isAdmin ? t("staff.emptyHint") : undefined}
          action={
            filtered ? (
              <Button size="sm" variant="outline" onClick={resetFilters}>
                {t("staff.resetFilters")}
              </Button>
            ) : (
              isAdmin && (
                <Button size="sm" onClick={() => setForm({ row: null })}>
                  <UserPlus />
                  {t("staff.add")}
                </Button>
              )
            )
          }
        />
      ) : (
        <>
          <Register style={{ "--act": actW } as CSSProperties}>
            <div
              className={cn(
                "hidden gap-3 border-b bg-muted/40 px-4 py-2 text-xs font-medium text-muted-foreground lg:grid",
                GRID,
              )}
            >
              <span>{t("staff.col.person")}</span>
              <span>{t("staff.col.role")}</span>
              <span>{t("staff.col.lastLogin")}</span>
              <span className="text-right">{t("staff.col.open")}</span>
              <span className="text-right">{t("staff.col.overdue")}</span>
              <span className="text-right">{t("staff.col.closed")}</span>
              <span className="text-right">{t("staff.col.documents")}</span>
              <span className="text-right">{t("staff.col.outcomes")}</span>
              <span className="sr-only">{t("staff.actions")}</span>
            </div>
            {rows.map((s, i) => {
              const self = s.id === me?.id;
              const w = s.workload;
              return (
                <RegisterRow
                  key={s.id}
                  index={i}
                  className={cn("flex flex-col gap-2 lg:grid lg:items-center lg:gap-3", GRID)}
                >
                  <div className="min-w-0">
                    <p className={cn("truncate font-medium", !s.is_active && "text-muted-foreground")}>
                      {nameOf(s)}
                    </p>
                    <p className="truncate text-xs text-muted-foreground">
                      {[s.username, s.corporate_email].filter((v) => v && v !== nameOf(s)).join(" · ")}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-1">
                    <Badge>{t(`staff.role.${s.role}`)}</Badge>
                    {!s.is_active ? (
                      <Badge variant="outline">{t("staff.inactive")}</Badge>
                    ) : (
                      !s.totp_enabled && <Badge variant="warning">{t("staff.no2fa")}</Badge>
                    )}
                  </div>
                  <p className="text-xs tabular-nums text-muted-foreground">
                    <span className="lg:hidden">{t("staff.col.lastLogin")}: </span>
                    {s.last_login_at ? fmtDateTime(s.last_login_at) : t("staff.never")}
                  </p>
                  {/* Mobilda yorliq + son bir qatorda; `lg` da o'ram yo'qoladi va
                      har son o'z ustuniga tushadi. */}
                  <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs lg:contents">
                    <Num label={t("staff.col.open")} n={w.open_assigned} />
                    <Num label={t("staff.col.overdue")} n={w.overdue} signal />
                    <Num label={t("staff.col.closed")} n={w.closed_30d} />
                    <Num label={t("staff.col.documents")} n={w.documents_reviewed_30d} />
                    <Num label={t("staff.col.outcomes")} n={w.outcomes_30d} />
                  </div>
                  <div className="flex items-center justify-end gap-1">
                    {canAssign && w.open_assigned > 0 && (
                      <Button size="sm" variant="outline" disabled={busy} onClick={() => setMoveFrom(s)}>
                        <ArrowRightLeft />
                        {t("staff.reassign")}
                      </Button>
                    )}
                    {isAdmin && (
                      <DropdownMenu>
                        <DropdownMenuTrigger asChild>
                          <Button
                            size="icon-sm"
                            variant="ghost"
                            disabled={busy}
                            aria-label={`${t("staff.actions")}: ${nameOf(s)}`}
                          >
                            <MoreHorizontal />
                          </Button>
                        </DropdownMenuTrigger>
                        <DropdownMenuContent align="end" className="w-60">
                          <DropdownMenuItem onSelect={() => setForm({ row: s })}>
                            <Pencil />
                            {t("staff.edit")}
                          </DropdownMenuItem>
                          {s.is_active && (
                            <DropdownMenuItem onSelect={() => giveLink(s)}>
                              <KeyRound />
                              {t("staff.resetPassword")}
                            </DropdownMenuItem>
                          )}
                          {s.totp_enabled && (
                            <DropdownMenuItem onSelect={() => ask(s, "reset2fa")}>
                              <ShieldOff />
                              {t("staff.reset2fa")}
                            </DropdownMenuItem>
                          )}
                          {s.is_active && (
                            <DropdownMenuItem onSelect={() => ask(s, "logout")}>
                              <LogOut />
                              {t("staff.logout")}
                            </DropdownMenuItem>
                          )}
                          {/* O'zini o'chira olmaydi — server ham 409 beradi. */}
                          {!self && <DropdownMenuSeparator />}
                          {!self &&
                            (s.is_active ? (
                              <DropdownMenuItem
                                className="text-destructive focus:text-destructive"
                                onSelect={() => ask(s, "deactivate")}
                              >
                                <UserX />
                                {t("staff.deactivate")}
                              </DropdownMenuItem>
                            ) : (
                              <DropdownMenuItem onSelect={() => activate(s)}>
                                <UserCheck />
                                {t("staff.activate")}
                              </DropdownMenuItem>
                            ))}
                        </DropdownMenuContent>
                      </DropdownMenu>
                    )}
                  </div>
                </RegisterRow>
              );
            })}
          </Register>
          <p className="max-w-[68ch] text-xs text-muted-foreground">{t("staff.workloadRule")}</p>
        </>
      )}

      {/* Yaratish / tahrirlash */}
      <Dialog open={form !== null} onOpenChange={(v) => !v && setForm(null)}>
        <DialogContent className="max-w-md">
          {form && (
            <StaffForm
              row={form.row}
              self={form.row?.id === me?.id}
              onSaved={(created) => {
                setForm(null);
                if (created) setLink(created);
                else toast.success(t("staff.saved"));
                reload();
              }}
            />
          )}
        </DialogContent>
      </Dialog>

      {/* Havola — bir marta ko'rsatiladi */}
      <Dialog open={link !== null} onOpenChange={(v) => !v && setLink(null)}>
        <DialogContent className="max-w-lg">{link && <LinkView name={link.name} link={link.link} />}</DialogContent>
      </Dialog>

      {/* Tasdiqlash */}
      <Dialog open={confirm !== null} onOpenChange={(v) => !v && setConfirm(null)}>
        <DialogContent className="max-w-md">
          {confirm && (
            <>
              <DialogHeader>
                <DialogTitle>{confirm.title}</DialogTitle>
                <DialogDescription>{confirm.body}</DialogDescription>
              </DialogHeader>
              <DialogFooter>
                <DialogClose asChild>
                  <Button variant="outline">{t("common.cancel")}</Button>
                </DialogClose>
                <Button
                  variant={confirm.destructive ? "destructive" : "default"}
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await confirm.run();
                      setConfirm(null);
                    })
                  }
                >
                  {confirm.label}
                </Button>
              </DialogFooter>
            </>
          )}
        </DialogContent>
      </Dialog>

      {/* Ishni o'tkazish (rahbar) */}
      <Dialog open={moveFrom !== null} onOpenChange={(v) => !v && setMoveFrom(null)}>
        <DialogContent className="max-w-md">
          {moveFrom && (
            <ReassignForm
              from={moveFrom}
              onDone={(n) => {
                setMoveFrom(null);
                toast.success(t("staff.moved", { n }));
                reload();
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

/** Ish yuklamasi soni. Muddati o'tgan ish — "hozir amal qiling", faqat > 0 bo'lsa signal. */
function Num({ label, n, signal }: { label: string; n: number; signal?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1 lg:justify-end">
      <span className="text-muted-foreground lg:hidden">{label}</span>
      {signal && n > 0 ? (
        <Badge variant="signal" className="tabular-nums">
          {n}
        </Badge>
      ) : (
        <span className={cn("text-sm tabular-nums", n === 0 && "text-muted-foreground")}>{n}</span>
      )}
    </span>
  );
}

function StaffForm({
  row,
  self,
  onSaved,
}: {
  row: StaffRow | null;
  self: boolean;
  onSaved: (created: { name: string; link: SetupLink } | null) => void;
}) {
  const { t } = useTranslation();
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState(row?.full_name ?? "");
  const [email, setEmail] = useState(row?.corporate_email ?? "");
  const [role, setRole] = useState<StaffRole>(row?.role ?? "PLACEMENT_OFFICER");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      const body = { full_name: fullName.trim(), corporate_email: email.trim() || null, role };
      if (row) {
        // O'z roli yuborilmaydi — o'zgarmagan bo'lsa ham server uni tekshirmasin.
        await apiStaff.update(row.id, self ? { full_name: body.full_name, corporate_email: body.corporate_email } : body);
        onSaved(null);
      } else {
        const r = await apiStaff.create({ ...body, username: username.trim() });
        onSaved({ name: r.user.full_name ?? r.user.username ?? "", link: r });
      }
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <DialogHeader>
        <DialogTitle>{row ? t("staff.form.editTitle") : t("staff.form.addTitle")}</DialogTitle>
        {!row && <DialogDescription>{t("staff.form.addHint")}</DialogDescription>}
      </DialogHeader>
      {!row && (
        <div>
          <Label htmlFor="sf-username">{t("staff.form.username")}</Label>
          <Input
            id="sf-username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="off"
            autoFocus
          />
          <p className="mt-1 text-[11px] text-muted-foreground">{t("staff.form.usernameHint")}</p>
        </div>
      )}
      <div>
        <Label htmlFor="sf-name">{t("staff.form.fullName")}</Label>
        <Input id="sf-name" value={fullName} onChange={(e) => setFullName(e.target.value)} autoComplete="off" />
      </div>
      <div>
        <Label htmlFor="sf-email">{t("staff.form.email")}</Label>
        <Input
          id="sf-email"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder="ism.familiya@turin.uz"
          autoComplete="off"
        />
      </div>
      <div>
        <Label>{t("staff.form.role")}</Label>
        <SelectField
          value={role}
          disabled={self}
          onValueChange={(v) => setRole(v as StaffRole)}
          options={STAFF_ROLES.map((r) => ({ value: r, label: t(`staff.role.${r}`) }))}
        />
        {self && <p className="mt-1 text-[11px] text-muted-foreground">{t("staff.form.selfRole")}</p>}
      </div>
      {err && (
        <Alert variant="destructive">
          <AlertDescription>{err}</AlertDescription>
        </Alert>
      )}
      <DialogFooter>
        <DialogClose asChild>
          <Button type="button" variant="outline">
            {t("common.cancel")}
          </Button>
        </DialogClose>
        <Button type="submit" disabled={busy || !fullName.trim() || (!row && !username.trim())}>
          {row ? t("common.save") : t("staff.form.create")}
        </Button>
      </DialogFooter>
    </form>
  );
}

function LinkView({ name, link }: { name: string; link: SetupLink }) {
  const { t } = useTranslation();
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link.setup_link);
      toast.success(t("staff.link.copied"));
    } catch {
      // Clipboard API faqat HTTPS/localhost'da — qo'lda nusxalash uchun matnni belgilaymiz.
      (document.getElementById("setup-link") as HTMLInputElement | null)?.select();
    }
  };
  return (
    <>
      <DialogHeader>
        <DialogTitle>{t("staff.link.title")}</DialogTitle>
        <DialogDescription>
          {t("staff.link.body", { name, until: fmtDateTime(link.expires_at) })}
        </DialogDescription>
      </DialogHeader>
      <div className="flex gap-2">
        <Input
          id="setup-link"
          readOnly
          value={link.setup_link}
          className="font-mono text-xs"
          onFocus={(e) => e.currentTarget.select()}
          aria-label={t("staff.link.title")}
        />
        <Button type="button" onClick={copy}>
          <Copy />
          {t("staff.link.copy")}
        </Button>
      </div>
      <Alert variant="warning">
        <AlertDescription>{t("staff.link.once")}</AlertDescription>
      </Alert>
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="outline">{t("common.close")}</Button>
        </DialogClose>
      </DialogFooter>
    </>
  );
}

function ReassignForm({ from, onDone }: { from: StaffRow; onDone: (moved: number) => void }) {
  const { t } = useTranslation();
  // Qabul qiluvchi — faol koordinator. Rol bu yerda faqat TAKLIF ro'yxati
  // uchun: haqiqiy qoida (`REQUEST_REVIEW`) serverda, mos kelmasa 422.
  const { data, loading } = useApi(
    () => apiStaff.list({ role: "PLACEMENT_OFFICER", active: "true" }),
    [from.id],
  );
  const options = (data ?? []).filter((s) => s.id !== from.id);
  const [to, setTo] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setErr("");
    try {
      onDone((await apiStaff.reassign(from.id, to)).moved);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-4">
      <DialogHeader>
        <DialogTitle>{t("staff.move.title")}</DialogTitle>
        <DialogDescription>
          {t("staff.move.body", { name: nameOf(from), n: from.workload.open_assigned })}
        </DialogDescription>
      </DialogHeader>
      {loading ? (
        <SkeletonRows rows={1} />
      ) : options.length ? (
        <div>
          <Label>{t("staff.move.to")}</Label>
          <SelectField
            value={to}
            onValueChange={setTo}
            placeholder={t("staff.move.pick")}
            options={options.map((s) => ({
              value: s.id,
              label: `${nameOf(s)} · ${t("staff.col.open").toLowerCase()} ${s.workload.open_assigned}`,
            }))}
          />
        </div>
      ) : (
        <Alert variant="warning">
          <AlertDescription>{t("staff.move.none")}</AlertDescription>
        </Alert>
      )}
      {err && (
        <Alert variant="destructive">
          <AlertDescription>{err}</AlertDescription>
        </Alert>
      )}
      <DialogFooter>
        <DialogClose asChild>
          <Button variant="outline">{t("common.cancel")}</Button>
        </DialogClose>
        <Button disabled={busy || !to} onClick={submit}>
          {t("staff.move.submit")}
        </Button>
      </DialogFooter>
    </div>
  );
}
