import type { ReactNode } from "react";

/**
 * AI javobi uchun MINIMAL Markdown renderi (hisobot §2).
 *
 * Gemini javobni Markdown bilan qaytaradi (`**qalin**`, `* ro'yxat`,
 * `### sarlavha`) va UI uni oddiy matn sifatida chizardi — talaba har
 * javobda yulduzchalarni ko'rardi.
 *
 * NEGA KUTUBXONA EMAS: `react-markdown` + `rehype-sanitize` ikki yangi
 * bog'liqlik, loyihada esa markdown umuman ishlatilmaydi. Bu yerda kerak
 * bo'lgan to'plam kichik va barqaror.
 *
 * NEGA XAVFSIZ: funksiya REACT ELEMENTLARINI quradi, HTML SATRINI emas.
 * `dangerouslySetInnerHTML` umuman ishlatilmaydi, ya'ni model javobi
 * qanday bo'lsa ham XSS yuzasi TUG'ILMAYDI. React matnni o'zi ekranlaydi.
 *
 * ponytail: qo'llab-quvvatlanadigan to'plam — qalin matn, `*`/`-` ro'yxat,
 * `#`–`###` sarlavha, bo'sh qatorli paragraf. Tanilmagan sintaksis O'Z
 * HOLIDA ko'rinadi (buzilmaydi, faqat chizilmaydi). Jadval, havola yoki
 * kod bloki kerak bo'lsa — o'sha paytda `react-markdown` ga o'tiladi.
 */

/** `**qalin**` -> <strong>. Boshqa inline sintaksis tegilmaydi. */
function inline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = [];
  // Juft `**` lar bo'yicha bo'lamiz: toq indeksdagi bo'lak — qalin.
  const parts = text.split(/\*\*(.+?)\*\*/g);
  parts.forEach((part, i) => {
    if (!part) return;
    out.push(
      i % 2 === 1 ? <strong key={`${keyBase}-b${i}`}>{part}</strong> : part,
    );
  });
  return out;
}

export function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let list: string[] = [];

  const flushList = (key: string) => {
    if (!list.length) return;
    blocks.push(
      <ul key={key} className="list-disc space-y-0.5 pl-5">
        {list.map((item, i) => (
          <li key={i}>{inline(item, `${key}-${i}`)}</li>
        ))}
      </ul>,
    );
    list = [];
  };

  text.split("\n").forEach((raw, i) => {
    const line = raw.trim();
    const key = `l${i}`;

    if (!line) {
      flushList(`${key}-ul`);
      return;
    }

    const bullet = line.match(/^[*-]\s+(.*)$/);
    if (bullet) {
      // Ichma-ich ro'yxat TEKISLANADI: chuqurlikni saqlash uchun daraxt
      // qurish kerak bo'lardi va javoblar bunga arzimaydi.
      list.push(bullet[1]);
      return;
    }

    flushList(`${key}-ul`);

    const heading = line.match(/^(#{1,3})\s+(.*)$/);
    if (heading) {
      blocks.push(
        <p key={key} className="pt-1 font-semibold">
          {inline(heading[2], key)}
        </p>,
      );
      return;
    }

    blocks.push(<p key={key}>{inline(line, key)}</p>);
  });

  flushList("tail-ul");
  return <div className="space-y-1.5">{blocks}</div>;
}
