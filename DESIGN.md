---
name: TTPU Talabalar bandligi
description: TTPU bandlik bo'limining talaba portali va xodim konsoli uchun yagona vizual tizim.
colors:
  primary: "#003576"
  primary-foreground: "#ffffff"
  brand-50: "#eef2f8"
  brand-100: "#d5e0ee"
  brand-200: "#a9bfdb"
  brand-700: "#002a5e"
  signal: "#c2500a"
  background: "#eef1f4"
  foreground: "#10202f"
  card: "#ffffff"
  secondary: "#e7ecf3"
  muted: "#f1f4f7"
  muted-foreground: "#5a6b80"
  border: "#d5dbe3"
  input: "#c9d1db"
  destructive: "#ab2318"
  warning: "#8a4b06"
  success: "#0f6b4f"
  sidebar: "#00152f"
  sidebar-accent: "#001f45"
  sidebar-foreground: "#c8d4e6"
typography:
  display:
    fontFamily: "IBM Plex Sans, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"
    fontSize: "34px"
    fontWeight: 600
    lineHeight: 1.25
    letterSpacing: "normal"
  numeral:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "30px"
    fontWeight: 600
    lineHeight: 1
    fontFeature: "tnum"
  title:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.556
    letterSpacing: "-0.012em"
  body:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.43
    fontFeature: "tnum"
  body-compact:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 500
    lineHeight: 1.4
  label:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.333
  micro:
    fontFamily: "IBM Plex Sans, system-ui, sans-serif"
    fontSize: "11px"
    fontWeight: 500
    lineHeight: 1.455
rounded:
  sm: "4px"
  md: "6px"
  lg: "8px"
  xl: "12px"
  full: "9999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  2xl: "32px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-foreground}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
    height: "36px"
  button-primary-hover:
    backgroundColor: "{colors.brand-700}"
  button-signal:
    backgroundColor: "{colors.signal}"
    textColor: "{colors.primary-foreground}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
    height: "36px"
  button-outline:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
    height: "36px"
  button-outline-hover:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.brand-700}"
  button-secondary:
    backgroundColor: "{colors.secondary}"
    textColor: "{colors.brand-700}"
    rounded: "{rounded.md}"
    padding: "8px 16px"
    height: "36px"
  button-secondary-hover:
    backgroundColor: "{colors.brand-100}"
  input:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.md}"
    padding: "4px 12px"
    height: "36px"
  card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.foreground}"
    rounded: "{rounded.lg}"
    padding: "16px"
  register-row:
    backgroundColor: "{colors.card}"
    padding: "12px 16px"
  badge-default:
    backgroundColor: "{colors.muted}"
    textColor: "{colors.muted-foreground}"
    typography: "{typography.micro}"
    rounded: "{rounded.md}"
    padding: "2px 6px"
  badge-brand:
    backgroundColor: "{colors.brand-50}"
    textColor: "{colors.brand-700}"
    typography: "{typography.micro}"
    rounded: "{rounded.md}"
    padding: "2px 6px"
  badge-signal:
    backgroundColor: "{colors.signal}"
    textColor: "{colors.primary-foreground}"
    typography: "{typography.micro}"
    rounded: "{rounded.md}"
    padding: "2px 6px"
  nav-item-active:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.primary-foreground}"
    typography: "{typography.body-compact}"
    rounded: "{rounded.md}"
    padding: "8px 10px"
  console-sidebar:
    backgroundColor: "{colors.sidebar}"
    textColor: "{colors.sidebar-foreground}"
    width: "256px"
  console-nav-item-hover:
    backgroundColor: "{colors.sidebar-accent}"
    textColor: "{colors.primary-foreground}"
---

# Design System: TTPU Talabalar bandligi

## Overview

**Creative North Star: "The Engineering Register"**

Bu tizim — muhandislik registri: o'lchovli, ustunlarga tizilgan, har qator boshqasi bilan solishtirish uchun yozilgan daftar. Foydalanuvchi bu yerda tomosha qilmaydi, taqqoslaydi: qaysi ariza, qaysi vakansiya, qaysi nomzod keyingi qadamni kutmoqda. Shuning uchun ma'lumot kartalarga sochilmaydi, bitta yuza ichidagi chiziqli qatorlarga yoziladi. Raqamlar (GPA, sana, son) doim tabular — ustun bo'lib tiziladi.

