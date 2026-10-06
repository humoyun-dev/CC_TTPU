import { createContext, useContext, useId, useMemo, type ComponentProps } from "react";
import * as RechartsPrimitive from "recharts";
import { cn } from "@/lib/utils";

/**
 * Diagramma konteyneri (shadcn/ui `chart`, Recharts ustida).
 *
 * NEGA KONTEYNER KERAK: Recharts ranglarni JSX'ga qattiq yozishni talab
 * qiladi, ya'ni palitra ikki joyda yashaydi — CSS tokenlarida va
 * komponentlarda. Bu yerda konfiguratsiyadan CSS o'zgaruvchilari
 * yasaladi (`--color-<kalit>`), Recharts esa ularni ishlatadi. Natijada
 * diagramma ham `index.css` dagi yagona palitraga bo'ysunadi.
 */
export type ChartConfig = Record<
  string,
  { label?: string; color?: string; icon?: React.ComponentType }
>;

const ChartContext = createContext<{ config: ChartConfig } | null>(null);

function useChart() {
  const ctx = useContext(ChartContext);
  if (!ctx) throw new Error("useChart — <ChartContainer/> ichida ishlatilishi kerak");
  return ctx;
}

export function ChartContainer({
  id,
  className,
  children,
  config,
  ...props
}: ComponentProps<"div"> & {
  config: ChartConfig;
  children: ComponentProps<typeof RechartsPrimitive.ResponsiveContainer>["children"];
}) {
  const uniqueId = useId();
  const chartId = `chart-${id || uniqueId.replace(/:/g, "")}`;

  return (
    <ChartContext.Provider value={{ config }}>
      <div
        data-slot="chart"
        data-chart={chartId}
        className={cn(
          "flex aspect-video justify-center text-xs",
          // Recharts ichki elementlarining standart ranglari ilovaning
          // tokenlariga bo'ysunadi: to'r chiziqlari, o'qlar, nuqta.
          "[&_.recharts-cartesian-axis-tick_text]:fill-muted-foreground",
          "[&_.recharts-cartesian-grid_line[stroke='#ccc']]:stroke-border/60",
          "[&_.recharts-curve.recharts-tooltip-cursor]:stroke-border",
          "[&_.recharts-rectangle.recharts-tooltip-cursor]:fill-muted/60",
          "[&_.recharts-sector[stroke='#fff']]:stroke-transparent",
          "[&_.recharts-layer]:outline-hidden [&_.recharts-surface]:outline-hidden",
          className,
        )}
        {...props}
      >
        <ChartStyle id={chartId} config={config} />
        <RechartsPrimitive.ResponsiveContainer>{children}</RechartsPrimitive.ResponsiveContainer>
      </div>
    </ChartContext.Provider>
  );
}

function ChartStyle({ id, config }: { id: string; config: ChartConfig }) {
  const colored = Object.entries(config).filter(([, v]) => v.color);
  if (!colored.length) return null;
  return (
    <style
      dangerouslySetInnerHTML={{
        __html: `[data-chart=${id}] {\n${colored
          .map(([key, v]) => `  --color-${key}: ${v.color};`)
          .join("\n")}\n}`,
      }}
    />
  );
}

export const ChartTooltip = RechartsPrimitive.Tooltip;

export function ChartTooltipContent({
  active,
  payload,
  label,
  labelKey,
  hideLabel = false,
  className,
  formatter,
}: {
  active?: boolean;
  payload?: { name?: string; value?: number; dataKey?: string; payload?: Record<string, unknown> }[];
  label?: string;
  labelKey?: string;
  hideLabel?: boolean;
  className?: string;
  formatter?: (value: number, name: string) => React.ReactNode;
}) {
  const { config } = useChart();
  const title = useMemo(() => {
    if (hideLabel) return null;
    const row = payload?.[0]?.payload as Record<string, unknown> | undefined;
    if (labelKey && row && typeof row[labelKey] === "string") return row[labelKey] as string;
    return label;
  }, [hideLabel, label, labelKey, payload]);

  if (!active || !payload?.length) return null;

  return (
    <div
      className={cn(
        "grid min-w-36 items-start gap-1.5 rounded-lg border bg-popover px-2.5 py-1.5 text-xs shadow-md",
        className,
      )}
    >
      {title && <div className="font-medium">{title}</div>}
      <div className="grid gap-1.5">
        {payload.map((item, i) => {
          // Halqa (Pie): `dataKey` har bo'lakda bir xil ("value"), bo'lak
          // nomi esa `name` da — legenda kabi avval o'sha. Aks holda izohda
          // xom holat kodi (`IN_REVIEW`) chiqardi (A14).
          const key =
            item.name !== undefined && item.name in config
              ? item.name
              : (item.dataKey ?? item.name ?? String(i));
          const meta = config[key];
          return (
            <div key={key} className="flex w-full items-center gap-2">
              <span
                className="size-2.5 shrink-0 rounded-[2px]"
                style={{ background: `var(--color-${key})` }}
              />
              <span className="text-muted-foreground">{meta?.label ?? item.name}</span>
              <span className="ml-auto font-mono font-medium tabular-nums">
                {formatter && typeof item.value === "number"
                  ? formatter(item.value, key)
                  : item.value}
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export const ChartLegend = RechartsPrimitive.Legend;

export function ChartLegendContent({
  payload,
  className,
}: {
  payload?: { value?: string; dataKey?: string | number }[];
  className?: string;
}) {
  const { config } = useChart();
  if (!payload?.length) return null;
  return (
    <div className={cn("flex flex-wrap items-center justify-center gap-x-4 gap-y-1 pt-3", className)}>
      {payload.map((item) => {
        // Halqa (Pie) diagrammada `dataKey` HAR bo'lak uchun bir xil
        // ("value") — kalit takrorlanardi va yorliq o'rniga xom kod
        // (`IN_REVIEW`) chiqardi. Bo'lak nomi konfiguratsiyada bo'lsa, o'sha.
        const key =
          item.value !== undefined && item.value in config
            ? item.value
            : String(item.dataKey ?? item.value);
        return (
          <div key={key} className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <span
              className="size-2.5 shrink-0 rounded-[2px]"
              style={{ background: `var(--color-${key})` }}
            />
            {config[key]?.label ?? item.value}
          </div>
        );
      })}
    </div>
  );
}
