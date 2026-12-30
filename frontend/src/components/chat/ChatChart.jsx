import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

// fixed order, checked for colour-blind readers (neighbours stay apart); the pale ones rely on the table under the chart
const COLORS = ["#2554C7", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"];
const TICK = { fontSize: 11, fill: "#667085" };
// the order of the data, words in text colour (the mark beside them carries the series colour)
const LEGEND = <Legend itemSorter={null} wrapperStyle={{ fontSize: 11 }} formatter={(name) => <span className="text-[#475467]">{name}</span>} />;
const MARGIN = { top: 8, right: 26, bottom: 0, left: 0 };
const short = (text, max = 20) => (String(text).length > max ? `${String(text).slice(0, max - 1)}…` : String(text));
const amount = (value) => (value == null ? "—" : Number(value).toLocaleString("en-IN", { maximumFractionDigits: 2 }));

const isForecast = (name = "") => name.includes("অনুমান") || name.toLowerCase().includes("forecast");

export default function ChatChart({ title, chart_type: chartType = "bar", labels = [], series = [] }) {
  const seriesKeys = series.map((_, index) => `s${index}`);
  const data = labels.map((label, labelIndex) => {
    const row = { name: label };
    series.forEach((item, seriesIndex) => {
      row[seriesKeys[seriesIndex]] = item.data?.[labelIndex] ?? null;
    });
    return row;
  });

  const fractions = series.some((item) => (item.data || []).some((v) => v != null && !Number.isInteger(v)));
  const horizontal = chartType === "hbar";
  const nameWidth = Math.min(150, 16 + 7 * Math.max(0, ...labels.map((label) => short(label).length)));

  const axes = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke="#EAECF0" />
      <XAxis dataKey="name" tick={TICK} tickFormatter={(v) => short(v, 14)} interval={labels.length > 8 ? "preserveStartEnd" : 0} minTickGap={8} />
      <YAxis allowDecimals={fractions} tick={TICK} tickFormatter={amount} width={48} />
      <Tooltip formatter={amount} />
      {series.length > 1 && LEGEND}
    </>
  );

  let chart;
  if (chartType === "pie" || chartType === "donut") {
    const pieData = labels.map((label, index) => ({ name: label, value: Number(series[0]?.data?.[index]) || 0 }));
    chart = (
      <PieChart>
        <Pie
          data={pieData}
          dataKey="value"
          nameKey="name"
          innerRadius={chartType === "donut" ? "55%" : 0}
          outerRadius="80%"
          paddingAngle={chartType === "donut" ? 2 : 0}
          label={({ value }) => amount(value)}
          fontSize={11}
        >
          {pieData.map((entry, index) => (
            <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
          ))}
        </Pie>
        <Tooltip formatter={amount} />
        {LEGEND}
      </PieChart>
    );
  } else if (chartType === "line") {
    chart = (
      <LineChart data={data} margin={MARGIN}>
        {axes}
        {series.map((item, index) => (
          <Line
            key={seriesKeys[index]}
            type="linear"
            dataKey={seriesKeys[index]}
            name={item.name}
            stroke={COLORS[index % COLORS.length]}
            strokeWidth={2}
            strokeDasharray={isForecast(item.name) ? "5 4" : undefined}
            dot={labels.length > 31 ? false : { r: 3 }}
            connectNulls={false}
          />
        ))}
      </LineChart>
    );
  } else if (chartType === "area") {
    chart = (
      <AreaChart data={data} margin={MARGIN}>
        {axes}
        {series.map((item, index) => (
          <Area
            key={seriesKeys[index]}
            type="linear"
            dataKey={seriesKeys[index]}
            name={item.name}
            stroke={COLORS[index % COLORS.length]}
            fill={COLORS[index % COLORS.length]}
            fillOpacity={0.18}
          />
        ))}
      </AreaChart>
    );
  } else if (horizontal) {
    chart = (
      <BarChart data={data} layout="vertical" margin={MARGIN} barGap={2}>
        <CartesianGrid strokeDasharray="3 3" stroke="#EAECF0" horizontal={false} />
        <XAxis type="number" allowDecimals={fractions} tick={TICK} tickFormatter={amount} />
        <YAxis type="category" dataKey="name" tick={TICK} tickFormatter={(v) => short(v)} width={nameWidth} interval={0} />
        <Tooltip formatter={amount} />
        {series.length > 1 && LEGEND}
        {series.map((item, index) => (
          <Bar key={seriesKeys[index]} dataKey={seriesKeys[index]} name={item.name} fill={COLORS[index % COLORS.length]}
            radius={[0, 4, 4, 0]} maxBarSize={22} />
        ))}
      </BarChart>
    );
  } else {
    chart = (
      <BarChart data={data} barGap={2} margin={MARGIN}>
        {axes}
        {series.map((item, index) => (
          <Bar
            key={seriesKeys[index]}
            dataKey={seriesKeys[index]}
            name={item.name}
            fill={COLORS[index % COLORS.length]}
            radius={[4, 4, 0, 0]}
          />
        ))}
      </BarChart>
    );
  }

  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-3">
      {title && <div className="mb-2 text-xs font-bold text-[#344054]">{title}</div>}
      <div role="img" aria-label={title || "চার্ট"} className="w-full"
        style={{ height: horizontal ? Math.max(180, 56 + labels.length * (14 + 16 * series.length)) : 256 }}>
        <ResponsiveContainer width="100%" height="100%">
          {chart}
        </ResponsiveContainer>
      </div>
      <details className="mt-1 text-[11px] text-[#475467]">
        <summary className="cursor-pointer font-bold">সংখ্যায় দেখুন</summary>
        <div className="mt-1 max-h-56 overflow-auto">
          <table className="w-full text-left">
            <thead><tr><th className="pr-3" />{series.map((item) => <th key={item.name} className="pr-3 font-bold">{item.name}</th>)}</tr></thead>
            <tbody>
              {labels.map((label, row) => (
                <tr key={`${label}-${row}`} className="border-t border-[#EAECF0]">
                  <th scope="row" className="pr-3 font-normal">{label}</th>
                  {series.map((item) => <td key={item.name} className="pr-3 tabular-nums">{amount(item.data?.[row])}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
