import { useEffect, useRef, useState } from "react";
import { exportCalls, getCallAudio, listCalls } from "../../../api/calls.js";
import CallUploadModal from "./CallUploadModal.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import FilterPopover, { FilterField } from "../../../components/FilterPopover.jsx";
import { Card, CallIcon, Empty, ErrorNote, Loading, PeriodPicker, DirectionTag, Person, StatusBadge } from "./callsUi.jsx";
import { DISPOSITION_LABELS, STATUS, bn, btnGhost, clock, dateTime, errText, inputCls, money, num, presetRange, saveBlob, shortDate } from "./callsFormat.js";

const SIZE = 50;
const DEFAULT_PERIOD = "30d"; // the same as CallsPage starts with

/** One shared player for the list: a row's ▶ loads that call's recording and plays it here; another row's ▶ stops the first. */
function useListPlayer() {
  const audio = useRef(null);
  const url = useRef("");
  const want = useRef(null);
  const [state, setState] = useState({ id: null, status: "idle", time: 0, length: 0, error: "" });

  useEffect(() => () => {
    audio.current?.pause();
    if (url.current) URL.revokeObjectURL(url.current);
  }, []);

  function element() {
    if (audio.current) return audio.current;
    const a = new Audio();
    a.preload = "auto";
    a.ontimeupdate = () => setState((s) => ({ ...s, time: a.currentTime, length: Number.isFinite(a.duration) ? a.duration : s.length }));
    a.onended = () => setState((s) => ({ ...s, status: "idle", time: 0 }));
    audio.current = a;
    return a;
  }

  async function toggle(id) {
    const a = element();
    if (state.id === id && state.status === "playing") { a.pause(); setState((s) => ({ ...s, status: "paused" })); return; }
    if (state.id === id && state.status === "paused") {
      try { await a.play(); setState((s) => ({ ...s, status: "playing" })); } catch { setState((s) => ({ ...s, status: "error", error: "চালানো যায়নি" })); }
      return;
    }
    a.pause();
    want.current = id;
    setState({ id, status: "loading", time: 0, length: 0, error: "" });
    try {
      const res = await getCallAudio(id);
      if (want.current !== id) return; // another row was pressed meanwhile
      if (url.current) URL.revokeObjectURL(url.current);
      url.current = URL.createObjectURL(res.data);
      a.src = url.current;
      await a.play();
      setState((s) => (s.id === id ? { ...s, status: "playing" } : s));
    } catch (err) {
      if (want.current !== id) return;
      setState({ id, status: "error", time: 0, length: 0, error: err?.response?.status === 404 ? "রেকর্ডিং ফাইল পাওয়া যায়নি" : "রেকর্ডিং চালানো যায়নি" });
    }
  }

  return { ...state, toggle };
}

function PlayButton({ call, player }) {
  const mine = player.id === call.id;
  const status = mine ? player.status : "idle";
  const icon = status === "loading" ? "ti-loader-2 animate-spin motion-reduce:animate-none" : status === "playing" ? "ti-player-pause" : "ti-player-play";
  return (
    <button type="button" onClick={(e) => { e.stopPropagation(); player.toggle(call.id); }}
      aria-label={status === "playing" ? "রেকর্ডিং থামান" : "রেকর্ডিং শুনুন"} aria-pressed={status === "playing"}
      title={mine && status === "error" ? player.error : status === "playing" ? "থামান" : "রেকর্ডিং শুনুন"}
      className="group flex h-[44px] w-[44px] flex-shrink-0 items-center justify-center rounded-full focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40">
      <span className={`flex h-8 w-8 items-center justify-center rounded-full transition-colors duration-150 ${
        status === "error" ? "bg-[#FEF3F2] text-[#B42318]" : status === "playing" || status === "paused" ? "bg-[#2554C7] text-white" : "bg-[#EEF4FF] text-[#2554C7] group-hover:bg-[#D1E0FF]"}`}>
        <i className={`ti ${status === "error" ? "ti-alert-triangle" : icon} text-[15px]`} aria-hidden="true" />
      </span>
    </button>
  );
}