Kayfiyat — institutsional, sokin va aniq. Turin ko'ki hokimiyat va tanlangan holatni bildiradi. Politexnika to'q sarig'i esa faqat "hozir amal qiling" deganda ovoz chiqaradi. Yuzalar deyarli tekis: chegara va eng mayin soya birgalikda qog'oz varag'i hissini beradi, lekin hech narsa suzmaydi. Harakat qisqa va ma'noli: sahifa 6px ko'tarilib kiradi, qatorlar ketma-ket chiziladi.

Ikki ilova bitta token qatlamini baham ko'radi (`student/src/index.css` va `admin/src/index.css` bir xil). Farq joylashuvda: talaba portali oq yon ustun bilan yorug', xodim konsoli esa to'q ko'k ustun bilan. Xodim ikkala ilovani ochadi va qaysi birida turganini bir qarashda bilishi kerak. Rad etilgan: Inter shrifti (har Tailwind shablonining standarti) va bezak uchun ishlatilgan rang.

**Key Characteristics:**
- Bitta shrift oilasi — IBM Plex Sans, to'rt og'irlik (400/500/600/700), kirill yozuvi to'liq.
- Zich, kichik o'lchamli matn: asosiy ish 12–14px oralig'ida.
- Ro'yxatlar alohida kartalarda emas, bitta Register ichidagi qatorlarda.
- Bitta signal rangi, faqat amal talab qilinganda.
- Deyarli tekis yuzalar: 1px chegara + `shadow-xs`.
- Faqat yorug' tema; qorong'i rejim yo'q.

## Colors

Sovuq, kulrang-ko'k ish yuzasi ustida institutsional ko'k va bitta issiq signal.

### Primary
- **Turin Institutional Blue** (`primary`): turin.uz ko'ki. Asosiy tugma, faol navigatsiya bandi, fokus halqasi, diagramma ustunlari. Hover holatida bir pog'ona to'qlashadi (`brand-700`). Matn rangi (`foreground`) ham shu ko'kdan olingan, "deyarli qora" emas.
- **Brand ramp** (`brand-50` … `brand-900`): o'n pog'onali institutsional ko'k shkalasi. `brand-50`/`brand-200` — "brand" teg va ma'lumot bloki foni va chegarasi; `brand-100` — matn tanlash foni va secondary hover; `brand-900` — kirish sahifasining muhr paneli va konsol ustuni.

### Secondary
- **Polytechnic Amber** (`signal`): TTPU to'q sarig'i. O'qilmagan xabarlar soni, "sizdan amal kutilmoqda" tegi, signal tugmasi. Boshqa hech qayerda ishlatilmaydi.

### Neutral
- **Cool Drafting Grey** (`background`): ish yuzasi foni. Biroz kulrang, shuning uchun oq kartalar undan ajralib turadi.
- **Blueprint Ink** (`foreground`): asosiy matn, ko'k tusli to'q rang.
- **Sheet White** (`card`): kartalar, Register, inputlar, popoverlar.
- **Pale Steel** (`secondary`, `muted`): ikkinchi darajali tugma, tanlanmagan tab foni, standart teg, qator hover (`muted` 60%).
- **Graphite Slate** (`muted-foreground`): tavsiflar, yorliqlar, jadval sarlavhasi, ikkinchi darajali ma'lumot.
- **Rule Line** (`border`, `input`): 1px chegara va ajratgichlar; inputlarda bir pog'ona to'qroq (`input`).
- **Console Night** (`sidebar`, `sidebar-accent`, `sidebar-foreground`): faqat xodim konsolining yon ustuni va mobil sarlavhasi.

### Status
- **Destructive** (`destructive`): xato va qaytarib bo'lmaydigan amal.
- **Warning** (`warning`): e'tibor talab qiladigan holat, xato emas (masalan, "Telegramga yetkazilmadi").
- **Success** (`success`): tasdiq va o'sish.

Holat ranglari teg va blokda to'liq rang sifatida emas, 5–10% fon + 30% chegara + to'liq matn rangi bilan ishlatiladi.

### Named Rules
**The One Loud Voice Rule.** Polytechnic Amber — tizimdagi yagona baland ovoz. U faqat "hozir amal qiling" degani; bezak sifatida ishlatilsa ma'nosini yo'qotadi.

