import { useCallback, useEffect, useRef, useState } from "react";
import { errorText } from "./api";

/**
 * So'rov natijasi — FAQAT joriy `deps` ga tegishli bo'lsa qaytadi.
 *
 * Ilgari `deps` o'zgargan birinchi renderda ESKI ma'lumot yangi parametrlar
 * bilan birga qaytardi (yangi so'rov faqat effektda boshlanadi). Hisobotlarda
 * tab almashganda pilot ma'lumoti "arizalar" ko'rinishiga tushib, React
 * sahifani qulatdi (E2E sinovi, 2026-09-30). Endi natija o'z kaliti bilan
 * saqlanadi; kalit mos kelmasa — `data = null`, `loading = true`.
 * `reload()` (o'sha parametrlar) esa eski natijani yangisi kelguncha saqlaydi.
 */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const key = JSON.stringify(deps);
  const [state, setState] = useState<{ key: string; data: T | null; error: string }>({
    key: "",
    data: null,
    error: "",
  });
  const [loading, setLoading] = useState(true);
  // Har chaqiruv raqamlanadi: holatni FAQAT eng oxirgisi yozadi. Ilgari
  // eski (sekin) javob yangisidan keyin kelsa, `loading` ni o'chirib
  // ma'lumotni almashtirardi yoki yangi so'rov tugaganda `loading` qotib
  // qolardi (A2).
  const seq = useRef(0);

  const run = useCallback(async () => {
    const id = ++seq.current;
    setLoading(true);
    try {
      const data = await fn();
      if (id === seq.current) setState({ key, data, error: "" });
    } catch (e) {
      if (id === seq.current)
        setState((s) => ({ key, data: s.key === key ? s.data : null, error: errorText(e) }));
    } finally {
      if (id === seq.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  useEffect(() => {
    void run();
  }, [run]);

  const current = state.key === key;
  return {
    data: current ? state.data : null,
    error: current ? state.error : "",
    loading: loading || !current,
    reload: run,
  };
}
