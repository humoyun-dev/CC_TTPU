# Claude (Anthropic) — Gemini'ning zaxirasi — dizayn

> Sana: 2026-10-15 · Qaror: **LI** (amalga oshirilgach `docs/employment-crm-spec.md` §4 ga yoziladi)

## 1. Maqsad

Egasi (2026-10-14): "yangi AI API qo'shamiz — hozir Gemini turibdi, endi Anthropic'ni ham qo'shishimiz
kerak, Haiku va Sonnet modellarini. Arzon modeldan maksimum foydalanishimiz kerak."

Hozir barcha AI ishlari Gemini'da (qaror LD: og'ir va yengil model zanjirlari). Gemini kaliti **bepul
tarifda**: `gemini-2.5-flash` kuniga 20 so'rov, lite modellar 500 — kvota tugasa AI ishlari to'xtaydi
(mavjud yengil yo'llar: saralash qoidalar bo'yicha, hujjat qo'lda tekshiruvga, talabaga xabar).

Egasi javoblari:

| Savol | Javob |
|---|---|
| Gemini'ning roli | **asosiy**; Claude — zaxira |
| Haiku va Sonnet | hamma vazifada **Haiku**; Sonnet — **oxirgi chora** (Haiku ham ishlamasa). Og'ir vazifa sifatini `ai_eval` o'lchaydi — Haiku past chiqsa, faqat o'sha vazifa Sonnet'ga |
| Yondashuv | A — alohida Claude provayderi + navbatma-navbat sinovchi qatlam |

**Muvaffaqiyat mezoni:** Gemini kvotasi tugaganda yoki Gemini ishlamaganda AI ishlari to'xtamaydi va
Claude Haiku'ga o'tadi; Sonnet faqat Haiku ishlamaganda (va kunlik chegara ichida); qaysi model nechta
so'rovga javob bergani va Claude'ning taxminiy narxi "AI sarfi" da ko'rinadi; kalit qo'yilmaguncha tizim
hozirgidek ishlaydi.

## 2. Tuzilma

Har AI ishi (embedding'dan tashqari) uchun tartib:

1. **Gemini** — hozirgidek, o'z zanjiri bilan (`GEMINI_MODELS` / `GEMINI_LIGHT_MODELS`).
2. **Claude Haiku 5.5** — `ANTHROPIC_CHEAP_MODEL` (standart `claude-haiku-5-5`).
3. **Claude Sonnet 5.5** — `ANTHROPIC_STRONG_MODEL` (standart `claude-sonnet-5-5`; bo'sh — Sonnet o'chiq).

Yangi qismlar:

| Fayl | Vazifa |
|---|---|
| `app/ai_pipeline/providers/anthropic.py` | `AnthropicProvider(model)` — bitta modelda `AIProvider` ning 5 metodi: `verify_document`, `parse_resume`, `score_candidate`, `review_cv`, `chat`. `embed_text` — `NotImplementedError` (Anthropic'da embedding yo'q) |
| `app/ai_pipeline/fallback.py` | `FallbackProvider(primary, backups)` — metodni navbatma-navbat sinaydi; `embed_text` faqat `primary` da |
| `app/ai_pipeline/factory.py` | `AI_PROVIDER=gemini` va `ANTHROPIC_API_KEY` bo'lsa: `BudgetedProvider(FallbackProvider(Gemini, [Haiku, Sonnet]))`; kalit bo'lmasa — hozirgidek `BudgetedProvider(Gemini)`. `AI_PROVIDER=local` o'zgarmaydi |
| `app/ai_pipeline/output_schemas.py` | Gemini va Claude uchun UMUMIY javob sxemalari (hozir `gemini.py` ichida `_GDoc`, `_GResume`, `_GMatch`, `_GCVReview`) — ikkala provayder bir xil shakl qaytaradi |
| `app/ai_pipeline/prompts/` | CV o'qish ko'rsatmasi (hozir `gemini.py` ichida qotirilgan matn) umumiy funksiyaga ko'chadi |

Kunlik chaqiruvlar chegarasi (`BudgetedProvider`) — eng tashqi qatlam: bitta mantiqiy so'rov — bitta
sanoq, nechta provayder sinalganidan qat'i nazar (hozirgi Gemini zanjiri ham shunday).

## 3. Qachon keyingisiga o'tiladi

| Qayerdan | O'tiladi | O'tilmaydi |
|---|---|---|
| Gemini → Claude | har qanday istisno: kvota (429), server (5xx), tarmoq, yopilgan model (404), bo'sh/buzuq javob, sxemaga mos kelmagan javob | — (Gemini xatolari Claude uchun so'rov xatosi emas: Gemini 400 ham o'tadi) |
| Haiku → Sonnet | 429, 5xx (529 ham), tarmoq/vaqt tugashi, 404, model rad etishi (`stop_reason == "refusal"`), javob uzunlik chegarasida uzilishi, sxemaga mos kelmagan javob | 400 (so'rov noto'g'ri — Sonnet ham rad etadi, faqat pul ketadi), 401/403 (kalit noto'g'ri — Sonnet ham rad etadi) |

Hammasi ishlamasa — OXIRGI xato chaqiruvchiga qaytadi; chaqiruvchilarning mavjud xato yo'llari o'zgarmaydi.
Har o'tish `logger.warning` bilan yoziladi (qaysi provayder/model, xato turi).

`AIBudgetExceeded` zanjirga kirmaydi — u `BudgetedProvider` da, zanjirdan OLDIN ko'tariladi.

## 4. Claude provayderi

- Mijoz: `anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY, timeout=60, max_retries=1)` —
  keyingi modelga o'tishni zanjir qiladi, SDK'ning o'z qayta urinishi bitta.
- **O'ylash:** `thinking={"type": "adaptive"}`, `output_config={"effort": "low"}` — eng arzon daraja;
  model murakkab joyda o'zi qisqa o'ylaydi.
- **Harorat yuborilmaydi:** Haiku 5.5 / Sonnet 5.5 standartdan boshqa qiymatni 400 bilan rad etadi.
  `AI_*_TEMPERATURE` sozlamalari faqat Gemini uchun.
- **Tuzilgan javob:** `client.messages.create(..., output_config={"effort": "low", "format": json_schema})`;
  javob matni QO'LDA tekshiriladi (`model_validate_json`). `messages.parse` ishlatilmaydi: u sxemaga mos
  kelmagan matnda `usage` hisoblanishidan OLDIN `ValidationError` ko'taradi — pul ketadi, sarfda
  ko'rinmasdi. Token sanog'i har doim tekshiruvdan OLDIN yoziladi. Matn yo'q, sxemaga mos emas yoki
  `stop_reason` `refusal` / `max_tokens` bo'lsa — xato (keyingi modelga o'tiladi).
- **Fayllar:** `application/pdf` → `{"type": "document", "source": {"type": "base64", ...}}`;
  `image/jpeg|png|webp|gif` → `{"type": "image", ...}`; boshqa turdagi fayl — `ValueError` (so'rov xatosi,
  keyingi modelga o'tilmaydi). Fayl blokidan keyin ko'rsatma matni.
- **Promptlar:** Gemini bilan bir xil funksiyalar (`verification_prompt`, `match_user_prompt` +
  `MATCH_SYSTEM`, `cv_review_prompt` + `CV_REVIEW_SYSTEM`, CV o'qish ko'rsatmasi, chat'da
  "Javobni {til} tilida ber." qo'shimchasi). Chat'da `assistant` roli — Gemini'dagi `model` o'rniga.
  Claude suhbati foydalanuvchi xabaridan boshlanishi kerak: server oynasi (`turns[-window:]`)
  yordamchi xabari bilan boshlanishi mumkin — boshidagi yordamchi xabarlari tashlanadi, ketma-ket
  bir xil roldagi xabarlar birlashtiriladi.
- **Javob uzunligi:** `max_tokens=16000` — moslashuvchan o'ylash tokenlari ham shu chegara ichida; 4096
  da uzun CV tahlili uzilib, Sonnet'ga (20x narx) o'tardi. Faqat ishlatilgani to'lanadi.
- **Natija:** hozirgi natija turlari (`DocumentVerificationResult` + `raw`, `ResumeParseResult` + `raw`,
  `CandidateMatchResult`, `CVReviewResult`, `str`) — chaqiruvchilar farqni sezmaydi.

## 5. Xarajat nazorati

- **Sonnet kunlik chegarasi:** `ANTHROPIC_SONNET_DAILY_LIMIT=50` — Sonnet'ga urinishlar Redis'da
  sanaladi (`ai:calls:<sana>:limit:<model>`); chegaradan oshsa Sonnet o'tkazib yuboriladi (oldingi xato qaytadi).
  `0` = Sonnet'ga urinilmaydi.
- **Vazifa bo'yicha istisno:** `ANTHROPIC_SONNET_TASKS` (vergul bilan metod nomlari, standart bo'sh) —
  ro'yxatdagi vazifa uchun zaxira Haiku'ni chetlab to'g'ri Sonnet'ga boradi (chegara amal qiladi).
- **Sarf ko'rinishi** (`budget.usage()` → `ops/health` "AI sarfi"):
  - `modellar` — bugun qaysi provayder/model javob bergani: `gemini`, `claude-haiku-5-5`,
    `claude-sonnet-5-5` bo'yicha soni (`ai:calls:<sana>:served:<nom>`);
  - `claude_tokens` — Claude modellari bo'yicha kirish/chiqish tokenlari (javobdagi `usage`);
  - `claude_usd` — taxminiy narx: Haiku $0.10 / $0.50, Sonnet $2 / $10 (1M token uchun; narxlar kodda,
    sana bilan izohlangan).
  Admin "Ops" sahifasida shu raqamlar ko'rinadi (mavjud "AI sarfi" bloki kengaytiriladi).

## 6. Sifat o'lchovi

`scripts.ai_eval` ga `--model <claude model>` qo'shiladi: saralash namunalari (`eval/shortlisting`)
shu Claude modeli bilan baholanadi (6 chaqiruv). `--write` faqat Gemini asosiy modeli uchun (bazaviy
natija o'zgarmaydi). Amalga oshirish oxirida bir marta `--model claude-haiku-5-5` ishga tushiriladi:
Haiku natijasi Gemini 2.5-flash (4/6) dan past bo'lmasa — hammasi Haiku'da; past bo'lsa —
`ANTHROPIC_SONNET_TASKS=score_candidate` standart qilinadi. Kalit egasidan so'raladi.

## 7. Maxfiylik

Shaxsiy ma'lumotlarni niqoblash (`pii_masker`) va promptlarga yuboriladigan ma'lumot o'zgarmaydi —
Claude'ga Gemini'ga ketayotgan narsaning aynan o'zi ketadi. Anthropic API orqali yuborilgan ma'lumot
standart holda model o'qitishga ishlatilmaydi.

## 8. Testlar — `backend/tests/test_m61.py` (haqiqiy AI chaqirilmaydi)

- Zanjir: tartib Gemini → Haiku → Sonnet; Gemini xatosida Haiku; Haiku xatosida Sonnet; 400 / 401 da
  o'tilmaydi; hammasi yiqilsa oxirgi xato; `embed_text` faqat Gemini'da (Claude chaqirilmaydi).
- Sonnet: kunlik chegara oshganda o'tkazib yuboriladi; `ANTHROPIC_SONNET_TASKS` dagi vazifa Haiku'ni
  chetlaydi; `ANTHROPIC_STRONG_MODEL` bo'sh — Sonnet yo'q.
- Claude provayderi (soxta `AsyncAnthropic`): PDF → `document`, rasm → `image`, matn → `text`;
  `temperature` yuborilmaydi, `effort=low`; `refusal` / `max_tokens` / `parsed_output=None` → xato;
  natija turlariga to'g'ri aylanish; chat rollari.
- Sarf: `served` sanog'i, tokenlar va `claude_usd` hisobi.
- Fabrika: kalitsiz — faqat Gemini (hozirgi xatti-harakat), kalit bilan — zanjir.
- Mavjud testlar (`FakeProvider` chaqiruv joylarida) o'zgarishsiz o'tadi.

## 9. Joriy etish va hujjatlar

- `requirements.txt` — `anthropic==<aniq versiya>` (1.x, `httpx2` bilan; mavjud `httpx` ga tegmaydi).
- `.env.example`, `deploy/server/mkenv.sh` — `ANTHROPIC_API_KEY` (ixtiyoriy). Prod'da kalit qo'yilmaguncha
  hech narsa o'zgarmaydi — deploy xavfsiz, kalit keyin qo'shiladi.
- Hujjatlar: qaror **LI** (spec §4), `implementation-progress.md`, `CLAUDE.md` "AI pipeline" bo'limi
  (Gemini asosiy → Claude Haiku → Sonnet; embedding faqat Gemini).

## 10. Doiradan tashqari

Claude'ni asosiy provayder qilish; embedding'ni ko'chirish; prompt keshlash (promptlar keshlash
chegarasidan qisqa); ommaviy (batch) so'rovlar; admin'da yangi sahifa; Gemini'ning pullik tarifi.