**The Warning Is Not Error Rule.** Ogohlantirish (`warning`) va xato (`destructive`) alohida ranglar. Yetkazilmagan xabar yoki kutilayotgan tasdiq qizil bilan ko'rsatilmaydi.

## Typography

**Body Font:** IBM Plex Sans (with system-ui, -apple-system, Segoe UI, Roboto, sans-serif)

**Character:** Muhandislik korporatsiyasi uchun chizilgan, o'lchovli va biroz mexanik grotesk; politexnika universitetiga mos. Bitta oila barcha rollarni bajaradi; ierarxiya o'lcham va og'irlik bilan quriladi, ikkinchi shrift bilan emas.

### Hierarchy
- **Display** (600, 26px → 34px `lg` dan, 1.25): faqat kirish sahifasidagi muhr panelidagi platforma nomi.
- **Numeral** (600, 30px, 1, tabular): koordinator ish joyidagi ko'rsatkich raqamlari.
- **Title** (600, 18px, 1.556, −0.012em): sahifa sarlavhasi (`PageHeader`). Talaba profili nomi 20px gacha ko'tariladi.
- **Body** (400, 14px, 1.43, tabular): asosiy matn, jadval va input matni. Tavsif matni ko'pi bilan 68ch.
- **Body compact** (500, 13px): navigatsiya bandi, tab, karta tavsifi, bo'sh holat tavsifi.
- **Label** (500, 12px): forma yorliqlari va jadval sarlavhalari, `muted-foreground` rangida. Bo'lim sarlavhasi sifatida kichik harf oralig'i bilan katta harfda ham keladi (`tracking-wide`).
- **Micro** (500, 11px): teg, izoh (hint), akkaunt nomi.

### Named Rules
**The Tabular Everything Rule.** `body` darajasida `font-variant-numeric: tabular-nums` yoqilgan: bu ilovaning asosiy mazmuni jadval ma'lumoti. Raqamlar sakramasligi kerak.

**The One Family Rule.** Faqat IBM Plex Sans. Inter va boshqa "shablon standarti" shriftlar rad etilgan.

## Layout

Asosiy joylashuv: `md` (768px) dan boshlab ikki ustunli grid — 256px yon ustun + kontent. Yon ustun `sticky`, ekran balandligida. `md` dan pastda yon ustun yashirinadi, uning o'rniga sticky sarlavha va chapdan chiqadigan `Sheet` panel keladi: sakkiz-o'n to'rt band gorizontal tasmaga sig'maydi.

Kontent kengligi ilovaga bog'liq: talaba portali 896px (`max-w-4xl`), xodim konsoli 1152px (`max-w-6xl`). Ichki chekka 16px (mobil) / 32px (desktop), vertikal 24px / 28px.

Har sahifa `PageHeader` bilan boshlanadi: sarlavha, tavsif va o'ng tomonda amallar, ostidan 1px chiziq, keyin 20px bo'shliq. Chiziq "bo'lim shu yerdan boshlanadi" degan tuzilmaviy ma'lumot.

Oraliq 4px birlikka tayanadi. Eng ko'p ishlatiladigan qadamlar: 4 / 8 / 12 / 16 / 24 / 32px. Karta ichki chekkasi 16px, Register qatori 12px × 16px, jadval katagi 10px × 12px.

Kirish sahifasi `lg` (1024px) dan ikki qismga bo'linadi (2fr / 3fr): chapda `brand-900` muhr paneli, o'ngda 384px kenglikdagi forma. Mobil qurilmada muhr paneli tepada turadi.

## Elevation & Depth

Tizim deyarli tekis. Chuqurlik soya bilan emas, fon tonlari (kulrang ish yuzasi → oq varaq) va 1px chegara bilan beriladi. Doimiy yuzalarda faqat eng mayin soya (`shadow-xs`) turadi. Kattaroq soyalar faqat vaqtincha yuzalarda paydo bo'ladi: popover, dropdown, tooltip, dialog va toast.

### Shadow Vocabulary
- **Sheet** (`box-shadow: 0 1px 2px 0 rgb(0 0 0 / 0.05)`): karta, Register, input, tugma, faol tab.
- **Float** (`box-shadow: 0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1)`): diagramma tooltip'i va select ro'yxati.
- **Overlay** (`box-shadow: 0 10px 15px -3px rgb(0 0 0 / 0.1), 0 4px 6px -4px rgb(0 0 0 / 0.1)`): dropdown, dialog, toast.

