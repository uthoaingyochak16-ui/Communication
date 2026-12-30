import { useEffect, useState } from "react";
import { formatDate } from "../utils/format.js";
import { localDate } from "../utils/localTime.js";

function formatHours(value) {
  const minutes = Math.round(Number(value || 0) * 60);
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return `${hours}ঘ ${rest}মি`;
}

export const CATEGORY_LABELS = {
  Excellent: "চমৎকার",
  "Very Good": "খুব ভালো",
  Good: "ভালো",
  "Needs Improvement": "উন্নতি দরকার",
  Poor: "দুর্বল",
};

function MetricBar({ label, value, color = "#2554C7" }) {
  const safeValue = Math.max(0, Math.min(100, Number(value || 0)));
  return (
    <div>
      <div className="mb-1 flex justify-between text-[10px] font-semibold text-[#667085]">
        <span>{label}</span>
        <span>{safeValue}%</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-[#EAECF0]">
        <div className="h-full rounded-full transition-all duration-500" style={{ width: `${safeValue}%`, backgroundColor: color }} />
      </div>
    </div>
  );
}

export default function PerformanceCharts({ summary, trend = [] }) {
  const chartTrend = trend.length > 31 ? trend.slice(-31) : trend;
  const todayKey = localDate();
  const containsToday = trend.some((day) => day.date === todayKey);
  const defaultSelectedDate = containsToday ? todayKey : trend[trend.length - 1]?.date || "";
  const [selectedDate, setSelectedDate] = useState(defaultSelectedDate);

  useEffect(() => {
    setSelectedDate(defaultSelectedDate);
  }, [defaultSelectedDate]);

  const selectedDay = trend.find((day) => day.date === selectedDate) || trend[trend.length - 1] || {};
  const selectedIsToday = selectedDay.date === todayKey;
  const selectedLabel = selectedIsToday
    ? "আজ"
    : selectedDay.date
      ? formatDate(`${selectedDay.date}T00:00:00`)
      : "নির্বাচিত দিন";
  const rawMaxHours = Math.max(
    1,
    ...chartTrend.map((day) => Math.max(Number(day.active_hours || 0), Number(day.productive_hours || 0))),
  );
  const hourStep = rawMaxHours <= 8 ? 2 : rawMaxHours <= 20 ? 5 : rawMaxHours <= 40 ? 10 : 20;
  const maxHours = Math.ceil(rawMaxHours / hourStep) * hourStep;
  const tickStep = chartTrend.length > 20 ? 5 : chartTrend.length > 10 ? 2 : 1;
  const chartWidth = 600;
  const chartHeight = 170;
  const plotTop = 12;
  const plotBottom = 132;
  const plotLeft = 48;
  const plotRight = chartWidth - 24;
  // column chart: one slot per day, the two columns (active / productive) side by side
  const slot = (plotRight - plotLeft) / Math.max(1, chartTrend.length);
  const barW = Math.max(3, Math.min(16, slot * 0.34));
  const slotX = (index) => plotLeft + slot * (index + 0.5);
  const pointY = (value) => plotTop + (1 - Math.min(Number(value || 0), maxHours) / maxHours) * (plotBottom - plotTop);
  const barH = (value) => Math.max(Number(value || 0) > 0 ? 1.5 : 0, plotBottom - pointY(value));
  const weeklyActive = trend.reduce((total, day) => total + Number(day.active_hours || 0), 0);
  const weeklyProductive = trend.reduce((total, day) => total + Number(day.productive_hours || 0), 0);
  const score = Math.max(0, Math.min(100, Number(summary.performance_score || 0)));

  return (
    <div className="mb-5 grid grid-cols-1 gap-3 lg:grid-cols-12">
      <section className="min-w-0 rounded-xl border border-[#DCE4F2] bg-white p-4 shadow-sm lg:col-span-9">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-black text-[#101828]">কাজের সময়</h2>
            <p className="text-[10px] text-[#667085]">সক্রিয় সময় বনাম রেকর্ড করা কার্যকর সময়</p>
          </div>
          <div className="flex gap-3 text-[9px] font-semibold text-[#667085]">
            <span className="flex items-center gap-1"><i className="h-2 w-2 rounded-sm bg-[#2554C7]" /> সক্রিয়</span>
            <span className="flex items-center gap-1"><i className="h-2 w-2 rounded-sm bg-[#33B78B]" /> কার্যকর</span>
          </div>
        </div>

        <div className="mb-4 grid grid-cols-2 gap-3 rounded-lg bg-[#F7F9FC] p-3">
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wide text-[#667085]">{selectedLabel} সক্রিয়</div>
            <div className="mt-0.5 text-xl font-black text-[#17368F]">{formatHours(selectedDay.active_hours ?? 0)}</div>
          </div>
          <div>
            <div className="text-[10px] font-semibold uppercase tracking-wide text-[#667085]">{selectedLabel} প্রকৃত কাজ</div>
            <div className="mt-0.5 text-xl font-black text-[#027A48]">{formatHours(selectedDay.productive_hours ?? 0)}</div>
          </div>
          <div className="text-[10px] text-[#667085]">মোট সক্রিয়: <b className="text-[#344054]">{formatHours(weeklyActive)}</b></div>
          <div className="text-[10px] text-[#667085]">মোট কার্যকর: <b className="text-[#344054]">{formatHours(weeklyProductive)}</b></div>
        </div>

        <div className="max-w-full overflow-x-auto">
          <svg viewBox={`0 0 ${chartWidth} ${chartHeight}`} className="h-48 min-w-[560px] w-full" role="img" aria-label="সক্রিয় ও কার্যকর সময়ের কলাম চার্ট">
            {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
              const y = plotTop + ratio * (plotBottom - plotTop);
              const value = maxHours * (1 - ratio);
              return (
                <g key={ratio}>
                  <line x1={plotLeft} x2={plotRight} y1={y} y2={y} stroke="#E4E7EC" strokeWidth="1" />
                  <text x={plotLeft - 8} y={y + 3} textAnchor="end" fontSize="9" fontWeight="700" fill="#667085">{value}ঘ</text>
                </g>
              );
            })}
            <line x1={plotLeft} x2={plotLeft} y1={plotTop} y2={plotBottom} stroke="#98A2B3" strokeWidth="1.2" />
            {chartTrend.map((day, index) => {
              const selected = day.date === selectedDay.date;
              const showTick = index % tickStep === tickStep - 1 || index === chartTrend.length - 1;
              const dayNumber = Number(day.date.slice(8, 10));
              return (
                <g key={day.date} onClick={() => setSelectedDate(day.date)} className="cursor-pointer">
                  {selected && <rect x={slotX(index) - slot / 2 + 1} y={plotTop} width={slot - 2} height={plotBottom - plotTop} rx="3" fill="#EEF4FF" />}
                  <rect x={slotX(index) - barW - 0.75} y={plotBottom - barH(day.active_hours)} width={barW} height={barH(day.active_hours)} rx="2" fill="#2554C7" opacity={selected ? 1 : 0.85} />
                  <rect x={slotX(index) + 0.75} y={plotBottom - barH(day.productive_hours)} width={barW} height={barH(day.productive_hours)} rx="2" fill="#33B78B" opacity={selected ? 1 : 0.85} />
                  {selected && (
                    <text x={slotX(index)} y={Math.max(plotTop + 8, pointY(Math.max(day.active_hours || 0, day.productive_hours || 0)) - 5)} textAnchor="middle" fontSize="9" fontWeight="800" fill="#17368F">
                      {formatHours(day.active_hours)} / {formatHours(day.productive_hours)}
                    </text>
                  )}
                  <rect x={slotX(index) - slot / 2} y={plotTop} width={slot} height={plotBottom - plotTop} fill="transparent">
                    <title>{`${day.date}: সক্রিয় ${formatHours(day.active_hours)}, কার্যকর ${formatHours(day.productive_hours)}`}</title>
                  </rect>
                  {showTick && <text x={slotX(index)} y="153" textAnchor="middle" fontSize="10" fontWeight="700" fill={selected ? "#17368F" : "#667085"}>{dayNumber}</text>}
                </g>
              );
            })}
            <text x={chartWidth / 2} y="168" textAnchor="middle" fontSize="10" fontWeight="700" fill="#667085">তারিখ</text>
          </svg>
        </div>
      </section>

      <section className="min-w-0 rounded-xl border border-[#DCE4F2] bg-white p-4 shadow-sm lg:col-span-3">
        <h2 className="text-sm font-black text-[#101828]">পারফরম্যান্স স্কোর</h2>
        <div className="my-4 flex justify-center">
          <div
            className="flex h-32 w-32 items-center justify-center rounded-full"
            style={{ background: `conic-gradient(#2554C7 ${score * 3.6}deg, #EAECF0 0deg)` }}
          >
            <div className="flex h-24 w-24 flex-col items-center justify-center rounded-full bg-white">
              <span className="text-3xl font-black text-[#17368F]">{score}</span>
              <span className="text-[9px] font-bold uppercase text-[#667085]">{CATEGORY_LABELS[summary.performance_category] || summary.performance_category}</span>
            </div>
          </div>
        </div>
        <div className="space-y-2.5">
          <MetricBar label="আগ্রহে রূপান্তর" value={summary.interest_conversion_rate} />
          <MetricBar label="যোগদানে রূপান্তর" value={summary.join_conversion_rate} color="#7F56D9" />
          <MetricBar label="ফলোআপ সম্পন্ন" value={summary.followup_completion_rate} color="#33B78B" />
          <MetricBar label="সাড়ার হার" value={summary.response_rate} color="#F79009" />
        </div>
      </section>
    </div>
  );
}
