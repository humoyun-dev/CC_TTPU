import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { RefreshCw } from "lucide-react";
import { api, catalogLabel } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { SelectField } from "@/components/ui/select";
import { SkeletonRows } from "@/components/ui/skeleton";
import { Badge, Card, CardContent } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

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
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("students.name")}</TableHead>
                  <TableHead>{t("students.id")}</TableHead>
                  <TableHead>{t("students.program")}</TableHead>
                  <TableHead>{t("students.region")}</TableHead>
                  <TableHead>{t("students.phone")}</TableHead>
                  <TableHead>{t("students.employment")}</TableHead>
                  <TableHead>{t("students.verification")}</TableHead>
                  <TableHead>{t("students.registered")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.map((s) => (
                  <TableRow key={s.student_id}>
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
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
