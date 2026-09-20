import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { api, type WorkbenchItem } from "@/lib/api";
import { useApi } from "@/lib/useApi";
import { PageHeader } from "@/components/AppShell";
import { Badge, Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

/**
 * Koordinator ish joyi (reja 2-bosqich) — "bugungi ish" BITTA ekranda.
 *
 * Ilgari koordinator o'z ishini to'rt-besh sahifadan yig'ib olardi
 * (arizalar, kuzatuv, hujjat tekshiruvi, nomzodlar) va "bugun nima
 * qilishim kerak?" degan savolga hech biri javob bermasdi.
 *
 * Har blokda `keyingi_qadam` ko'rinadi — reja qabul mezoni "har nomzod va
 * vakansiyaning keyingi qadami aniq" deb talab qiladi. Ro'yxatlar QISQA
 * (server 10 tadan beradi): bu ish joyi, arxiv emas — to'liq ro'yxatga
 * havola har blokda bor.
 */
function Block({
  title,
  count,
  href,
  hint,
  children,
}: {
  title: string;
  count: number;
  href: string;
  hint?: string;
  children?: React.ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {title}
          {/* Nol ham KO'RSATILADI: "ish yo'q" — bu ham javob. Blokni
              yashirsak koordinator uni tekshirdimmi yo'qmi bilmay qolardi. */}
          <Badge className="ml-auto">{count}</Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2 text-sm">
        {hint && <p className="text-muted">{hint}</p>}
        {children}
        <Link to={href}>
          <Button size="sm" variant="outline">
            {t("workbench.open")}
          </Button>
        </Link>
      </CardContent>
    </Card>
  );
}

function Item({ it, lines }: { it: WorkbenchItem; lines: string[] }) {
  return (
    <div className="rounded-lg border border-line p-2">
      <div className="flex items-center gap-2">
        <span className="font-medium text-ink">{lines[0]}</span>
        {it.kechikkan && <Badge className="ml-auto bg-red-100 text-red-700">!</Badge>}
      </div>
      {lines[1] && <p className="text-xs text-muted">{lines[1]}</p>}
      {/* Aynan shu element bo'yicha nima qilish kerak. */}
      <p className="mt-1 text-xs text-brand-700">→ {it.keyingi_qadam}</p>
    </div>
  );
}

export function Workbench() {
  const { t } = useTranslation();
  const { data, loading, reload } = useApi(() => api.workbench(), []);

  return (
    <div className="space-y-4">
      <PageHeader title={t("workbench.title")} />

      {loading && <p className="text-sm text-muted">{t("common.loading")}</p>}

      {data && (
        <>
          <Card>
            <CardContent className="flex items-center gap-3 pt-6">
              <span className="text-3xl font-semibold text-ink">{data.e_tibor}</span>
              <div>
                <p className="text-sm font-medium text-ink">
                  {data.e_tibor === 0 ? t("workbench.allClear") : t("workbench.needsAttention")}
                </p>
                <p className="text-xs text-muted">{t("workbench.subtitle")}</p>
              </div>
              <Button size="sm" variant="outline" className="ml-auto" onClick={reload}>
                {t("common.refresh")}
              </Button>
            </CardContent>
          </Card>

          <div className="grid gap-4 md:grid-cols-2">
            <Block
              title={t("workbench.myRequests")}
              count={data.arizalarim.jami}
              href="/requests"
              hint={
                data.arizalarim.kechikkan > 0
                  ? t("workbench.overdue", { n: data.arizalarim.kechikkan })
                  : undefined
              }
            >
              {data.arizalarim.elementlar.map((it) => (
                <Item
                  key={it.id}
                  it={it}
                  lines={[it.talaba ?? "—", `${it.tur} · ${it.holat}`]}
                />
              ))}
            </Block>

            <Block
              title={t("workbench.unassigned")}
              count={data.egasiz_navbat.jami}
              href="/requests"
              hint={data.egasiz_navbat.keyingi_qadam}
            />

            <Block
              title={t("workbench.followups")}
              count={data.kuzatuv.jami}
              href="/followups"
            >
              {data.kuzatuv.elementlar.map((it) => (
                <Item key={it.id} it={it} lines={[it.bosqich ?? "—", ""]} />
              ))}
            </Block>

            <Block
              title={t("workbench.documents")}
              count={data.hujjatlar.jami}
              href="/review"
              hint={data.hujjatlar.keyingi_qadam}
            />

            <Block
              title={t("workbench.awaitingEmployer")}
              count={data.korxona_javobi_kutilmoqda.jami}
              href="/lists"
              hint={t("workbench.silence", {
                n: data.korxona_javobi_kutilmoqda.kunlar,
              })}
            >
              {data.korxona_javobi_kutilmoqda.elementlar.map((it) => (
                <Item
                  key={it.id}
                  it={it}
                  lines={[it.talaba ?? "—", `${it.vakansiya ?? "—"} · ${it.korxona ?? "—"}`]}
                />
              ))}
            </Block>
          </div>
        </>
      )}
    </div>
  );
}
