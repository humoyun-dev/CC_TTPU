import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  catalogLabel,
  INTERACTION_KINDS,
  PARTNERSHIP_STATUSES,
  type Company,
  type CompanyBody,
  type CompanyInteractionBody,
  errorText,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { InlineEdit } from "@/components/InlineEdit";
import { Button } from "@/components/ui/button";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Checkbox } from "@/components/ui/checkbox";
import { Input, Label, Textarea } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";

/* Radix `Select` bo'sh satrni qiymat deb qabul qilmaydi. */
const NONE = "__none__";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { fmtDate, fmtDateTime } from "@/lib/utils";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { ListCapNote } from "@/components/ui/empty";

/** Kvota maydonlari: bitta ro'yxatdan chiziladi (amaliyot va ish uchun alohida). */
const QUOTAS = [
  { field: "practice_quota", label: "companies.practiceQuota" },
  { field: "job_quota", label: "companies.jobQuota" },
] as const;

const empty: CompanyBody = {
  name: "",
  partnership_status: "PROSPECT",
  stir: "",
  practice_quota: 0,
  job_quota: 0,
};

/**
 * Korxonalar reestri — FAQAT xodim ekrani (reja §7).
 *
 * `internal_notes` shu yerda ko'rinadi: backend uni korxonaning o'z
 * ko'rinishiga (Bosqich 6, maxsus havola) umuman qo'ymaydi — alohida sxema.
 */