### Named Rules
**The Paper Not Glass Rule.** Bu ish tizimi: kartalar suzmaydi. Doimiy yuza = chegara + `shadow-xs`, boshqa hech narsa. Kattaroq soya faqat ustiga ochilib, keyin yopiladigan yuzaga tegishli.

## Shapes

Burchaklar mo'tadil va bir xil: asos 8px (`--radius`), undan hisoblangan shkala 4 / 6 / 8 / 12px. Tugma, input, teg va navigatsiya bandi 6px; karta, Register, alert va bo'sh holat bloki 8px. To'liq doira faqat avatar harfi, bo'sh holat belgisi va scrollbar uchun. Chegara doim 1px; bo'sh holat bloki uziq (dashed) chegara bilan ajraladi — u "hali to'ldirilmagan joy".

## Components

### Buttons
Aniq va vazmin; bosilganda 2% kichrayadi (`active:scale-[0.98]`).
- **Shape:** 6px burchak.
- **Primary:** Turin Institutional Blue fonda oq matn, 36px balandlik, 16px gorizontal chekka, 14px/500. Hover'da `brand-700`.
- **Signal:** Polytechnic Amber fonda oq matn — faqat "hozir amal qiling" amali uchun. Hover'da 90% shaffoflik.
- **Outline / Secondary / Ghost:** oq fon + chegara; Pale Steel fon + `brand-700` matn; fonsiz. Uchalasining hover'i Pale Steel.
- **Destructive:** qizil fonda oq matn.
- **Sizes:** sm 32px (12px matn), default 36px, lg 40px, ikonka tugmasi 36×36 yoki 32×32.
- **Focus:** butun ilovada bitta ko'rsatkich — 2px `ring` rangidagi chiziq, 2px oraliq.
- **Link as button:** `<Link>` tugma ichiga solinmaydi; `asChild` bilan uslub bolaga beriladi (a11y).

### Badges
Holat bildiradi, bezak emas.
- **Style:** 6px burchak, 11px/500, 2×6px chekka, 1px chegara.
- **Variants:** standart — rangsiz (muted); `brand` — ko'k ma'lumot; `success` / `warning` / `destructive` — 10% fon + 30% chegara; `signal` — to'liq to'q sariq, "sizdan amal kutilmoqda".
- **Rule:** ro'yxatda o'nta rangli teg bo'lsa hech biri ajralib turmaydi; shuning uchun standart teg rangsiz.

