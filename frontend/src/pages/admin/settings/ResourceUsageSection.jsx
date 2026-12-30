import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { SectionTabs } from "../../../components/SectionHeader.jsx";
import { getResourceUsage } from "../../../api/guest.js";
import { formatDateTime } from "../../../utils/format.js";
import { useRealtime } from "../../../realtime/RealtimeContext.jsx";

const AiModelUsageCard = lazy(() => import("./AiModelUsageCard.jsx")); // the graph library loads only here

const FEATURE_COLORS = {
  users: "#7C3AED",
  guest_profiles: "#0891B2",
  tasks: "#D97706",
  reports: "#DB2777",
  programs: "#2563EB",
  chat: "#059669",
  social: "#4F46E5",
  ai: "#9333EA",
  other: "#667085",
};

function formatBytes(value) {
  if (!Number.isFinite(value) || value <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const index = Math.min(Math.floor(Math.log(value) / Math.log(1024)), units.length - 1);
  const amount = value / (1024 ** index);
  return `${amount >= 10 || index === 0 ? amount.toFixed(0) : amount.toFixed(1)} ${units[index]}`;
}

const bn = (n) => String(n).replace(/\d/g, (d) => "০১২৩৪৫৬৭৮৯"[d]);

function formatCpu(seconds) {
  if (!Number.isFinite(seconds) || seconds <= 0) return "০ সে.";
  if (seconds < 60) return `${bn(seconds < 10 ? seconds.toFixed(1) : Math.round(seconds))} সে.`;
  if (seconds < 3600) return `${bn((seconds / 60).toFixed(1))} মি.`;
  return `${bn((seconds / 3600).toFixed(1))} ঘ.`;
}

function formatCount(n) {
  if (!Number.isFinite(n)) return "০";
  if (n >= 1e6) return `${bn((n / 1e6).toFixed(1))}M`;
  if (n >= 1e3) return `${bn((n / 1e3).toFixed(1))}K`;
  return bn(n);
}

const TABS = [{ key: "server", label: "Storage ও CPU" }, { key: "tokens", label: "টোকেন ব্যবহার" }];
const PERIODS = [[1, "আজ"], [7, "৭ দিন"], [30, "৩০ দিন"]];

export default function ResourceUsageSection({ onBack }) {
  const { connectionState } = useRealtime();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "tokens" ? "tokens" : "server";
  const setTab = (key) => setParams((p) => { if (key === "tokens") p.set("tab", key); else p.delete("tab"); return p; }, { replace: true });
  const [usage, setUsage] = useState(null);
  const [cpu, setCpu] = useState(null);
  const [cpuMeasuredAt, setCpuMeasuredAt] = useState("");
  const latestCpuRef = useRef(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [days, setDays] = useState(7);
  const [reloads, setReloads] = useState(0); // the refresh button also reloads the token graph

  const refresh = useCallback(async () => {
    try {
      const response = await getResourceUsage(days);
      setUsage(response.data);
      if (!latestCpuRef.current) {
        setCpu(response.data);
        setCpuMeasuredAt(response.data.measured_at);
      }
      setError("");
    } catch (requestError) {
      setError(requestError.response?.data?.detail || "Resource usage লোড করা যায়নি। আবার চেষ্টা করুন।");
    } finally {
      setLoading(false);
    }
  }, [days]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    const updateCpuUsage = (event) => {
      const { percent, capacity, available } = event.detail || {};
      const next = {
        cpu_usage_percent: percent,
        cpu_capacity_cores: capacity,
        cpu_usage_available: available,
      };
      latestCpuRef.current = next;
      setCpu(next);
      if (event.detail.timestamp) setCpuMeasuredAt(event.detail.timestamp);
    };
    window.addEventListener("qf:cpu-usage", updateCpuUsage);
    return () => window.removeEventListener("qf:cpu-usage", updateCpuUsage);
  }, []);

  useEffect(() => {
    if (connectionState === "connected") refresh();
  }, [connectionState, refresh]);

  const maxStorage = Math.max(1, ...(usage?.categories || []).map((item) => item.storage_bytes));
  const maxCpu = Math.max(0.001, ...(usage?.categories || []).map((item) => item.cpu_seconds || 0));
  const totalCpu = usage?.cpu_period?.total_seconds || 0;
  const focus = (usage?.categories || []).filter((item) => item.key === "ai" || item.key === "social");

  return (
    <main className="mx-auto max-w-4xl px-3 py-3">
      <button type="button" onClick={onBack} className="back-button mb-4">সেটিংসে ফিরে যান</button>
      <header className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="mt-1 text-xs text-[#667085]">{tab === "tokens"
            ? "AI মডেলে কত টোকেন খরচ হয়েছে: অতিথির উত্তরে, আর কোন ইউজার কোন মডেলে।"
            : "ডেটাবেস, আপলোড ফাইল ও backend-এর CPU — মোট, প্রতিটি অংশের, আর AI এজেন্ট ও ইনবক্সের প্রতিটি কাজের।"}</p>
          <div className="mt-2 inline-flex rounded-lg bg-[#F2F4F7] p-0.5">
            {PERIODS.map(([d, label]) => (
              <button key={d} type="button" onClick={() => setDays(d)}
                className={`rounded-md px-3 py-1 text-xs font-bold ${days === d ? "bg-white text-[#1D3FA8] shadow-sm" : "text-[#475467]"}`}>{label}</button>
            ))}
          </div>
        </div>
        <button type="button" onClick={() => { refresh(); setReloads((n) => n + 1); }} disabled={loading} className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-xs font-bold text-[#344054] disabled:opacity-50">
          {loading ? "লোড হচ্ছে…" : "↻ রিফ্রেশ"}
        </button>
      </header>
      <div className="mb-5 border-b border-[#EAECF0] pb-3"><SectionTabs items={TABS} value={tab} onChange={setTab} label="Resource ব্যবহারের অংশ" /></div>

      {error && <div role="alert" className="mb-4 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">{error}</div>}

      {tab === "server" && usage && (
        <>
          <section className="grid gap-3 sm:grid-cols-2">
            <SummaryCard
              icon="ti-database"
              label="মোট project storage"
              value={formatBytes(usage.total_storage_bytes)}
              detail={`Database ${formatBytes(usage.database_bytes)} · Upload ${formatBytes(usage.uploads_bytes)} · Call recording ${formatBytes(usage.call_recordings_bytes)}`}
              tone="#EEF4FF"
              color="#2554C7"
            />
            <CpuUsageCard
              percent={cpu?.cpu_usage_percent}
              capacity={cpu?.cpu_capacity_cores}
              available={cpu?.cpu_usage_available}
            />
          </section>

          {focus.map((item) => (
            <FocusCard key={item.key} item={item} totalCpu={totalCpu} color={FEATURE_COLORS[item.key]} />
          ))}

          <section className="mt-5 rounded-xl border border-[#E4E7EC] bg-white p-4 sm:p-5">
            <div className="mb-4">
              <h2 className="text-sm font-bold text-[#101828]">Feature অনুযায়ী ব্যবহার</h2>
              <p className="mt-1 text-[11px] leading-relaxed text-[#667085]">
                Storage: PostgreSQL table ও upload ফাইলের মাপ। CPU: বেছে নেওয়া সময়ে প্রতিটি অংশের কাজে backend যত CPU সময় খরচ করেছে
                (মোট {formatCpu(totalCpu)}){usage.cpu_period?.measuring_since ? ` — মাপা শুরু ${usage.cpu_period.measuring_since}` : " — মাপা এইমাত্র শুরু হয়েছে"}।
              </p>
            </div>

            <div className="space-y-4">
              {usage.categories.map((item) => {
                const color = FEATURE_COLORS[item.key] || FEATURE_COLORS.other;
                return (
                  <article key={item.key} className="rounded-lg border border-[#EAECF0] p-3">
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-bold text-[#344054]">{item.label}</h3>
                    </div>
                    <MetricBar label="Storage" value={formatBytes(item.storage_bytes)} percent={(item.storage_bytes / maxStorage) * 100} color={color} />
                    <MetricBar label="CPU" value={formatCpu(item.cpu_seconds || 0)} percent={((item.cpu_seconds || 0) / maxCpu) * 100} color={color} />
                  </article>
                );
              })}
            </div>
          </section>

          <p className="mt-3 text-[10px] leading-relaxed text-[#667085]">
            {connectionState === "connected" ? "লাইভ CPU stream চালু" : "CPU লাইভ stream সংযোগের অপেক্ষায়"} · সর্বশেষ মাপ: {formatDateTime(cpuMeasuredAt || usage.measured_at)}। CPU শতাংশ backend container-এর বরাদ্দকৃত CPU ক্ষমতার তুলনায়; প্রতি সেকেন্ডে নতুন মাপ পাঠানো হয়।
          </p>
        </>
      )}
      {tab === "tokens" && (
        <>
          {usage?.ai_model && <GuestReplyTokens model={usage.ai_model} days={days} />}
          {/* its own request: shows even when the storage / CPU report fails */}
          <Suspense fallback={<div className="mt-5 h-40 animate-pulse rounded-xl bg-[#F2F4F7]" />}>
            <AiModelUsageCard days={days} reloads={reloads} />
          </Suspense>
        </>
      )}
      {tab === "server" && !usage && loading && <div className="rounded-xl border border-[#E4E7EC] bg-white p-8 text-center text-sm text-[#667085]">Resource usage লোড হচ্ছে…</div>}
    </main>
  );
}

/** What the AI answers to guests cost, in tokens. */
function GuestReplyTokens({ model, days }) {
  return (
    <section className="rounded-xl border border-[#E9D7FE] bg-white p-4 sm:p-5">
      <h2 className="mb-3 flex items-center gap-2 text-sm font-bold text-[#101828]"><i className="ti ti-messages text-[#7C3AED]" aria-hidden="true" />অতিথিকে AI-এর উত্তর (শেষ {bn(days)} দিন)</h2>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[["অতিথিকে উত্তর", model.replies], ["AI মডেলে কল", model.model_calls], ["পাঠানো টোকেন", model.input_tokens], ["উত্তরের টোকেন", model.output_tokens]].map(([label, n]) => (
          <div key={label} className="rounded-lg bg-[#FAF5FF] px-2.5 py-2">
            <p className="text-[10px] text-[#667085]">{label}</p>
            <p className="text-base font-black tabular-nums text-[#6B21A8]">{formatCount(n || 0)}</p>
          </div>
        ))}
      </div>
      <p className="mt-2 text-[10px] leading-relaxed text-[#667085]">
        AI মডেল চলে AI কোম্পানির সার্ভারে, তাই তার খরচ টোকেনে গোনা হয়{model.cached_tokens ? ` (cache থেকে ${formatCount(model.cached_tokens)} টোকেন)` : ""}। এই সার্ভারের নিজের কাজের CPU আছে Storage ও CPU ট্যাবে।
      </p>
    </section>
  );
}

/** AI এজেন্ট / ইনবক্স: CPU per task and storage per part. */
function FocusCard({ item, totalCpu, color }) {
  const maxTask = Math.max(0.001, ...item.tasks.map((t) => t.cpu_seconds));
  const maxPart = Math.max(1, ...item.parts.map((p) => p.storage_bytes));
  const share = totalCpu > 0 ? Math.round(((item.cpu_seconds || 0) / totalCpu) * 100) : 0;
  return (
    <section className="mt-5 rounded-xl border bg-white p-4 sm:p-5" style={{ borderColor: `${color}55` }}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-bold text-[#101828]">
          <i className={`qf-tone ti ${item.key === "ai" ? "ti-robot" : "ti-messages"}`} style={{ "--tone": color }} aria-hidden="true" />{item.label}
        </h2>
        <span className="text-[11px] text-[#667085]">
          CPU {formatCpu(item.cpu_seconds || 0)} (মোটের {bn(share)}%) · Storage {formatBytes(item.storage_bytes)} · {formatCount(item.calls || 0)}টি কাজ
        </span>
      </div>
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <p className="mb-1 text-xs font-bold text-[#344054]">কোন কাজে কত CPU</p>
          {item.tasks.length === 0 ? <p className="text-[11px] text-[#98A2B3]">এই সময়ে এখনো কিছু মাপা হয়নি।</p> : item.tasks.slice(0, 10).map((t) => (
            <div key={t.key} className="mt-1.5">
              <div className="flex justify-between gap-2 text-[11px]">
                <span className="truncate text-[#344054]" title={t.label}>{t.label}</span>
                <span className="shrink-0 tabular-nums text-[#667085]">{formatCpu(t.cpu_seconds)} · {formatCount(t.calls)} বার</span>
              </div>
              <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-[#F2F4F7]">
                <div className="h-full rounded-full" style={{ width: `${Math.max(2, (t.cpu_seconds / maxTask) * 100)}%`, background: color }} />
              </div>
            </div>
          ))}
        </div>
        <div>
          <p className="mb-1 text-xs font-bold text-[#344054]">কোন ডেটায় কত জায়গা</p>
          {item.parts.map((p) => (
            <div key={p.key} className="mt-1.5">
              <div className="flex justify-between gap-2 text-[11px]">
                <span className="truncate text-[#344054]" title={p.label}>{p.label}</span>
                <span className="shrink-0 tabular-nums text-[#667085]">{formatBytes(p.storage_bytes)}</span>
              </div>
              <div className="mt-0.5 h-1.5 overflow-hidden rounded-full bg-[#F2F4F7]">
                <div className="h-full rounded-full opacity-70" style={{ width: `${p.storage_bytes ? Math.max(2, (p.storage_bytes / maxPart) * 100) : 0}%`, background: color }} />
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function CpuUsageCard({ percent, capacity, available }) {
  const measured = available && Number.isFinite(percent);
  const value = measured ? Math.max(0, Math.min(100, percent)) : null;
  const color = value >= 80 ? "#D92D20" : value >= 60 ? "#D97706" : "#067647";
  return (
    <article className="rounded-xl border border-[#E4E7EC] bg-white p-4">
      <div className="flex items-center gap-2">
        <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-[#ECFDF3] text-[#067647]">
          <i className="ti ti-cpu" aria-hidden="true" />
        </span>
        <span className="text-xs font-bold text-[#667085]">বর্তমান backend CPU ব্যবহার</span>
      </div>
      <div className="mt-3 flex items-baseline gap-1">
        <span className="text-2xl font-black tabular-nums text-[#101828]">
          {measured ? `${value.toFixed(1)}%` : "মাপ নেওয়া হচ্ছে"}
        </span>
      </div>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-[#F2F4F7]" role="meter" aria-label="Backend CPU ব্যবহার" aria-valuemin={0} aria-valuemax={100} aria-valuenow={value ?? 0}>
        <div className="h-full rounded-full transition-[width] duration-500" style={{ width: `${value ?? 0}%`, backgroundColor: color }} />
      </div>
      <div className="mt-2 text-[10px] leading-relaxed text-[#667085]">
        {measured
          ? `Backend container-এর বরাদ্দকৃত ${capacity} CPU core-এর মধ্যে ব্যবহার`
          : available
            ? "পরবর্তী sample এলে বর্তমান ব্যবহার দেখা যাবে।"
            : "এই container-এর CPU usage পড়া যাচ্ছে না।"}
      </div>
    </article>
  );
}

function SummaryCard({ icon, label, value, detail, tone, color }) {
  return (
    <article className="rounded-xl border border-[#E4E7EC] bg-white p-4">
      <div className="flex items-center gap-2">
        <span className="qf-tone qf-tone-chip flex h-9 w-9 items-center justify-center rounded-lg" style={{ "--tone": color, "--tone-bg": tone }}>
          <i className={`ti ${icon}`} aria-hidden="true" />
        </span>
        <span className="text-xs font-bold text-[#667085]">{label}</span>
      </div>
      <div className="mt-3 text-2xl font-black text-[#101828]">{value}</div>
      <div className="mt-1 text-[10px] leading-relaxed text-[#667085]">{detail}</div>
    </article>
  );
}

function MetricBar({ label, value, percent, color }) {
  return (
    <div className="mt-2 grid grid-cols-[54px_minmax(0,1fr)_auto] items-center gap-2">
      <span className="text-[10px] text-[#667085]">{label}</span>
      <div className="h-2 overflow-hidden rounded-full bg-[#F2F4F7]">
        <div className="h-full rounded-full transition-[width]" style={{ width: `${Math.max(percent ? 2 : 0, Math.min(percent, 100))}%`, background: color }} />
      </div>
      <span className="min-w-[66px] text-right text-[10px] font-bold tabular-nums text-[#344054]">{value}</span>
    </div>
  );
}
