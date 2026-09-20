import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  api,
  ApiError,
  catalogLabel,
  PARTNERSHIP_STATUSES,
  type Company,
  type CompanyBody,
} from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const empty: CompanyBody = {
  name: "",
  partnership_status: "PROSPECT",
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
  const { data, loading, reload } = useApi(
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
      setErr(e instanceof ApiError ? e.message : "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <PageHeader title={t("companies.title")} />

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
            <Select
              value={form.industry_id ?? ""}
              onChange={(e) => set({ industry_id: e.target.value || null })}
            >
              <option value="">—</option>
              {industries?.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.label}
                </option>
              ))}
            </Select>
            {/* Katalog bo'sh bo'lsa aytamiz: jimgina bo'sh tanlov xodimni
                chalkashtirardi (soha ro'yxati hali to'ldirilmagan). */}
            {industries && !industries.length && (
              <p className="mt-1 text-xs text-muted">{t("companies.catalogEmpty")}</p>
            )}
          </div>
          <div>
            <Label>{t("companies.region")}</Label>
            <Select
              value={form.region_id ?? ""}
              onChange={(e) => set({ region_id: e.target.value || null })}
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
            <Label>{t("companies.status")}</Label>
            <Select
              value={form.partnership_status}
              onChange={(e) => set({ partnership_status: e.target.value })}
            >
              {PARTNERSHIP_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {t(`companies.status_${s}`)}
                </option>
              ))}
            </Select>
          </div>
          <div>
            <Label>{t("companies.website")}</Label>
            <Input
              value={form.website ?? ""}
              onChange={(e) => set({ website: e.target.value })}
            />
          </div>
          <div className="col-span-2">
            <Label>{t("companies.internal")}</Label>
            <Textarea
              value={form.internal_notes ?? ""}
              onChange={(e) => set({ internal_notes: e.target.value })}
            />
            <p className="mt-1 text-xs text-muted">{t("companies.internalHint")}</p>
          </div>
          {err && <p className="col-span-2 text-xs text-danger">{err}</p>}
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
          <label className="flex items-center gap-2 pb-2 text-sm text-ink">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => setShowArchived(e.target.checked)}
            />
            {t("companies.showArchived")}
          </label>
        </CardContent>
      </Card>

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}
      {!loading && !data?.length && <p className="text-sm text-muted">{t("companies.empty")}</p>}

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

  const act = (fn: () => Promise<unknown>) => async () => {
    setErr("");
    try {
      await fn();
      onChange();
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "error");
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {company.name}
          <span className="font-normal text-muted">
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
          <p className="text-xs text-muted">{company.legal_name}</p>
        )}
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        {company.website && <p className="text-muted">{company.website}</p>}
        {company.internal_notes && (
          <p className="rounded bg-canvas p-2 text-xs text-muted">
            🔒 {company.internal_notes}
          </p>
        )}

        <div className="space-y-1">
          {company.contacts.map((ct) => (
            <div key={ct.id} className="flex items-center gap-2 text-xs">
              <span className="font-medium text-ink">{ct.full_name}</span>
              <span className="text-muted">
                {ct.position} {ct.phone} {ct.email}
              </span>
              {ct.is_primary && <Badge>{t("companies.primary")}</Badge>}
              <button
                type="button"
                className="ml-auto text-muted hover:text-danger"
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
              disabled={!contact.full_name.trim()}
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

        {err && <p className="text-xs text-danger">{err}</p>}
        <div className="flex gap-2 pt-1">
          {company.archived_at ? (
            <Button size="sm" variant="outline" onClick={act(() => api.restoreCompany(company.id))}>
              {t("companies.restore")}
            </Button>
          ) : (
            /* O'CHIRISH tugmasi YO'Q: korxonaga tarixiy nomzodliklar havola
               qiladi, DB'da RESTRICT. Faol vakansiyasi bo'lsa server 409 beradi. */
            <Button size="sm" variant="outline" onClick={act(() => api.archiveCompany(company.id))}>
              {t("companies.archive")}
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