### Cards / Containers
- **Corner Style:** 8px.
- **Background:** Sheet White, Cool Drafting Grey ish yuzasi ustida.
- **Shadow Strategy:** Sheet (`shadow-xs`) + 1px chegara.
- **Internal Padding:** 16px; bo'limlar orasida 16px.
- **Structure:** Header (sarlavha 14px/600 + 13px tavsif + o'ng chetdagi amal) / Content / Footer.

### Register (signature component)
Ro'yxat uchun bitta karta ichidagi chiziqli qatorlar — tizimning North Star'i shu komponentda.
- Tashqi qobiq: 8px burchak, chegara, `shadow-xs`, `overflow-hidden`.
- Qator: 12px × 16px chekka, qatorlar orasida 1px chiziq, hover'da `muted` 60%.
- Kirish: har qator 280ms da 4px ko'tarilib paydo bo'ladi, 22ms kechikish bilan; kechikish 8-qatordan keyin to'xtaydi.
- Ro'yxat elementini alohida kartaga solish ularni "voqea"ga aylantiradi va solishtirishni qiyinlashtiradi.

### Inputs / Fields
- **Style:** 36px balandlik, oq fon, 1px `input` chegara, 6px burchak, `shadow-xs`, 14px matn.
- **Focus:** chegara `ring` rangiga o'tadi + 3px halqa (`ring` 25%).
- **Error:** `aria-invalid` — qizil chegara va halqa.
- **Label:** 12px/500, `muted-foreground`, maydon ustida 6px oraliq bilan.
- **Select:** oddiy joylarda nativ `<select>` (chevron fon rasmi bilan), murakkab joylarda Radix Select — ikkalasi bir xil ko'rinadi.

### Tabs
Pale Steel "tray" ichida (36px, 8px burchak, 3px ichki chekka); faol tab oq, chegarali, `shadow-xs`, 13px/500. Kontent pastdan 4px ko'tarilib kiradi.

### Navigation
- **Talaba portali:** oq yon ustun, Separator bilan bo'lingan. Band — 13px/500, 16px ikonka (1.75 chiziq), 8×10px chekka, 6px burchak. Faol — Turin Institutional Blue fonda oq; oddiy — `muted-foreground`, hover'da Pale Steel. Ikonka hover'da 10% kattalashadi.
- **Xodim konsoli:** Console Night ustun; faol band ko'k, hover `sidebar-accent`. Muhr to'q fonda oq doira ichida.
- **Nishon:** bo'limdagi ochiq ishlar soni o'ng chetda. Oddiy son — sokin (oq 10% fon, oq matn); to'q sariq `signal` faqat "hozir amal qiling" bo'lsa: bo'limda muddati o'tgan ish yoki o'qilmagan xabar bor. Belgi sarlavhasi (title) va ekran o'quvchi matni sonning ma'nosini aytadi. Mobilda yopiq menyu tugmasida signal nuqta. Bosh sahifa navbat emas — faqat analitika (egasi, 2026-10-05).
- **Mobil:** sticky sarlavha (talabada oq 95% + blur, xodimda Console Night), menyu tugmasi `Sheet` panelni chapdan ochadi; marshrut o'zgarsa panel yopiladi.

### Alerts
Modal emas — ish to'xtamaydi. 8px burchak, 12×16px chekka, 16px ikonka; variantlar `info` (brand), `warning`, `destructive`, `success` — 5% fon + 30% chegara. Tavsif 13px.

### Empty State
Bo'sh ro'yxat — taklif, bo'shliq emas. Uziq chegarali oq blok, markazda 40px doira ichida ikonka, 14px/500 sarlavha, 46ch gacha tavsif va keyingi qadam uchun amal tugmasi.

### Stat Tile
Koordinator ish joyidagi ko'rsatkich: karta ichida 28px ikonka kvadrati (tonga qarab `signal` 10%, `success` 10% yoki `muted`), 12px yorliq, 30px/600 tabular raqam, o'zgarish (`success` rangida o'sish), 11px izoh.

## Do's and Don'ts

### Do:
- **Do** har yangi rangni semantik token (`--primary`, `--border`) orqali ishlating; komponent kodida hex yozmang — palitra bitta joydan o'zgaradi.
- **Do** ro'yxatlarni Register ichidagi qatorlar sifatida chizing, har elementni alohida kartaga emas.
- **Do** raqamli ma'lumotni tabular raqam bilan bering (GPA, sana, son).
- **Do** doimiy yuzada faqat 1px chegara + `shadow-xs` ishlating.
- **Do** har sahifani `PageHeader` bilan boshlang: sarlavha, 68ch gacha tavsif, amallar, ostidan chiziq.
- **Do** `prefers-reduced-motion` ni hurmat qiling — animatsiya o'chadi, interfeys ishlashda davom etadi.
- **Do** kirill (rus) va lotin matnni bir xil sifatda sinang; uchala tilda matn uzunligi farq qiladi.

### Don't:
- **Don't** Polytechnic Amber'ni bezak, sarlavha yoki umumiy urg'u uchun ishlatmang — u faqat "hozir amal qiling".
- **Don't** ogohlantirishni qizil bilan ko'rsatmang; `warning` va `destructive` alohida.
- **Don't** Inter yoki ikkinchi shrift oilasini qo'shmang.
- **Don't** kartalarni suzuvchi qilmang: doimiy yuzada `shadow-md`/`shadow-lg` yo'q.
- **Don't** standart tegni rangli qiling; rang faqat holat bildirganda.
- **Don't** yorug' fonda muhrni (logotip) qo'shimcha doira, soya yoki halqa ichiga solmang — u allaqachon oq fondagi doira. To'q fonda ikki usul bor: konsol ustunida oq doira ichida, kirish panelida esa oq bosma (`brightness(0) invert(1)`).
- **Don't** qorong'i tema uchun token qo'shmang, avval u qaror sifatida qabul qilinmaguncha.
