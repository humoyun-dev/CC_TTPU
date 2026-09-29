---
target: koordinator ish joyi (Workbench)
total_score: 18
max_score: 40
na_heuristics: 
p0_count: 1
p1_count: 3
target_identity: "file:/Users/mac/projects/personal/CC_TTPU/admin/src/pages/Workbench.tsx"
target_fingerprint: "sha256:c61c7d016f05419d771d9d1716370020e401b55b931ea5e188399a4bd0ba7239"
target_path: /Users/mac/projects/personal/CC_TTPU/admin/src/pages/Workbench.tsx
timestamp: 2026-09-29T13-46-29Z
slug: admin-src-pages-workbench-tsx
closed: true
---
Method: dual-agent (A: design review · B: detector). Browser inspection skipped: stack not running; starting it requires .env secrets.

## Design Health Score
| # | Heuristic | Score | Key Issue |
|---|---|---|---|
| 1 | Visibility of System Status | 2 | No "updated at"; refresh blanks all sections and resets tab (W:161-169, 792); counts capped at 10 (workbench_service.py:247) |
| 2 | Match System / Real World | 2 | Raw enums: `INTERNSHIP IN_REVIEW` (W:711), `CONTACT` without student name (W:729), `PENDING: 3` (W:641) |
| 3 | User Control and Freedom | 2 | "Clear due date" bulk action has no confirm/undo (W:881); "Ochish" drops filter (W:709, Requests.tsx:40) |
| 4 | Consistency and Standards | 2 | Amber on every non-zero tab count (W:800); outbox attention red (W:631); ISO vs formatted dates (W:759 vs 780) |
| 5 | Error Prevention | 2 | Claim only on already-mine rows (W:870); unassigned queue not pickable (W:719) |
| 6 | Recognition Rather Than Recall | 1 | Rows not clickable (W:827-858); delta "+3" has no comparator (W:342); my requests hide due date |
| 7 | Flexibility and Efficiency | 1 | No row links, select-all, range select, shortcuts; bulk only on 10 visible; no assign for head (api.ts:431) |
| 8 | Aesthetic and Minimalist Design | 2 | Token discipline good; non-actionable donut + 2 charts outrank the queue |
| 9 | Error Recovery | 1 | `useApi().error` never read; API error shows "no data" and attention tile turns green (W:213); toast "error" (W:695) |
| 10 | Help and Documentation | 3 | InfoTips explain denominators well; "?" trigger lacks accessible name (tooltip.tsx:46-50) |
| **Total** | | **18/40** | **Poor** |

## Design Specificity Verdict
LLM: top two-thirds is a category-generic SaaS dashboard (4 KPI tiles, 2/3 bar + 1/3 donut, more charts); product-specific parts (candidacy funnel, confirmed vs self-reported split, per-row keyingi_qadam, employer silence) are pushed to a generic tab strip in layer 3 — deliberate per file header (W:51-69). Consent and verification queues are absent from "today".
Detector: 0 findings across 12 files (Workbench + 11 imported admin components), with and without config; control file fired 4 rules so the scan is real. No false positives. Detector cannot see semantic issues (amber inflation, empty queues under counts, silent errors); brand-200 chart contrast (~1.9:1) is render-only and unverified.
Overlays: none (browser step skipped).

## Priority Issues
[P0] Queue counts contradict queue contents — unassigned/documents tabs hardcode `items: []` (W:719, 736) under amber counts; firstWithWork auto-opens them (W:788); follow-up count office-wide vs mine-only list (workbench_service.py:162 vs W:726); four counts capped at 10. Fix: count-led action block + pre-filtered link, or backend returns top unassigned items; follow-up badge = menikilar; real totals + "10 / 45" footer. Command: /impeccable harden
[P1] Work is in layer 3 and rows are dead ends — queue below KPIs and 224px charts (W:206-259); rows not links; "Ochish" loses filter; bulk claim on already-mine rows. Fix: queue under PageHeader; one attention strip; charts to /reports or below; row deep links; bulk claim on unassigned. Command: /impeccable layout, then /impeccable distill
[P1] Silent failures shown as empty/healthy — no section reads .error; charts say "no data"; queue returns null (W:702); attention tile green on null (W:213); bulk `sabab` dropped. Fix: per-section warning Alert with retry; neutral tone on null; list failed items with reasons. Command: /impeccable harden
[P1] RU/EN second-class, raw codes leak — backend hardcodes Uzbek keyingi_qadam (workbench_service.py:112-117,140,169,187,257; hiring_service.py:306,345); raw tur/holat (W:711) despite requests.status_* keys; raw bosqich without name; aria-label="refresh" (W:198). Fix: backend returns step codes, frontend t(); reuse status keys; add student name. Command: /impeccable clarify
[P2] Amber inflation and color semantics — amber on all non-zero tab counts incl. info-only interviews (W:800); donut colors by index jump with period (W:439-454); outbox red (W:631); green warning triangle at zero (W:209-213). Fix: amber only for overdue (kechikkan fields + workbench.overdue key unused); status-keyed donut colors; warning token for outbox. Command: /impeccable quieter

## Persona Red Flags
Alex: scroll past charts every visit; no row click-through; "Ochish" drops filter; no select-all/shift-range; due date only +1 week or clear (W:877-881); refresh jumps tab + skeleton flash; no auto-refresh.
Sam: InfoTip announced as "?"; "refresh" in English; rows are divs; bulk bar appears below list without focus move/live region, off-screen at 200%; delta arrows lack text meaning; no data-table alternative for charts; 8 tabs wrap unevenly.
TTPU coordinator: attention count is office-wide (workbench_service.py:329-338) but reads as "mine"; awaiting-employer rows lack owner/days silent; employer feedback truncated to one line (80% pilot KPI); period selector doesn't affect queues.
Department head: 3 tiles leave a hole in xl 4-col grid; no assign action despite role.

## Minor Observations
- Donut center total promised in comment (W:475) not rendered.
- Attention hint when >0 is "Koordinatorning kundalik ekrani" (W:217) — should be overdue count.
- Title "Bosh sahifa"; unused workbench.title "Bugungi ish" names the job better.
- Register rows px-3 py-2.5 (W:834) vs DESIGN 12×16px.
- Funnel YAxis 128px clips RU "Собеседование состоялось".
- "+1 week" computed in browser time vs backend Asia/Tashkent (workbench_service.py:61).

## Questions to Consider
1. Why does a request-status donut get more pixels than the unassigned queue? What breaks if charts move to /reports and this page becomes one due-date-sorted Register?
2. Why is "O'zimga olish" offered only on already-mine requests while the queue that needs claiming has no rows?
3. Is "E'tibor talab qiladi" mine or the office's?
4. Where is consent in the coordinator's day?