/** "০:১২ / ২:৪৩" while a row is playing, the error while it failed. */
function PlayTime({ call, player }) {
  if (player.id !== call.id || player.status === "idle" || player.status === "loading") return null;
  if (player.status === "error") return <span className="whitespace-nowrap text-[11px] font-semibold text-[#B42318]" role="status">{player.error}</span>;
  return <span className="whitespace-nowrap font-mono text-[11.5px] tabular-nums text-[#2554C7]" aria-live="off">{clock(player.time)} / {clock(player.length || call.duration_seconds)}</span>;
}

/** কল রেকর্ড: every call (CDR) with filters, search, paging and CSV download. A row opens the call details. */
export default function CallRecords({ access, period, setPeriod, employees, userFilter, setUserFilter, onOpenCall, refreshKey }) {
  const [filters, setFilters] = useState({ status: "", q: "", recording: "", disposition: "", direction: "" });
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [uploading, setUploading] = useState(false);
  const player = useListPlayer();
  // listening needs the "কলের ইতিহাস ও কল রেকর্ড" permission (same rule as the call details)
  const canPlay = (c) => c.recording_available && access.sees_team;

  useEffect(() => { const t = setTimeout(() => setFilters((f) => ({ ...f, q: query })), 350); return () => clearTimeout(t); }, [query]);
  useEffect(() => { setPage(1); }, [period.start, period.end, userFilter, filters]);

  const params = { start: period.start, end: period.end, user_id: userFilter, ...filters };
  const load = () => listCalls({ ...params, page, size: SIZE })
    .then((res) => { setData(res.data); setError(""); })
    .catch((err) => setError(errText(err)));
  useEffect(() => { load(); }, [period.start, period.end, userFilter, filters, page, refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["call_records"], load);

  async function download() {
    setExporting(true);
    try {
      const res = await exportCalls(params);
      saveBlob(res.data, `calls-${period.start}-${period.end}.csv`);
    } catch (err) {
      setError(errText(err, "ডাউনলোড করা যায়নি"));
    } finally {
      setExporting(false);
    }
  }

  const set = (patch) => setFilters((f) => ({ ...f, ...patch }));
  const pages = data ? Math.max(1, Math.ceil(data.total / SIZE)) : 1;
  const cur = access.currency;
  const activeFilters = [period.preset !== DEFAULT_PERIOD, filters.direction, filters.status, filters.disposition, filters.recording, access.sees_team ? userFilter : ""].filter(Boolean).length;
  function resetFilters() {
    setPeriod({ preset: DEFAULT_PERIOD, ...presetRange(DEFAULT_PERIOD) });
    setUserFilter("");
    set({ status: "", recording: "", disposition: "", direction: "" });
  }

  return (
    <div className="space-y-2.5 sm:space-y-3">
      {uploading && (
        <CallUploadModal onClose={() => setUploading(false)}
          onDone={(call) => { setUploading(false); load(); onOpenCall(call.id); }} />
      )}
      <Card>
        {/* search + actions: one row; on phones the buttons are icons only */}
        <div className="flex items-center gap-1.5 sm:flex-wrap sm:gap-2">
          <label className="relative min-w-0 flex-1 sm:basis-[260px]">
            <span className="sr-only">খুঁজুন</span>
            <i className="ti ti-search pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[#98A2B3]" aria-hidden="true" />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="ফোন, অতিথি, কর্মী বা নোট…" className={`${inputCls} pl-9`} />
          </label>
          {/* every filter (period too) in one pop card, as on the other lists (user, 28 Dec 2026) */}
          <FilterPopover iconOnly activeCount={activeFilters} onReset={resetFilters}>
            <FilterField label="সময়কাল"><PeriodPicker value={period} onChange={setPeriod} /></FilterField>
            {access.sees_team && (
              <FilterField label="কর্মী">
                <select aria-label="কর্মী" value={userFilter} onChange={(e) => setUserFilter(e.target.value)} className={inputCls}>
                  <option value="">সব কর্মী</option>
                  {employees.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
                </select>
              </FilterField>
            )}
            <FilterField label="কলের দিক">
              <select aria-label="কলের দিক" value={filters.direction} onChange={(e) => set({ direction: e.target.value })} className={inputCls}>
                <option value="">ইনকামিং + আউটগোয়িং</option>
                <option value="in">↙ শুধু ইনকামিং</option>
                <option value="out">↗ শুধু আউটগোয়িং</option>
              </select>
            </FilterField>
            <FilterField label="অবস্থা">
              <select aria-label="অবস্থা" value={filters.status} onChange={(e) => set({ status: e.target.value })} className={inputCls}>
                <option value="">সব অবস্থা</option>
                <option value="answered">রিসিভ হয়েছে</option>
                <option value="missed">রিসিভ হয়নি</option>
                <option value="failed">ব্যর্থ</option>
              </select>
            </FilterField>
            <FilterField label="ফলাফল">
              <select aria-label="ফলাফল" value={filters.disposition} onChange={(e) => set({ disposition: e.target.value })} className={inputCls}>
                <option value="">সব ফলাফল</option>
                {access.dispositions.map((d) => <option key={d} value={d}>{DISPOSITION_LABELS[d] || d}</option>)}
              </select>
            </FilterField>
            <FilterField label="রেকর্ডিং">
              <select aria-label="রেকর্ডিং" value={filters.recording} onChange={(e) => set({ recording: e.target.value })} className={inputCls}>
                <option value="">রেকর্ডিং সহ / ছাড়া</option>
                <option value="yes">শুধু রেকর্ডিং আছে</option>
              </select>
            </FilterField>
          </FilterPopover>
          <button type="button" onClick={download} disabled={exporting} aria-label="CSV ডাউনলোড" className={`${btnGhost} w-[44px] px-0 sm:w-auto sm:px-3.5`}>
            <i className={`ti ${exporting ? "ti-loader-2 animate-spin motion-reduce:animate-none" : "ti-download"} text-[17px] sm:text-[15px]`} aria-hidden="true" />
            <span className="hidden sm:inline">{exporting ? "তৈরি হচ্ছে…" : "CSV"}</span>
          </button>
          {access.can_call && (
            <button type="button" onClick={() => setUploading(true)} aria-label="রেকর্ডিং আপলোড" className={`${btnGhost} w-[44px] px-0 sm:w-auto sm:px-3.5`} title="মোবাইল / অন্য অ্যাপের কলের রেকর্ডিং আপলোড">
              <i className="ti ti-upload text-[17px] sm:text-[15px]" aria-hidden="true" /><span className="hidden sm:inline">রেকর্ডিং আপলোড</span>
            </button>
          )}
        </div>
        <div className="mt-2 sm:mt-3"><ErrorNote text={error} /></div>
        {/* the period is chosen inside the card: say here which days the list shows */}
        <div className="text-[12px] font-semibold text-[#667085]" aria-live="polite">
          {data && <>মোট {num(data.total)}টি কল · </>}{period.start === period.end ? shortDate(period.start) : `${shortDate(period.start)} – ${shortDate(period.end)}`}
        </div>
        {!data ? <Loading /> : data.items.length === 0 ? <Empty icon="ti-phone-off" text="এই সময়ে / এই ফিল্টারে কোনো কল নেই" /> : (
          <>
            {/* desktop table */}
            <div className="mt-2 hidden overflow-x-auto rounded-xl border border-[#E4E7EC] md:block">
              <table className="w-full border-collapse text-left text-[12.5px]">
                <thead className="bg-[#F9FAFB] text-[11.5px] font-semibold text-[#667085]">
                  <tr>
                    <th scope="col" className="px-3 py-2.5">সময়</th>
                    {access.sees_team && <th scope="col" className="px-3 py-2.5">কর্মী</th>}
                    <th scope="col" className="px-3 py-2.5">অতিথি / নম্বর</th>
                    <th scope="col" className="px-3 py-2.5">অবস্থা</th>
                    <th scope="col" className="px-3 py-2.5 text-right">কথা</th>
                    <th scope="col" className="px-3 py-2.5 text-right">খরচ</th>
                    <th scope="col" className="px-3 py-2.5">ফলাফল</th>
                    <th scope="col" className="px-3 py-2.5">রেকর্ডিং</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((c) => (
                    <tr key={c.id} onClick={() => onOpenCall(c.id)} className="cursor-pointer border-t border-[#F2F4F7] transition-colors duration-150 hover:bg-[#F8FAFF]">
                      <td className="whitespace-nowrap px-3 py-2.5 text-[#475467]">
                        <button type="button" onClick={(e) => { e.stopPropagation(); onOpenCall(c.id); }} className="flex items-center gap-2 text-left hover:text-[#2554C7] focus:outline-none focus-visible:underline">
                          <CallIcon status={c.status} direction={c.direction} size="text-[15px]" />{dateTime(c.started_at)}
                        </button>
                      </td>
                      {access.sees_team && <td className="px-3 py-2.5"><Person name={c.user_name} image={c.user_image} /></td>}
                      <td className="px-3 py-2.5">
                        <div className="font-semibold text-[#101828]">{c.customer_name || "—"}</div>
                        <div className="flex items-center gap-1.5 font-mono text-[11.5px] text-[#667085]">{c.phone} <DirectionTag direction={c.direction} /></div>
                      </td>
                      <td className="px-3 py-2.5"><StatusBadge status={c.status} /></td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right font-mono tabular-nums text-[#101828]">{clock(c.duration_seconds)}</td>
                      <td className="whitespace-nowrap px-3 py-2.5 text-right tabular-nums text-[#101828]">{money(c.cost, cur)}</td>
                      <td className="px-3 py-2.5 text-[#475467]">{DISPOSITION_LABELS[c.disposition] || (c.note ? "নোট আছে" : "—")}</td>
                      <td className="px-2 py-1">
                        {canPlay(c) ? (
                          <div className="flex items-center gap-1"><PlayButton call={c} player={player} /><PlayTime call={c} player={player} /></div>
                        ) : c.recording_available && <i className="ti ti-microphone px-3 text-[#2554C7]" title="রেকর্ডিং আছে" aria-label="রেকর্ডিং আছে" />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {/* phone list: like a phone's call log — the arrow shows direction + status, two short lines */}
            <ul className="-mx-1 mt-1 divide-y divide-[#F2F4F7] md:hidden">
              {data.items.map((c) => {
                const st = STATUS[c.status] || STATUS.failed;
                const extra = [c.disposition && (DISPOSITION_LABELS[c.disposition] || c.disposition), access.sees_team && c.user_name].filter(Boolean).join(" · ");
                return (
                  <li key={c.id} className="flex items-center">
                    <button type="button" onClick={() => onOpenCall(c.id)} aria-label={`${c.customer_name || c.phone} — ${c.direction === "in" ? "ইনকামিং" : "আউটগোয়িং"}, ${st.label}`}
                      className="flex min-h-[52px] min-w-0 flex-1 items-start gap-2.5 rounded-lg px-1 py-2 text-left transition-colors duration-150 active:bg-[#F2F4F7]">
                      <span className="mt-0.5"><CallIcon status={c.status} direction={c.direction} size="text-[17px]" /></span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-baseline justify-between gap-2">
                          <span className="truncate text-[14px] font-semibold text-[#101828]">{c.customer_name || c.phone}</span>
                          <span className="flex-shrink-0 text-[11.5px] text-[#667085]">{dateTime(c.started_at)}</span>
                        </span>
                        <span className="mt-0.5 flex items-center justify-between gap-2 text-[11.5px] text-[#667085]">
                          <span className="min-w-0 truncate">
                            <span className={st.cls.split(" ").find((x) => x.startsWith("text-"))}>{st.label}</span>
                            {extra && <> · {extra}</>}
                            {c.recording_available && !canPlay(c) && <i className="ti ti-microphone ml-1 text-[#2554C7]" aria-label="রেকর্ডিং আছে" />}
                          </span>
                          {player.id === c.id && player.status !== "idle" && player.status !== "loading"
                            ? <span className="flex-shrink-0"><PlayTime call={c} player={player} /></span>
                            : <span className="flex-shrink-0 font-mono tabular-nums text-[#344054]">{clock(c.duration_seconds)} · {money(c.cost, cur)}</span>}
                        </span>
                      </span>
                    </button>
                    {canPlay(c) && <PlayButton call={c} player={player} />}
                  </li>
                );
              })}
            </ul>
            {pages > 1 && (
              <nav className="mt-3 flex items-center justify-between gap-2 border-t border-[#F2F4F7] pt-3" aria-label="পাতা">
                <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className={btnGhost}>
                  <i className="ti ti-chevron-left" aria-hidden="true" />আগের
                </button>
                <span className="text-[12.5px] font-semibold text-[#667085]">পাতা {bn(page)} / {bn(pages)}</span>
                <button type="button" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className={btnGhost}>
                  পরের<i className="ti ti-chevron-right" aria-hidden="true" />
                </button>
              </nav>
            )}
          </>
        )}
      </Card>
    </div>
  );
}
