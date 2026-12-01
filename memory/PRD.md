# Ambiance Analytics Hub — PRD

## Original Problem Statement
Multi-marketplace seller analytics dashboard (Seller Legend style) for Ambiance Sticker. Login, sales overview, daily/monthly/YTD per marketplace, Analytics Dashboard, P&L, Product Performance, Customer Analytics, Sales Heat Maps, Aggregate Dashboard, Orders & Settlements. Upload CSV/XLSX from each marketplace and Cost of Production per SKU. Filter, download, multi-currency (EUR primary), persistent historical data.

## Canonical Marketplaces (locked in)
CDiscount, Maison, Leroy Merlin, Mano Mano (was MONECHELLE), PinkConnect Veepee - FR/BE/NL, Castorama, Maxeda - NL/BE, BOL.COM, Zooplus, Kaufland, Appros, Amazon Vendor, Ambiance Web (auto-groups payment-method values: Paiement par carte bancaire et PayPal, Carte Bancaire, Kredietkaart, Credit Card, Tarjeta de Credito).

## Implemented (2026-06-23)

### MVP (iteration 1)
- JWT auth, admin seeded.
- Parsers for ChannelEngine, BeezUP, Amazon Vendor PO (auto-detect).
- Cost upload (CSV/XLSX) + manual cost entry + cost catalog CRUD.
- Aggregate dashboard (KPIs, daily trend, marketplace mix).
- Marketplace tabs, Product performance, Customer geo, P&L ledger.
- Orders pagination + CSV export.
- Sales heat map calendar.
- Settings: exchange rates (recompute on save).

### Iteration 2 (this session)
- Canonical marketplace normalization (504 + 117 orders relabeled).
- Ambiance Web payment-method mapping.
- **Mon Echelle → Mano Mano** alias.
- **Prices page** — SKU search + per-marketplace avg/min-max/units + CSV export.
- **Legacy CostProdShippingCalc workbook parser** — reads Sheet3 col A=SKU, col L=Cout de Production, col M=FBM Frais poste. 30,450 SKU costs loaded from user's file.
- **Pre-filled cost template download** — server emits CSV with every SKU currently in orders + existing cost data.
- **Amazon PO ASIN fix** — was storing literal "nan", now correctly falls back to ASIN. May totals now reconcile (€14,694 vs PO reference €14,683).
- **Renormalize endpoint** — re-apply latest channel mapping to existing orders via Settings button.

