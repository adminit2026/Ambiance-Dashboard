import { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import { fmtEur, fmtNum, fmtDateRange } from "@/lib/format";

const STATUS_STYLE = {
  NEW: { background: "#E6F6EE", color: "#00A859" },
  DROPPED: { background: "#FDECEC", color: "#E53935" },
  RETAINED: { background: "#E6EEFF", color: "#0055FF" },
};

const prevYear = (iso) => {
  const [y, m, d] = iso.split("-");
  return `${Number(y) - 1}-${m}-${m === "02" && d === "29" ? "28" : d}`;
};

function buildRows(cur, prev, key) {
  const rank = (list) => {
    const sorted = [...list].sort((a, b) => (b[key] || 0) - (a[key] || 0));
    return Object.fromEntries(sorted.map((r, i) => [r.sku, { rank: i + 1, value: r[key] || 0 }]));
  };
  const c = rank(cur);
  const p = rank(prev);
  const top = (m) => Object.keys(m).filter((s) => m[s].rank <= 20).sort((a, b) => m[a].rank - m[b].rank);
  const curTop = top(c);
  const prevTop = top(p);
  const skus = [...curTop, ...prevTop.filter((s) => !curTop.includes(s))];
  return skus.map((sku) => {
    const inCur = c[sku]?.rank <= 20;
    const inPrev = p[sku]?.rank <= 20;
    const cv = c[sku]?.value ?? 0;
    const pv = p[sku]?.value ?? 0;
    return {
      sku, prev: p[sku], cur: c[sku],
      yoy: pv > 0 ? ((cv - pv) / pv) * 100 : null,
      status: inCur && inPrev ? "RETAINED" : inCur ? "NEW" : "DROPPED",
    };
  });
}

function CompareTable({ testId, title, rows, fmt, unit, curYear, prevLabelYear }) {
  return (
    <div className="p-6 border-b border-[#E5E7EB] last:border-b-0" data-testid={testId}>
      <h3 className="font-display text-xl font-semibold mb-4">{title}</h3>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wider text-[#5E636E] border-b border-[#E5E7EB]">
              <th className="py-2 pr-2">SKU</th>
              <th className="py-2 pr-2 text-right">{prevLabelYear} Rank</th>
              <th className="py-2 pr-2 text-right">{prevLabelYear} {unit}</th>
              <th className="py-2 pr-2 text-right">{curYear} Rank</th>
              <th className="py-2 pr-2 text-right">{curYear} {unit}</th>
              <th className="py-2 pr-2 text-right">YoY %</th>
              <th className="py-2 text-right">Status</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && <tr><td colSpan={7} className="py-8 text-center text-[#5E636E]">No data</td></tr>}
            {rows.map((r) => (
              <tr key={r.sku} className="border-b border-[#F2F3F5] last:border-b-0">
                <td className="py-2 pr-2 font-mono text-xs whitespace-nowrap max-w-[260px] truncate" title={r.sku}>
                  {/^B0[A-Z0-9]{8}$/.test(r.sku) ? (
                    <span data-testid={`cmp-unmapped-${r.sku}`}><span className="text-[#E53935] font-semibold">Unmapped SKU</span><span className="block text-[10px] text-[#5E636E]">ASIN {r.sku}</span></span>
                  ) : r.sku}
                </td>
                <td className="py-2 pr-2 text-right font-mono-num text-[#5E636E]">{r.prev ? r.prev.rank : "—"}</td>
                <td className="py-2 pr-2 text-right font-mono-num">{r.prev ? fmt(r.prev.value) : "—"}</td>
                <td className="py-2 pr-2 text-right font-mono-num text-[#5E636E]">{r.cur ? r.cur.rank : "—"}</td>
                <td className="py-2 pr-2 text-right font-mono-num">{r.cur ? fmt(r.cur.value) : "—"}</td>
                <td className={`py-2 pr-2 text-right font-mono-num ${r.yoy == null ? "text-[#5E636E]" : r.yoy >= 0 ? "text-[#00A859]" : "text-[#E53935]"}`}>
                  {r.yoy == null ? "—" : `${r.yoy >= 0 ? "+" : ""}${r.yoy.toFixed(1)}%`}
                </td>
                <td className="py-2 text-right">
                  <span className="pill text-[10px] font-semibold" style={{ ...STATUS_STYLE[r.status], borderColor: "transparent" }} data-testid={`cmp-status-${r.sku}`}>{r.status}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function TopSkuComparison({ params }) {
  const [data, setData] = useState(null);
  const key = JSON.stringify(params);

  useEffect(() => {
    if (!params.date_from || !params.date_to) return;
    const prevParams = { ...params, date_from: prevYear(params.date_from), date_to: prevYear(params.date_to) };
    setData(null);
    Promise.all([
      api.get("/dashboard/top-skus", { params: { ...params, limit: 5000, sort_by: "revenue" } }),
      api.get("/dashboard/top-skus", { params: { ...prevParams, limit: 5000, sort_by: "revenue" } }),
    ]).then(([c, p]) => setData({ cur: c.data, prev: p.data, prevParams })).catch(() => setData({ cur: [], prev: [], prevParams }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const byRevenue = useMemo(() => (data ? buildRows(data.cur, data.prev, "revenue_eur") : []), [data]);
  const byUnits = useMemo(() => (data ? buildRows(data.cur, data.prev, "units") : []), [data]);
  const curYear = (params.date_to || "").slice(0, 4);
  const prevLabelYear = curYear ? String(Number(curYear) - 1) : "";

  return (
    <section className="px-8 pb-6" data-testid="top-sku-comparison-section">
      <div className="surface">
        <div className="px-6 pt-6">
          <div className="eyebrow">Year over year</div>
          <div className="text-sm text-[#5E636E] mt-1" data-testid="cmp-periods">
            {fmtDateRange(params.date_from, params.date_to)} vs {data ? fmtDateRange(data.prevParams.date_from, data.prevParams.date_to) : "…"}
          </div>
        </div>
        {!data ? (
          <div className="p-10 text-center text-sm text-[#5E636E]" data-testid="cmp-loading">Loading…</div>
        ) : (
          <>
            <CompareTable testId="cmp-revenue" title={`Top 20 SKUs by Turnover — ${prevLabelYear} vs. ${curYear}`} rows={byRevenue} fmt={fmtEur} unit="Turnover" curYear={curYear} prevLabelYear={prevLabelYear} />
            <CompareTable testId="cmp-units" title={`Top 20 SKUs by Units Sold — ${prevLabelYear} vs. ${curYear}`} rows={byUnits} fmt={fmtNum} unit="Units" curYear={curYear} prevLabelYear={prevLabelYear} />
          </>
        )}
      </div>
    </section>
  );
}
