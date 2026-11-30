import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

const inr = (v) => `₹${Number(v).toLocaleString("en-IN")}`;

// Loaded lazily: the chart library is large and only finance/admin roles ever see revenue.
export default function RevenueChart({ rows }) {
  return (
    <div className="h-60">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={rows.map((r) => ({ ...r, net: r.net_paise / 100 }))} margin={{ left: -8, right: 4 }}>
          <defs>
            <linearGradient id="netFill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#3b6ef6" />
              <stop offset="100%" stopColor="#2554eb" />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e2e8f0" />
          <XAxis dataKey="period" fontSize={11} tickLine={false} axisLine={false} stroke="#64748b" />
          <YAxis
            fontSize={11}
            tickLine={false}
            axisLine={false}
            stroke="#64748b"
            tickFormatter={(v) => (v >= 1000 ? `₹${v / 1000}k` : `₹${v}`)}
          />
          <Tooltip
            formatter={inr}
            cursor={{ fill: "#eef4ff" }}
            contentStyle={{
              borderRadius: 12,
              border: "1px solid #e2e8f0",
              boxShadow: "0 10px 30px -10px rgb(15 23 42 / .25)",
              fontSize: 12,
            }}
          />
          <Bar dataKey="net" fill="url(#netFill)" name="Net" radius={[6, 6, 0, 0]} maxBarSize={36} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
