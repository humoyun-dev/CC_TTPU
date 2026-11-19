import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useTranslation } from "react-i18next";
import type { PracticeMapPoint, PracticeStatus } from "@/lib/apiPractice";

/** Holat rangi — jadvaldagi belgilar bilan bir xil ma'noda. */
const COLOR: Record<PracticeStatus, string> = {
  active: "#16a34a",
  completed: "#2563eb",
  failed: "#dc2626",
  needs_location: "#9ca3af",
};

// O'zbekiston markazi: nuqta bo'lmasa ham xarita bo'sh dengizni ko'rsatmasin.
const FALLBACK: L.LatLngTuple = [41.3111, 69.2797];

const hm = (min: number) => `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`;

/**
 * Amaliyot joylari — talabalar yuborgan ofis nuqtalari.
 *
 * Popup matni DOM orqali (textContent) yoziladi, `innerHTML` EMAS: kompaniya nomini talaba
 * o'zi kiritadi, shuning uchun u HTML sifatida talqin qilinmasligi kerak.
 */
export function PracticeMap({ points }: { points: PracticeMapPoint[] }) {
  const { t } = useTranslation();
  const host = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!host.current || map.current) return;
    const m = L.map(host.current, { scrollWheelZoom: true }).setView(FALLBACK, 11);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    return () => {
      m.remove();
      map.current = null;
      layer.current = null;
    };
  }, []);

  useEffect(() => {
    const m = map.current;
    const g = layer.current;
    if (!m || !g) return;
    g.clearLayers();
    const bounds: L.LatLngTuple[] = [];
    for (const p of points) {
      const at: L.LatLngTuple = [p.lat, p.lng];
      bounds.push(at);
      const dot = L.circleMarker(at, {
        radius: 8,
        color: "#ffffff",
        weight: 2,
        fillColor: COLOR[p.status],
        fillOpacity: 0.95,
      });
      const box = document.createElement("div");
      const line = (text: string, strong = false) => {
        const el = document.createElement(strong ? "strong" : "div");
        el.textContent = text;
        box.appendChild(el);
        if (strong) box.appendChild(document.createElement("br"));
      };
      line(p.student_name, true);
      line(`${p.student_id_number} · ${p.company_name}`);
      line(`${t(`practice.status.${p.status}`)} · ${hm(p.counted_minutes)} / ${hm(p.required_minutes)}`);
      line(t("practice.credits", { done: p.credits_earned, total: p.credits_total }));
      dot.bindPopup(box);
      dot.addTo(g);
    }
    if (bounds.length) m.fitBounds(L.latLngBounds(bounds), { padding: [32, 32], maxZoom: 16 });
    else m.setView(FALLBACK, 11);
  }, [points, t]);

  return (
    <div
      ref={host}
      className="h-[28rem] w-full overflow-hidden rounded-md border"
      role="region"
      aria-label={t("practice.map.title")}
    />
  );
}
