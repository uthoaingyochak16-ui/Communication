import { useEffect, useState } from "react";
import { getLiveCalls } from "../../../api/calls.js";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { Card, Empty, ErrorNote, Loading, DirectionTag } from "./callsUi.jsx";
import { bn, clock, errText, timeOnly } from "./callsFormat.js";

const GROUPS = [
  { state: "talking", title: "এখন কথা বলছেন", tone: "text-[#107569]" },
  { state: "waiting", title: "অপেক্ষায় আছেন", tone: "text-[#B54708]" },
  { state: "ringing", title: "রিং হচ্ছে", tone: "text-[#475467]" },
];

/** Who with whom / who waits for whom. */
function LiveLine({ c }) {
  const name = "text-[14.5px] font-semibold text-[#101828]";
  if (c.state === "waiting") {
    return (
      <span className="block text-[13px] leading-5 text-[#475467]">
        <b className={name}>{c.waiter}</b> অপেক্ষায় — <b className={name}>{c.holders.join(", ")}</b>{" "}
        {c.on_hold ? "অপেক্ষায় রেখেছেন" : "অন্য কলে কথা বলছেন"}
      </span>
    );
  }
  const [from, to] = c.state === "ringing" && c.direction === "in" ? [c.other_name, c.user_name] : [c.user_name, c.other_name];
  return (
    <span className="block text-[13px] leading-5 text-[#475467]">
      <b className={name}>{from}</b> <i className={`ti ${c.state === "talking" ? "ti-arrows-left-right" : "ti-arrow-right"} text-[14px]`} aria-hidden="true" />
      <span className="sr-only">{c.state === "talking" ? "কথা বলছেন" : "কল করছেন"}</span> <b className={name}>{to}</b>
    </span>
  );
}

/** লাইভ কল: calls running right now (talking / waiting / ringing), refreshed by realtime events and every 15 s. */
export default function CallLive({ onOpenCall }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loadedAt, setLoadedAt] = useState(Date.now());
  const [tick, setTick] = useState(Date.now());

  const load = () => getLiveCalls()
    .then((res) => { setData(res.data); setLoadedAt(Date.now()); setError(""); })
    .catch((err) => setError(errText(err)));
  useEffect(() => {
    load();
    const poll = window.setInterval(() => { if (!document.hidden) load(); }, 15000);
    const timer = window.setInterval(() => setTick(Date.now()), 1000);
    return () => { window.clearInterval(poll); window.clearInterval(timer); };
  }, []);
  useRealtimeRefresh(["call_records"], load);

  if (!data) return error ? <ErrorNote text={error} /> : <Loading />;
  const extra = Math.max(0, Math.floor((tick - loadedAt) / 1000));
  return (
    <Card title={`এখন চলছে (${bn(data.items.length)})`} icon="ti-broadcast"
      action={<span className="flex items-center gap-1.5 text-[11.5px] text-[#667085]">
        <span className="relative flex h-2 w-2" aria-hidden="true">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[#12B76A] opacity-60 motion-reduce:animate-none" />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-[#12B76A]" />
        </span>
        সরাসরি আপডেট
      </span>}>
      <ErrorNote text={error} />
      {data.items.length === 0 ? <Empty icon="ti-phone-pause" text="এই মুহূর্তে কেউ কলে নেই" /> : (
        <div className="space-y-4" aria-live="polite">
          {GROUPS.map(({ state, title, tone }) => {
            const rows = data.items.filter((c) => c.state === state);
            if (!rows.length) return null;
            return (
              <section key={state}>
                <h3 className={`mb-1 text-[13px] font-bold ${tone}`}>{title} ({bn(rows.length)})</h3>
                <ul className="divide-y divide-[#EAECF0] overflow-hidden rounded-xl border border-[#E4E7EC]">
                  {rows.map((c) => (
                    <li key={c.id}>
                      <button type="button" onClick={() => onOpenCall(c.id)}
                        className="flex min-h-[56px] w-full items-center justify-between gap-3 px-3 py-2.5 text-left transition-colors duration-150 hover:bg-[#FAFBFF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2554C7]/40">
                        <span className="min-w-0">
                          <LiveLine c={c} />
                          <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[12px] text-[#667085]">
                            <DirectionTag direction={c.direction} />
                            {c.other_name !== c.phone && <span className="font-mono">{c.phone}</span>}
                            <span>শুরু {timeOnly(c.started_at)}</span>
                          </span>
                        </span>
                        <span className={`flex-none font-mono text-[20px] font-semibold leading-none tabular-nums ${tone}`} aria-label="সময়">
                          {clock(c.elapsed_seconds + extra)}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
        </div>
      )}
      <p className="mt-3 text-[11.5px] text-[#98A2B3]">
        ব্রাউজার বন্ধ হয়ে গেলে কলের শেষ খবর আসে না — এমন কল ৩ ঘণ্টা পরে নিজে থেকে “ব্যর্থ” দেখায়।
      </p>
    </Card>
  );
}