## Verified Data
- 13 active marketplaces in DB.
- ~7,000 orders.
- 30,450 SKU costs loaded.
- May 2026 Amazon Vendor: 28 POs / 1,494 units / €14,694 (matches user's PO reference).

## Known Gaps / Future Work
- **ASIN ↔ Merchant SKU mapping**: Amazon orders are keyed by ASIN, costs are keyed by Merchant SKU. Top SKUs by revenue are now all Amazon ASINs with no cost match. Need a mapping table or a column in the cost template.
- May 2026 Leroy Merlin / BeezUP data: user needs to upload fresh export (last BeezUP file goes through April only).
- Returns/refunds tracking (raw data captured, not surfaced).
- Date-range presets (Today / WTD / MTD / YTD / Last 30d).
- Marketplace fees/commissions deduction in P&L.
- Server-side: split server.py into routers, add role checks, batch large mongo aggregations.

### Iteration 3 (2026-02 fork)
- **Loss-Making SKUs view** (`/loss-makers`) — flags SKU × marketplace combos where avg unit price minus (production + operational + production shipping + commission) is negative. Sorted by largest total bleed first. Skips SKUs with no cost data to avoid false positives. EN/FR i18n (`Loss Makers` / `Pertes`). Backend `GET /api/library/loss-makers` (JWT-protected, supports date_from / date_to / marketplaces filters). Verified iter 7: 17/17 backend tests + full frontend regression green. Current DB state: 63 loss-making combos, -€332.96 bleed across 736 units.

### Iteration 4 (2026-02 fork)
- **Admin-role guard** — added `require_admin` dependency, applied to every write endpoint: `POST /api/uploads/orders|costs|asin-mapping`, `PUT /api/cost-constants`, `PUT /api/exchange-rates`, `POST /api/admin/renormalize-marketplaces`, `POST /api/admin/reprocess-amazon-asins`, `POST /api/costs/manual`, `DELETE /api/costs/{sku}`. Read endpoints unchanged (auth-only).
- **Returns & Refunds page** (`/returns`) — new dashboard surfacing refunded / returned / cancelled orders broken down by marketplace, with 4 KPI cards (refund total, cancel total, refund rate %, cancel rate %), a per-marketplace table, and a recent-200-lines table. Backend `GET /api/dashboard/returns` with date_from/to/marketplaces/sku filters. Current data: 1.3% refund rate (€1,516.59) and 0.7% cancel rate (€787.16) across 6 marketplaces.
- **Date-range preset chips** on FiltersBar: Today / WTD / MTD / Last 30d / Last 90d / YTD. Active chip highlights blue. EN/FR labels.
- **Backend split into routers** — `server.py` shrunk from 1,882 → 103 lines. Shared primitives moved to `/app/backend/core.py` (db, models, auth, parsers, util, settings store, marketplace normalization). Route handlers split into `/app/backend/routes/{auth, uploads, costs, dashboard, orders, library}.py`. Verified iter 8: 50/52 backend tests pass + 100% frontend regression (13 sidebar links, 6 preset chips, 6 returns testids, EN/FR toggle, 0 console errors).

### Iteration 5 (2026-02 fork)
- **P&L corrected** — Customer Shipping is now added to revenue (it's customer-paid income), not deducted from margin. New P&L row order: Gross Revenue → + Customer Shipping (income) → = Total Revenue → − COGS → − Operational Cost → − Production Shipping → − Commission → Net Profit → Margin %. Margin is computed against Total Revenue. Same change applied to /api/dashboard/summary.
- **Amazon "Edit Line Items" parser + Delivery view** — auto-detects the new Amazon XLSX format (PO + Window end + Expected date columns), uses Model Number as merchant SKU, persists `delivery_date_iso` (Window end), `window_start_date_iso`, and `order_date_iso` (Expected date). Same PO::ASIN line_key merges with existing PO data. New page `/amazon-delivery` filters by delivery window-end while keeping revenue attributed to the order date. KPIs: POs delivering / Units shipping / Revenue (order-dated) / Lines. Backend: GET /api/dashboard/amazon-delivery.
- **Marketplaces × Country breakdown** — Marketplaces page now shows a per-country split panel when a marketplace is active. Leroy Merlin → FR 70.8% / ES 19.0% / IT 5.1% / PT 4.8% / PL 0.3%. Backend: GET /api/dashboard/marketplace-country-breakdown. Aggregate Dashboard remains marketplace-level only.
- Iter 9 verification: 21/21 backend pytest + full UI walk pass; 0 console errors.

### Iteration 6 (2026-02 fork)
- **Multi-user auth with role-based Settings access** — Login page's "Demo credentials" block removed. Startup seed now idempotently creates:
  - `amazon.marketplace@ambiance-sticker.com` / `Stickers2026!` (role=admin — full access)
  - `info@ambiance-sticker.com` / `Ambiance2026!` (role=user — no Settings)
  Legacy `admin@ambiancesticker.com` auto-deleted from DB on startup. Frontend hides Settings from nav for non-admins AND route-guards `/settings` (redirects to `/dashboard` if role≠admin). Backend already enforced `require_admin` on mutations (returns 403). Verified: admin/user login, legacy 401, non-admin PUT cost-constants → 403, non-admin GET /settings → redirect to dashboard.
- **Danger zone erase — POST fallback route** — added `POST /api/admin/orders/erase-all` alongside DELETE (proxy compatibility). Frontend uses POST + params + 120s timeout + verbose error logging.
- **VAT rate % by marketplace** — new `vat_rate_by_marketplace` dict in cost-constants (settings). Upload handler back-computes VAT `= line_total_eur × rate/(100+rate)` for lines returned with vat=0.
- **Master Price List / Bulk Cost Upload / Undo Last Cost / Loss Makers Suggested Price / Top-20 Bestsellers / Per-order shipping** — all shipped earlier this iteration (see previous entries).
- Files touched: `/app/backend/server.py` (seed 2 users + drop legacy), `/app/backend/routes/costs.py` (POST erase-all), `/app/frontend/src/App.js` (AdminOnly route guard), `/app/frontend/src/components/Layout.jsx` (hide Settings for user role), `/app/frontend/src/pages/Login.jsx` (remove demo credentials), `/app/frontend/src/pages/Settings.jsx` (VAT matrix + Danger zone + POST erase).

## Next Tasks (P1)
1. Suggested-new-price column on Loss Makers (auto target-margin compute).
2. Returns CSV export and Loss Makers CSV export.
3. Amazon Delivery: per-week aggregation toggle + CSV export.

### Iteration 9 (2026-02 fork, continued)
- **Loss Makers extended columns**: added `Price TTC` (before Prod Cost), `EAN` (before Orders) and `Recent Date` (last order date per SKU×MK). Column visibility picker now goes 20/20 and respects the new order.
- **Loss Makers exports**: two buttons — `Export CSV` and `Export Excel`. Both respect current filters + visible columns, named `loss-makers-YYYY-MM-DD.csv/.xlsx`.
- **EAN plumbing through all parsers**: ChannelEngine (`Line.Ean`), BeezUP (`OrderItem_MerchantImportedProductId`), Amazon PO & Amazon Edit (`External ID`), Ambiance Web (`Produit : ean`). Persisted on every order row as `ean`.
- **Returns & Refunds**: `EAN` column added immediately after SKU on the recent-returns table.
- **Sticky headers** on Products, Prices, Library, Loss Makers, Returns & Refunds, Orders. Via `position: sticky; top: 0; z-index: 10; background: #FFFFFF` on `table.dense thead th`, plus a `.surface.sticky-wrap { max-height: calc(100vh - 220px); overflow: auto }` wrapper on the pages that can enable a scroll container without conflicting with filter popovers.
- **Upload file retention + Download**: every new upload stores the original bytes (base64, capped at 15 MB — larger files are flagged `file_truncated=true` and NOT persisted so we never serve corrupt data). New admin-only endpoint `GET /api/uploads/{id}/file` returns the stored file; non-admin → 403; no bytes → 410; truncated → 406. Upload History UI has a new `Download` column before `Undo`.
- **Margin colour consistency** across Products, Loss Makers and P&L: `value > 0 → green #00A859`, `value < 0 → red #FF2A2A`, `value = 0 → default`. Discovered + fixed a long-standing CSS specificity bug: `table.dense td { color: var(--ink) }` was silently overriding td-level tailwind colour classes; now every coloured value is wrapped in a `<span className={cls}>` (same pattern Products.jsx has always used).
- **Content-Disposition filename sanitised** in the file download endpoint (quotes / newlines / CRs replaced with `_`).
- Verified by iter 15 + 16: 16/16 backend tests pass; LossMakers, ProfitLoss, Products margin colours all return expected RGB; upload download admin/user/truncated edge cases all return the right status code; sticky headers inspected via `getComputedStyle.position === 'sticky'` on all 6 pages.

### Iteration 8 (2026-02 fork, continued)
- **VAT math corrected app-wide**: VAT is now treated as INCLUDED in TTC — `VAT = TTC × rate / (100 + rate)`, `HT = TTC / (1 + rate/100)`. Replaces the previous `TTC × rate / 100` on every endpoint. Example per user: TTC €29.50 at 20% now returns HT €24.58 / VAT €4.92 (was wrongly €23.60 / €5.90).
- **Margin % denominator = HT (ex-VAT)**: every page (`/summary`, `/top-skus`, `/profit-loss`, `/loss-makers`) now divides margin by `total_revenue_ht_eur`, not TTC. VAT is a pass-through, not seller revenue.
- **Commission base = Gross Revenue + Customer Shipping**: `(line_total + shipping_cost) × rate / 100` everywhere. Verified €100 + €10 ship × 15 % = €16.50 (was €15.00).
- **ChannelEngine Kaufland EUR fix**: `parse_channelengine` now hardcodes `currency = "EUR"` because CE always ships EUR values regardless of the original marketplace currency (CZK, PLN). Added a one-shot startup migration (`ce_eur_fix_v1` flag in `db.settings`) that rewrites every existing CE row so `line_total_eur = line_total` and `shipping_cost_eur = shipping_cost` — zero clicks required.
- **Loss Makers UI**: `Avg Price` → `Orig Price` (now per-unit HT value with TTC tooltip). `+Op / +Ship / +Comm / +VAT` → `-Op / -Ship / -Comm / -VAT`, headers rendered red (#FF2A2A). Added `Orders` column *before* `Units`.
- **Product Performance UI**: Revenue column split into three — `Gross Revenue | Customer Ship | Total Revenue`. Excel export updated with the three columns.
- **P&L UI**: `Orders` row inserted *before* `Total Revenue`. Margin % total now computed against HT total.
- **Suggested-price formula** now includes VAT: solves for TTC price such that `(HT − fixed − commission%×P) / HT ≥ target%` where `HT = P / (1 + vat/100)`. Verified: fixed €10, commission 15 %, VAT 20 %, target 10 % → TTC €16.67.
- Verified by iter 14: 10/10 pytest cases pass, all three UI changes confirmed by data-testid + computed colour, CE EUR migration round-trip verified by seeding a CZK order with wrong EUR value then restarting.

### Iteration 7 (2026-02 fork)
- **Numeric-filter root-cause fix** (Products.jsx): the inline `<Col/>` component was giving each `<th>` a new function identity on every render, so React remounted the input on every keystroke — killing focus and making the "Margin < 0" filter appear broken. Replaced with a stable `renderCol()` helper that returns JSX. Tightened `hasFilter` / `activeFilterCount` truthy checks so `max="0"` is honored, and added Enter/Escape keyboard close.
- **CSS clipping fix**: `table.dense.products-tight th, td { overflow: hidden }` was clipping the absolutely-positioned filter popover so the Clear/Close footer was unreachable by mouse. Split into `td { overflow: hidden }` and `th { overflow: visible }` in `/app/frontend/src/App.css`.
- **Loss-Makers column customization** (LossMakers.jsx): sortable + filterable per column (16 cols total), plus a "Columns (n/16)" visibility picker; SKU and Marketplace are locked. New columns exposed: +VAT (per unit) and Margin %. Reuses the same `renderCol()` render-function pattern to avoid the focus-remount issue.
- **Margin math sync** (`/api/library/loss-makers` now matches `/api/dashboard/top-skus`): customer shipping added to revenue (as income), VAT deducted (flat % from Settings), COGS uses `cost_per_unit + shipping_cost` with `to_eur` currency conversion, `vat_per_unit / vat_pct / ship_income_eur / total_revenue_eur / margin_pct` added to the response, and the suggested-price formula now factors VAT rate.
- **Pluralisation**: filters-active pill now shows "1 filter active" / "2 filters active".
- Verified iter 13 by testing agent: focus retention, numeric max=0 honored, LossMakers column-picker + locked cols, byte-identical margin reconciliation with top_skus on seeded data.

## Credentials
- admin@ambiancesticker.com / Ambiance2026!

## 2026-06 — Filter performance fix (double refresh)
- From/To dates are kept as a draft and only load data on **Apply** (or Enter); presets still apply instantly. Apply is disabled when From > To.
- `api.js`: all GET requests are deduplicated while in flight and cached for 60s (key = token + url + sorted params); any POST/PUT/DELETE clears the cache; each caller gets its own copy of the data.
- SKU filter input waits 400ms after typing stops before loading (5 requests instead of 25 for "AMB-T").
- Orders: a filter change resets to page 0 with a single request (previously 2).
- Tested: iteration_17 (100% frontend).
- Possible pre-existing glitch reported by the tester but not checked (DB empty): the Marketplaces page card looked blank when a marketplace pill was selected.

## 2026-06 — All filters wait for Apply
- FiltersBar keeps every filter (dates, presets, marketplaces, SKU, Stock) as a local pending copy; the page only sees changes on Apply/Enter. Apply is enabled only when pending differs from applied.
- Default range on every view: last 7 days including today (new "Last 7d" preset).
- Amazon Delivery: same Apply pattern, default today..+60 days (local dates). Library unchanged (instant on-screen search).
- api.js: `bumpFilterVersion()` on Apply drops late responses from older filtered requests.
- Tested: iteration_18 (100%).

## 2026-06 — Month-on-Month Sales Evolution (Dashboard bottom)
- `components/MonthlyEvolution.jsx`: Jan–Dec turnover line for the current year (current month = month to date, future months not plotted), "Show Y-1" toggle (dashed orange line, tooltip with both years + % change). Toggling fetches nothing new.
- A single `/dashboard/trend?granularity=month` request covers Y-1 Jan 1 through today; it uses ONLY the applied marketplace filter (user choice) and refreshes only on Apply. Months with no sales show as gaps ("No sales data").
- api.js `noStaleGuard` flag; the component cancels outdated requests itself.
- Tested: iteration_19/20.

## 2026-06 — Upload History "Date Range" column
- The upload doc stores `order_date_min/max` (YYYY-MM-DD, from the parsed order dates) at upload time. At startup, a background task fills them in once for older order uploads that have a stored file (`backfill_upload_date_ranges`); uploads with no stored file show N/A (user choice), and so do cost uploads.
- The frontend formats them with `fmtDateRange` in format.js. Tested: iteration_21.
- KNOWN (pre-existing, not changed): core.parse_date tries MM/DD/YYYY before DD/MM/YYYY, so slash-formatted dates with day <= 12 would be swapped. Not seen in the user's real files so far.

## 2026-06 — Top 20 SKU YoY comparison (Dashboard)
- `components/TopSkuComparison.jsx`, placed below the Top 20 tables: two existing `/dashboard/top-skus?limit=5000` calls (applied range + same range one year earlier, Feb 29 -> Feb 28), ranked on the client by turnover and by units. Shows the union of both years' Top 20 with real off-list ranks/values (user choice), YoY %, and NEW/DROPPED/RETAINED pills. No new API. Tested: iteration_22 (100%).

## 2026-11 — Fix: Amazon Edit Line Items / Ambiance Web DD/MM dates
- Cause: `core.parse_date` tried MM/DD first, so "12/11/2026" (12 Nov) was stored as 11 Dec and Amazon sales were missing from the right range.
- `parse_date(v, dayfirst=False)`: amazon_edit (Expected date, Window start/end) and ambiance_web now use dayfirst=True; other sources are unchanged.
- One-off startup migration `fix_dayfirst_dates` (flag `db.migrations._id=dayfirst_dates_v1`) re-reads stored amazon_edit/ambiance_web files and corrects only the date fields of their orders (by line_key), plus the upload's date range. Uploads with no stored file need a re-upload.
- Verified with the user's file "Amazon_November 7-13, 2026_EditLineItems.xlsx": 31 lines, 3 POs, €930.57, all dated 12 Nov. Test data was removed from preview.

## 2026-11 — Amazon SKU = Model Number (YoY tables showed ASINs)
- The Amazon parsers (edit line items + PO) take the SKU from Model Number / Merchant SKU (any of the header variants) and store `model_number`. The ASIN mapping is used ONLY when the file has no model number (apply_asin_mapping + remap_amazon_orders). The user rejected EAN matching (Amazon EANs differ from other marketplaces).
- One-off startup migration `fix_amazon_model_number_skus` (flag `amazon_model_number_v1`) re-reads stored Amazon files and sets sku = model number. Uploads without a stored file must be re-uploaded.
- TopSkuComparison: a SKU that is still an ASIN shows as red "Unmapped SKU" with the ASIN below.
- YoY: -100% only appears when current sales are 0 (already the case); NEW/DROPPED = Top 20 membership.

## 2026-12 — Full database export / import (Settings → Backup, admin only)
- `routes/backup.py`: GET /api/admin/db-export streams a gzip of JSON lines `{"c": collection, "d": extended-JSON doc}` covering every collection except users/login_attempts/password_reset_tokens (original upload files included).
- POST /api/admin/db-import/chunk (5MB chunks, confirm=REPLACE) checks the whole file first, then replaces each collection found in it (users are never touched) in a background task. Poll GET /api/admin/db-import/status/{id}.
- UI: `components/DatabaseBackup.jsx` at the bottom of Settings. Round-trip tested in preview (all counts, ObjectId types and indexes preserved; invalid files rejected without changing data).
