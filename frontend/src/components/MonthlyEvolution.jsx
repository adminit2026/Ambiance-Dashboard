import { useEffect, useMemo, useState } from "react";
import api from "@/lib/api";
import { fmtEur } from "@/lib/format";
import { ResponsiveContainer, LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend } from "recharts";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pad = (n) => String(n).padStart(2, "0");

function EvolutionTooltip({ active, payload, label, year, showPrev, curMonth }) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  const future = row.m > curMonth;
  const cur = row.cur;
  const prev = row.prev;
  const pct = showPrev && cur != null && prev ? ((cur - prev) / prev) * 100 : null;
  return (
    <div className="bg-white border border-[#E5E7EB] px-3 py-2 text-xs shadow-sm" data-testid="mom-tooltip">
      <div className="font-semibold mb-1">{label}{row.m === curMonth ? " (month to date)" : ""}</div>
      <div style={{ color: "#0055FF" }}>{year}: {future ? "Not reached yet" : cur == null ? "No sales data" : fmtEur(cur)}</div>
      {showPrev && <div style={{ color: "#FF9900" }}>{year - 1}: {prev == null ? "No sales data" : fmtEur(prev)}</div>}
      {pct != null && (
        <div className={pct >= 0 ? "text-[#00A859]" : "text-[#E53935]"} data-testid="mom-tooltip-change">
          {pct >= 0 ? "+" : ""}{pct.toFixed(1)}% vs {year - 1}
        </div>
      )}
    </div>
  );
}

export function MonthlyEvolution({ marketplaces }) {
  const [rows, setRows] = useState(null);
  const [showPrev, setShowPrev] = useState(false);
  const now = new Date();
  const year = now.getFullYear();
  const curMonth = now.getMonth() + 1;
  const today = `${year}-${pad(curMonth)}-${pad(now.getDate())}`;

  useEffect(() => {
    const params = { date_from: `${year - 1}-01-01`, date_to: today, granularity: "month" };
    if (marketplaces) params.marketplaces = marketplaces;
    setRows(null);
    let cancelled = false;
    api.get("/dashboard/trend", { params, noStaleGuard: true })
      .then((r) => !cancelled && setRows(r.data))
      .catch(() => !cancelled && setRows([]));
    return () => { cancelled = true; };
  }, [marketplaces, year, today]);

  const data = useMemo(() => {
    const byPeriod = Object.fromEntries((rows || []).map((r) => [r.period, r.revenue_total]));
    return MONTHS.map((label, i) => ({
      m: i + 1,
      label,
      cur: i + 1 > curMonth ? null : byPeriod[`${year}-${pad(i + 1)}`] ?? null,
      prev: byPeriod[`${year - 1}-${pad(i + 1)}`] ?? null,
    }));
  }, [rows, year, curMonth]);

  return (
    <section className="px-8 pb-12" data-testid="mom-evolution-section">
      <div className="surface p-6">
        <div className="flex items-center justify-between mb-4 gap-4 flex-wrap">
          <div>
            <div className="eyebrow">Month-on-month</div>
            <h3 className="font-display text-xl font-semibold mt-1">Month-on-Month Sales Evolution · {year}</h3>
          </div>
          <label className="flex items-center gap-2 text-sm text-[#5E636E] cursor-pointer select-none">
            <input type="checkbox" checked={showPrev} onChange={(e) => setShowPrev(e.target.checked)} className="accent-[#0055FF]" data-testid="mom-toggle-y1" />
            Show Y-1
          </label>
        </div>
        {rows === null ? (
          <div className="h-[300px] flex items-center justify-center text-sm text-[#5E636E]" data-testid="mom-loading">Loading…</div>
        ) : (
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={data} margin={{ top: 16, left: 10, right: 10 }} data-testid="mom-chart">
              <CartesianGrid stroke="#E5E7EB" vertical={false} />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#5E636E" }} stroke="#E5E7EB" />
              <YAxis tick={{ fontSize: 11, fill: "#5E636E" }} stroke="#E5E7EB" tickFormatter={(v) => `€${v}`} domain={[0, (max) => Math.ceil(max * 1.1)]} />
              <Tooltip filterNull={false} content={<EvolutionTooltip year={year} showPrev={showPrev} curMonth={curMonth} />} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line type="monotone" dataKey="cur" name={`${year}`} stroke="#0055FF" strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} />
              {showPrev && (
                <Line type="monotone" dataKey="prev" name={`${year - 1} (Y-1)`} stroke="#FF9900" strokeWidth={2} strokeDasharray="5 4" dot={{ r: 3, strokeDasharray: "" }} connectNulls={false} />
              )}
            </LineChart>
          </ResponsiveContainer>
        )}
        <div className="text-xs text-[#5E636E] mt-2">Gaps mean no sales data for that month. Uses the applied Marketplace filter only.</div>
      </div>
    </section>
  );
}
