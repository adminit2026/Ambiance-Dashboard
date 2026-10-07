import { useEffect, useState } from "react";
import PageHeader from "@/components/PageHeader";
import FiltersBar, { useFilters } from "@/components/FiltersBar";
import api from "@/lib/api";
import { fmtEur, fmtPct, fmtNum } from "@/lib/format";
import { useT } from "@/lib/i18n";

export default function ProfitLoss() {
  const { t } = useT();
  const { filters, setFilters, params } = useFilters();
  const [rows, setRows] = useState([]);

  useEffect(() => {
    api.get("/dashboard/profit-loss", { params }).then((r) => setRows(r.data));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(filters)]);

  const total = rows.reduce(
    (acc, r) => ({
      orders: acc.orders + (r.orders || 0),
      revenue: acc.revenue + r.revenue_eur,
      shipping_income: acc.shipping_income + (r.shipping_income_eur || r.shipping_eur || 0),
      total_revenue: acc.total_revenue + (r.total_revenue_eur || r.revenue_eur),
      total_revenue_ht: acc.total_revenue_ht + (r.total_revenue_ht_eur || r.total_revenue_eur || r.revenue_eur),
      cogs: acc.cogs + r.cogs_eur,
      operational: acc.operational + (r.operational_eur || 0),
      prod_shipping: acc.prod_shipping + (r.production_shipping_eur || 0),
      commission: acc.commission + (r.commission_eur || 0),
      vat: acc.vat + (r.vat_eur || 0),
      net: acc.net + r.net_profit_eur,
    }),
    { orders: 0, revenue: 0, shipping_income: 0, total_revenue: 0, total_revenue_ht: 0, cogs: 0, operational: 0, prod_shipping: 0, commission: 0, vat: 0, net: 0 }
  );

  return (
    <div>
      <PageHeader kicker={t("pnl.kicker")} title={t("pnl.title")} />
      <FiltersBar filters={filters} setFilters={setFilters} />

      <section className="px-8 py-6">
        <div className="surface overflow-x-auto">
          <table className="dense w-full" data-testid="pnl-table">
            <thead>
              <tr>
                <th>{t("pnl.line_item")}</th>
                {rows.map((r) => (
                  <th key={r.marketplace} className="text-right">{r.marketplace}</th>
                ))}
                <th className="text-right">{t("pnl.total")}</th>
              </tr>
            </thead>
            <tbody>
              <Row label={t("pnl.gross_revenue")} rows={rows} get={(r) => r.revenue_eur} totalVal={total.revenue} bold />
              <Row label={t("pnl.shipping_income")} rows={rows} get={(r) => (r.shipping_income_eur ?? r.shipping_eur ?? 0)} totalVal={total.shipping_income} />
              <Row label="Orders" rows={rows} get={(r) => (r.orders || 0)} totalVal={total.orders} numeric />
              <Row label={t("pnl.total_revenue")} rows={rows} get={(r) => (r.total_revenue_eur ?? r.revenue_eur)} totalVal={total.total_revenue} bold />
              <Row label={t("pnl.vat")} rows={rows} get={(r) => -(r.vat_eur || 0)} totalVal={-total.vat} muted />
              <Row label={t("pnl.cogs")} rows={rows} get={(r) => -r.cogs_eur} totalVal={-total.cogs} muted />
              <Row label={t("pnl.operational")} rows={rows} get={(r) => -(r.operational_eur || 0)} totalVal={-total.operational} muted />
              <Row label={t("pnl.prod_shipping")} rows={rows} get={(r) => -(r.production_shipping_eur || 0)} totalVal={-total.prod_shipping} muted />
              <Row label={t("pnl.commission")} rows={rows} get={(r) => -(r.commission_eur || 0)} totalVal={-total.commission} muted />
              <tr><td colSpan={rows.length + 2} style={{ background: "#F7F7F8", height: 4, padding: 0 }} /></tr>
              <Row label={t("pnl.margin")} rows={rows} get={(r) => r.net_profit_eur} totalVal={total.net} bold accent />
              <Row label={t("pnl.margin_pct")} rows={rows} get={(r) => r.margin_pct} totalVal={total.total_revenue_ht ? (total.net / total.total_revenue_ht) * 100 : 0} pct accent />
            </tbody>
          </table>
        </div>
        {total.cogs === 0 && (
          <div className="mt-3 text-xs text-[#5E636E]" data-testid="pnl-cogs-warning">
            {t("pnl.cogs_warning")}
          </div>
        )}
      </section>
    </div>
  );
}

function Row({ label, rows, get, totalVal, bold, muted, accent, pct, numeric }) {
  const fmt = (v) => (pct ? fmtPct(v) : numeric ? fmtNum(v) : fmtEur(v));
  // When `accent` is on, colour by actual numeric sign:
  //   value > 0 → green, value < 0 → red, value = 0 → default.
  // Note: colour MUST be applied on a <span> inside the <td>; `table.dense td`
  // in App.css sets `color: var(--ink)` which outranks a tailwind arbitrary
  // color class placed directly on the <td>.
  const colorFor = (v) => (accent ? (v > 0 ? "text-[#00A859]" : v < 0 ? "text-[#FF2A2A]" : "") : "");
  return (
    <tr>
      <td className={`${bold ? "font-semibold" : ""} ${muted ? "text-[#5E636E]" : ""}`}>{label}</td>
      {rows.map((r) => {
        const v = get(r);
        return (
          <td key={r.marketplace} className={`text-right font-mono-num ${bold ? "font-semibold" : ""} ${muted ? "text-[#5E636E]" : ""}`}>
            <span className={colorFor(v)}>{fmt(v)}</span>
          </td>
        );
      })}
      <td className={`text-right font-mono-num ${bold ? "font-semibold" : ""} ${muted ? "text-[#5E636E]" : ""}`}>
        <span className={colorFor(totalVal)}>{fmt(totalVal)}</span>
      </td>
    </tr>
  );
}