export function Companies() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const { data, loading, error, reload } = useApi(
    () => api.companies(q || undefined, showArchived),
    [q, showArchived],
  );
  const { data: industries } = useApi(() => api.industries(), []);
  const { data: regions } = useApi(() => api.regions(), []);

  const [form, setForm] = useState<CompanyBody>(empty);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<CompanyBody>) => setForm((p) => ({ ...p, ...patch }));

  const create = async () => {
    setBusy(true);
    setErr("");
    try {
      await api.createCompany(form);
      setForm(empty);
      reload();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("companies.newTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="grid grid-cols-2 gap-3">
          <div>
            <Label>{t("companies.name")}</Label>
            <Input value={form.name} onChange={(e) => set({ name: e.target.value })} />
          </div>
          <div>
            <Label>{t("companies.legalName")}</Label>
            <Input
              value={form.legal_name ?? ""}
              onChange={(e) => set({ legal_name: e.target.value })}
            />
          </div>
          <div>
            <Label>{t("companies.industry")}</Label>
            <SelectField
              value={form.industry_id ?? NONE}
              onValueChange={(v) => set({ industry_id: v === NONE ? null : v })}
              options={[
                { value: NONE, label: "—" },
                ...(industries ?? []).map((i) => ({ value: i.id, label: i.label })),
              ]}
            />
            {/* Katalog bo'sh bo'lsa aytamiz: jimgina bo'sh tanlov xodimni
                chalkashtirardi (soha ro'yxati hali to'ldirilmagan). */}
            {industries && !industries.length && (
              <p className="mt-1 text-xs text-muted-foreground">{t("companies.catalogEmpty")}</p>
            )}
          </div>
          <div>
            <Label>{t("companies.region")}</Label>
            <SelectField
              value={form.region_id ?? NONE}
              onValueChange={(v) => set({ region_id: v === NONE ? null : v })}
              options={[
                { value: NONE, label: "—" },
                ...(regions ?? []).map((r) => ({ value: r.id, label: r.label })),
              ]}
            />
          </div>
          <div>
            <Label>{t("companies.status")}</Label>
            <SelectField
              value={form.partnership_status}
              onValueChange={(v) => set({ partnership_status: v })}
              options={PARTNERSHIP_STATUSES.map((s) => ({
                value: s,
                label: t(`companies.status_${s}`),
              }))}
            />
          </div>
          <div>
            <Label>{t("companies.website")}</Label>
            <Input
              value={form.website ?? ""}
              onChange={(e) => set({ website: e.target.value })}
            />
          </div>
          <div>
            <Label>{t("companies.stir")}</Label>
            <Input
              inputMode="numeric"
              maxLength={9}
              placeholder="123456789"
              value={form.stir ?? ""}
              onChange={(e) => set({ stir: e.target.value.replace(/\D/g, "") })}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <Label>{t("companies.practiceQuota")}</Label>
              <Input
                type="number"
                min={0}
                max={10000}
                value={String(form.practice_quota ?? 0)}
                onChange={(e) => set({ practice_quota: Number(e.target.value) })}
              />
            </div>
            <div>
              <Label>{t("companies.jobQuota")}</Label>
              <Input
                type="number"
                min={0}
                max={10000}
                value={String(form.job_quota ?? 0)}
                onChange={(e) => set({ job_quota: Number(e.target.value) })}
              />
            </div>
          </div>
          <div className="col-span-2">
            <Label>{t("companies.internal")}</Label>
            <Textarea
              value={form.internal_notes ?? ""}
              onChange={(e) => set({ internal_notes: e.target.value })}
            />
            <p className="mt-1 text-xs text-muted-foreground">{t("companies.internalHint")}</p>
          </div>
          {err && <p className="col-span-2 text-xs text-destructive">{err}</p>}
          <Button
            className="col-span-2"
            onClick={create}
            disabled={busy || !form.name.trim()}
          >
            {t("companies.create")}
          </Button>
        </CardContent>
      </Card>

      <Card>
        <CardContent className="flex items-end gap-3 pt-6">
          <div className="flex-1">
            <Label>{t("companies.search")}</Label>
            <Input value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
          <label className="flex items-center gap-2 pb-2 text-sm text-foreground">
<Checkbox checked={showArchived} onCheckedChange={(v) => setShowArchived(v === true)} />
            {t("companies.showArchived")}
          </label>
        </CardContent>
      </Card>

      {loading && <SkeletonRows rows={4} />}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <ListCapNote count={data?.length} />
      {!loading && !error && !data?.length && <p className="text-sm text-muted-foreground">{t("companies.empty")}</p>}

      {data?.map((c) => (
        <CompanyCard key={c.id} company={c} onChange={reload} />
      ))}
    </div>
  );
}

function CompanyCard({ company, onChange }: { company: Company; onChange: () => void }) {
  const { t, i18n } = useTranslation();
  const [err, setErr] = useState("");
  const [contact, setContact] = useState({ full_name: "", position: "", phone: "", email: "" });
  const [adding, setAdding] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  // Amal kutilayotganda tugmalar o'chadi — ikki marta bosish ikki kontakt
  // yaratardi (A15).
  const [pending, setPending] = useState(false);

  const act = (fn: () => Promise<unknown>) => async () => {
    setErr("");
    setPending(true);
    try {
      await fn();
      onChange();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setPending(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {company.name}
          <span className="font-normal text-muted-foreground">
            {catalogLabel(company.industry, i18n.language)}
            {company.region ? ` · ${catalogLabel(company.region, i18n.language)}` : ""}
          </span>
          <Badge className="ml-auto">{t(`companies.status_${company.partnership_status}`)}</Badge>
          {company.archived_at && <Badge>{t("companies.archived")}</Badge>}
        </CardTitle>
        {/* Yuridik nom formada so'raladi va bazada saqlanadi, lekin hech
            qayerda chizilmasdi — xodim kiritgan ma'lumotni qayta
            ko'rmasdi (brauzer sinovida aniqlandi). */}
        {company.legal_name && (
          <p className="text-xs text-muted-foreground">{company.legal_name}</p>
        )}
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        {company.website && <p className="text-muted-foreground">{company.website}</p>}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted-foreground">
          <span>
            {t("companies.stir")}: <span className="tabular-nums text-foreground">{company.stir ?? "—"}</span>
          </span>
          {QUOTAS.map((q) => (
            <span key={q.field} className="inline-flex items-center gap-1.5">
              {t(q.label)}:{" "}
              <InlineEdit
                label={t(q.label)}
                value={String(company[q.field])}
                kind={{ type: "number" }}
                display={<span className="tabular-nums text-foreground">{company[q.field]}</span>}
                onSave={async (v) => {
                  await api.updateCompany(company.id, { [q.field]: Number(v) });
                  onChange();
                }}
              />
            </span>
          ))}
        </div>
        {company.internal_notes && (
          <p className="rounded bg-muted p-2 text-xs text-muted-foreground">
            🔒 {company.internal_notes}
          </p>
        )}

        <div className="space-y-1">
          {company.contacts.map((ct) => (
            <div key={ct.id} className="flex items-center gap-2 text-xs">
              <span className="font-medium text-foreground">{ct.full_name}</span>
              <span className="text-muted-foreground">
                {ct.position} {ct.phone} {ct.email}
              </span>
              {ct.is_primary && <Badge>{t("companies.primary")}</Badge>}
              <button
                type="button"
                className="ml-auto text-muted-foreground hover:text-destructive"
                onClick={act(() => api.deleteContact(company.id, ct.id))}
              >
                ×
              </button>
            </div>
          ))}
        </div>

        {adding ? (
          <div className="grid grid-cols-4 gap-2">
            <Input
              placeholder={t("companies.contactName")}
              value={contact.full_name}
              onChange={(e) => setContact({ ...contact, full_name: e.target.value })}
            />
            <Input
              placeholder={t("companies.contactPosition")}
              value={contact.position}
              onChange={(e) => setContact({ ...contact, position: e.target.value })}
            />
            <Input
              placeholder={t("companies.contactPhone")}
              value={contact.phone}
              onChange={(e) => setContact({ ...contact, phone: e.target.value })}
            />
            <Button
              size="sm"
              disabled={pending || !contact.full_name.trim()}
              onClick={act(async () => {
                await api.addContact(company.id, { ...contact, is_primary: !company.contacts.length });
                setContact({ full_name: "", position: "", phone: "", email: "" });
                setAdding(false);
              })}
            >
              {t("companies.addContact")}
            </Button>
          </div>
        ) : (
          <Button size="sm" variant="outline" onClick={() => setAdding(true)}>
            + {t("companies.addContact")}
          </Button>
        )}

        {/* Tarix FAQAT ochilganda yuklanadi: ro'yxatdagi har korxona uchun
            alohida so'rov yuborish sahifani sekinlashtirardi. */}
        <Button size="sm" variant="ghost" onClick={() => setHistoryOpen((v) => !v)}>
          {historyOpen ? "▾" : "▸"} {t("companies.history")}
        </Button>
        {historyOpen && <InteractionHistory company={company} />}

        {err && <p className="text-xs text-destructive">{err}</p>}
        <div className="flex gap-2 pt-1">
          {company.archived_at ? (
            <Button size="sm" variant="outline" disabled={pending} onClick={act(() => api.restoreCompany(company.id))}>
              {t("companies.restore")}
            </Button>
          ) : (
            /* O'CHIRISH tugmasi YO'Q: korxonaga tarixiy nomzodliklar havola
               qiladi, DB'da RESTRICT. Faol vakansiyasi bo'lsa server 409 beradi. */
            <Button size="sm" variant="outline" disabled={pending} onClick={act(() => api.archiveCompany(company.id))}>
              {t("companies.archive")}
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}

const emptyInteraction: CompanyInteractionBody = { kind: "CALL", summary: "" };

/**
 * Korxona bilan aloqa tarixi (reja 2-bosqich, migratsiya 0018).
 *
 * Tahrirlash va o'chirish YO'Q — tarix. Muddatli "keyingi qadam" mas'ul
 * xodimning ish joyida chiqadi va shu yerda "bajarildi" deb yopiladi.
 */
function InteractionHistory({ company }: { company: Company }) {
  const { t } = useTranslation();
  const { data, loading, reload } = useApi(() => api.interactions(company.id), [company.id]);
  const [form, setForm] = useState<CompanyInteractionBody>(emptyInteraction);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<CompanyInteractionBody>) => setForm((p) => ({ ...p, ...patch }));

  const run = (fn: () => Promise<unknown>, reset = false) => async () => {
    setBusy(true);
    setErr("");
    try {
      await fn();
      if (reset) setForm(emptyInteraction);
      reload();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const fmt = (iso: string) => fmtDateTime(iso);

  return (
    <div className="space-y-3 rounded-md border p-3">
      <div className="grid grid-cols-4 gap-2">
        <SelectField
          value={form.kind}
          onValueChange={(v) => set({ kind: v })}
          options={INTERACTION_KINDS.map((k) => ({ value: k, label: t(`companies.kind_${k}`) }))}
        />
        <SelectField
          value={form.contact_id ?? NONE}
          onValueChange={(v) => set({ contact_id: v === NONE ? null : v })}
          options={[
            { value: NONE, label: `${t("companies.withContact")}: —` },
            ...company.contacts.map((c) => ({ value: c.id, label: c.full_name })),
          ]}
        />
        <Input
          className="col-span-2"
          placeholder={t("companies.nextStep")}
          value={form.next_step ?? ""}
          onChange={(e) => set({ next_step: e.target.value || null })}
        />
        <Textarea
          className="col-span-3"
          placeholder={t("companies.summary")}
          value={form.summary}
          onChange={(e) => set({ summary: e.target.value })}
        />
        <div>
          <Label className="text-xs">{t("companies.nextStepDue")}</Label>
          {/* Muddat faqat keyingi qadam bilan — server ham shuni talab qiladi. */}
          <Input
            type="date"
            disabled={!form.next_step?.trim()}
            value={form.next_step_due ?? ""}
            onChange={(e) => set({ next_step_due: e.target.value || null })}
          />
        </div>
      </div>
      <Button
        size="sm"
        disabled={busy || !form.summary.trim()}
        onClick={run(
          () =>
            api.addInteraction(company.id, {
              ...form,
              next_step_due: form.next_step?.trim() ? form.next_step_due : null,
            }),
          true,
        )}
      >
        {t("companies.logContact")}
      </Button>
      <p className="text-xs text-muted-foreground">{t("companies.historyHint")}</p>
      {err && <p className="text-xs text-destructive">{err}</p>}

      {loading && <SkeletonRows rows={2} />}
      {!loading && !data?.length && (
        <p className="text-xs text-muted-foreground">{t("companies.historyEmpty")}</p>
      )}
      <div className="divide-y">
        {data?.map((it) => (
          <div key={it.id} className="space-y-1 py-2 text-xs">
            <div className="flex items-center gap-2">
              <Badge>{t(`companies.kind_${it.kind}`)}</Badge>
              <span className="text-muted-foreground">{fmt(it.occurred_at)}</span>
              {it.contact_name && <span className="text-foreground">· {it.contact_name}</span>}
              {it.author && <span className="ml-auto text-muted-foreground">{it.author}</span>}
            </div>
            <p className="whitespace-pre-wrap text-foreground">{it.summary}</p>
            {it.next_step && (
              <div className="flex items-center gap-2">
                <span className={it.next_step_done_at ? "text-muted-foreground line-through" : "text-primary"}>
                  → {it.next_step}
                  {it.next_step_due ? ` (${fmtDate(it.next_step_due)})` : ""}
                </span>
                {!it.next_step_done_at && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="ml-auto h-6 px-2 text-xs"
                    disabled={busy}
                    onClick={run(() => api.completeInteractionStep(company.id, it.id))}
                  >
                    {t("companies.stepDone")}
                  </Button>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
