import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { addCallContact, addCallTag, getCallAudio, getNumberHistory, listCallTags, listRecents, removeCallTag } from "../../../api/calls.js";
import CallButton from "../../../components/CallButton.jsx";
import FilterPopover, { FilterField } from "../../../components/FilterPopover.jsx";
import ProfileAvatar from "../../../components/ProfileAvatar.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import useIsMobile from "../../../hooks/useIsMobile.js";
import DialPad from "./DialPad.jsx";
import { Empty, ErrorNote, Loading } from "./callsUi.jsx";
import { DISPOSITION_LABELS, bn, btnGhost, btnPrimary, clock, errText, inputCls, talkTime, timeOnly } from "./callsFormat.js";

const FILTERS = [["", "সব"], ["missed", "মিসড"], ["incoming", "ইনকামিং"], ["outgoing", "আউটগোয়িং"], ["declined", "কেটে দেওয়া"]];

const KINDS = {
  incoming: { label: "ইনকামিং", icon: "ti-phone-incoming", color: "#027A48" },
  outgoing: { label: "আউটগোয়িং", icon: "ti-phone-outgoing", color: "#2554C7" },
  missed: { label: "মিসড কল", icon: "ti-phone-x", color: "#B42318" },
  declined: { label: "কেটে দেওয়া", icon: "ti-phone-off", color: "#B54708" },
  unanswered: { label: "ধরেননি", icon: "ti-phone-outgoing", color: "#667085" },
  failed: { label: "কল যায়নি", icon: "ti-phone-x", color: "#667085" },
  live: { label: "এখন চলছে", icon: "ti-phone-call", color: "#107569" },
};
const kindLabel = (c) => (c.kind === "declined" ? (c.direction === "in" ? "আপনি / কর্মী কেটেছেন" : "অতিথি কেটেছেন") : (KINDS[c.kind] || KINDS.failed).label);

function KindIcon({ call }) {
  const k = KINDS[call.kind] || KINDS.failed;
  return <i className={`qf-tone ti ${k.icon} text-[15px]`} style={{ "--tone": k.color }} title={kindLabel(call)} aria-hidden="true" />;
}

function LineBadge({ line }) {
  return (
    <span className="inline-flex max-w-[150px] items-center gap-1 rounded-md bg-[#F2F4F7] px-1.5 py-px text-[11px] font-semibold text-[#475467]">
      <i className={`ti ${line.type === "sim" ? "ti-device-sim" : "ti-headset"} text-[12px]`} aria-hidden="true" /><span className="truncate">{line.label}</span>
    </span>
  );
}

/** "আজ" / "গতকাল" / "১৮ ডিসেম্বর ২০২৬, শুক্রবার" for a YYYY-MM-DD day. */
function dayTitle(day) {
  if (!day) return "তারিখ নেই";
  const d = new Date(`${day}T00:00:00`);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const diff = Math.round((today - d) / 86400000);
  if (diff === 0) return "আজ";
  if (diff === 1) return "গতকাল";
  return d.toLocaleDateString("bn-BD", { day: "numeric", month: "long", year: "numeric", weekday: "long" });
}

const actionCls = "flex min-h-[56px] w-full flex-col items-center justify-center gap-1 rounded-xl text-[12px] font-semibold text-[#344054] transition-colors duration-150 hover:bg-[#E0EAFF] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40 disabled:cursor-not-allowed disabled:opacity-40";

function Action({ icon, label, ...rest }) {
  return <button type="button" className={actionCls} {...rest}><i className={`ti ${icon} text-[20px] text-[#2554C7]`} aria-hidden="true" />{label}</button>;
}

function Tags({ item, labels, onTags }) {
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(request) {
    setBusy(true);
    setError("");
    try {
      onTags((await request).data.tags);
      setText("");
      setAdding(false);
    } catch (err) { setError(errText(err, "ট্যাগ সংরক্ষণ করা যায়নি")); } finally { setBusy(false); }
  }
  const free = labels.filter((l) => !item.tags.includes(l)).slice(0, 6);

  return (
    <div>
      <div className="flex flex-wrap items-center gap-1.5">
        {item.tags.map((label) => (
          <span key={label} className="inline-flex items-center rounded-full bg-[#EEF4FF] pl-3 text-[12px] font-semibold text-[#1D3FA8]">
            {label}
            <button type="button" disabled={busy} onClick={() => run(removeCallTag(item.phone, label))} aria-label={`“${label}” ট্যাগ সরান`}
              className="flex h-[44px] w-9 items-center justify-center rounded-full hover:text-[#B42318] sm:h-8 sm:w-8"><i className="ti ti-x" aria-hidden="true" /></button>
          </span>
        ))}
        {!adding && (
          <button type="button" onClick={() => setAdding(true)} className={btnGhost}><i className="ti ti-tag" aria-hidden="true" />ট্যাগ যোগ</button>
        )}
      </div>
      {adding && (
        <form className="mt-2 space-y-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) run(addCallTag(item.phone, text)); }}>
          <div className="flex gap-2">
            <input autoFocus value={text} maxLength={40} onChange={(e) => setText(e.target.value)} aria-label="ট্যাগের নাম" placeholder="যেমন কোর্সে আগ্রহী" className={inputCls} />
            <button type="submit" disabled={busy || !text.trim()} className={btnPrimary}>যোগ</button>
            <button type="button" onClick={() => setAdding(false)} className={btnGhost}>বাতিল</button>
          </div>
          {free.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {free.map((l) => <button key={l} type="button" disabled={busy} onClick={() => run(addCallTag(item.phone, l))} className={btnGhost}>{l}</button>)}
            </div>
          )}
        </form>
      )}
      <ErrorNote text={error} />
    </div>
  );
}

function ContactForm({ item, onDone, onClose }) {
  const [name, setName] = useState("");
  const [tags, setTags] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onDone((await addCallContact({ phone: item.phone, name, tags: tags.split(",").map((t) => t.trim()).filter(Boolean).slice(0, 10) })).data);
    } catch (err) { setError(errText(err, "সংরক্ষণ করা যায়নি")); setBusy(false); }
  }
  return (
    <form onSubmit={save} className="space-y-2 rounded-xl border border-[#D0D5DD] bg-white p-3">
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="text-[12px] font-semibold text-[#475467]">নাম
          <input autoFocus required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} className={`${inputCls} mt-1`} />
        </label>
        <label className="text-[12px] font-semibold text-[#475467]">ট্যাগ (ঐচ্ছিক, কমা দিয়ে)
          <input value={tags} onChange={(e) => setTags(e.target.value)} className={`${inputCls} mt-1`} />
        </label>
      </div>
      <ErrorNote text={error} />
      <div className="flex justify-end gap-2">
        <button type="button" onClick={onClose} className={btnGhost}>বাতিল</button>
        <button type="submit" disabled={busy || !name.trim()} className={btnPrimary}>{busy ? "সংরক্ষণ হচ্ছে…" : "কন্টাক্ট সেভ করুন"}</button>
      </div>
    </form>
  );
}

/** What a caller said to the auto voice (outside office hours): played right in the list. */
function Message({ call }) {
  const [url, setUrl] = useState("");
  const [state, setState] = useState("");
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  const play = () => {
    setState("খুলছে…");
    getCallAudio(call.id).then((r) => setUrl(URL.createObjectURL(r.data))).catch(() => setState("শোনা গেল না — আবার চাপুন"));
  };
  if (url) return <audio controls autoPlay src={url} className="h-[44px] w-full max-w-md" aria-label="রেখে যাওয়া বার্তা" />;
  return (
    <button type="button" onClick={play} className={btnGhost}>
      <i className="ti ti-player-play" aria-hidden="true" />{state || `বার্তা শুনুন · ${timeOnly(call.started_at)}`}
    </button>
  );
}

function CallLine({ call, showUser, showDate, onOpen }) {
  const day = call.started_at?.slice(0, 10);
  return (
    <li>
      <button type="button" onClick={() => onOpen(call.id)} className="flex min-h-[48px] w-full items-center gap-3 rounded-lg px-2 py-1.5 text-left hover:bg-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40">
        <KindIcon call={call} />
        <span className="min-w-0 flex-1">
          <span className="block text-[13px] font-semibold text-[#101828]">{showDate && `${dayTitle(day)}, `}{timeOnly(call.started_at)}</span>
          <span className="block truncate text-[12px] text-[#667085]">
            {[kindLabel(call), showUser && call.user_name, DISPOSITION_LABELS[call.disposition], call.note].filter(Boolean).join(" · ")}
          </span>
        </span>
        {call.recording_available && <i className="ti ti-microphone text-[#2554C7]" title="রেকর্ডিং আছে" aria-label="রেকর্ডিং আছে" />}
        <span className="text-[12px] tabular-nums text-[#475467]">{call.duration_seconds ? clock(call.duration_seconds) : "—"}</span>
      </button>
    </li>
  );
}

function History({ phone, showUser, onOpen, version }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let alive = true;
    getNumberHistory(phone).then((r) => alive && setData(r.data)).catch((e) => alive && setError(errText(e)));
    return () => { alive = false; };
  }, [phone, version]);
  if (error) return <ErrorNote text={error} />;
  if (!data) return <p className="px-2 py-3 text-[12.5px] text-[#667085]" role="status">লোড হচ্ছে…</p>;
  return (
    <div>
      <p className="px-2 text-[12px] font-semibold text-[#475467]">
        এই নম্বরে মোট {bn(data.total)}টি কল · কথা {talkTime(data.talk_seconds)}
        {data.total > data.items.length && ` · শেষ ${bn(data.items.length)}টি দেখানো হচ্ছে`}
      </p>
      <ul className="mt-1 max-h-80 overflow-y-auto">
        {data.items.map((c) => <CallLine key={c.id} call={c} showUser={showUser} showDate onOpen={onOpen} />)}
      </ul>
    </div>
  );
}

function Entry({ item, open, onToggle, access, labels, onOpenCall, onChanged, onError, version }) {
  const [history, setHistory] = useState(false);
  const [saving, setSaving] = useState(false);
  const latest = item.calls[0];
  const missed = latest.kind === "missed";
  const title = item.name || item.phone || "অজানা নম্বর";
  const canCall = access.can_call && item.callable;
  const panel = `recent-${item.id}`;

  return (
    <li className={`rounded-2xl transition-colors duration-150 ${open ? "bg-[#F5F8FF]" : "hover:bg-[#F9FAFB]"}`}>
      <div className="flex items-center gap-1 pr-1 sm:pr-2">
        <button type="button" onClick={onToggle} aria-expanded={open} aria-controls={panel}
          className="flex min-h-[72px] min-w-0 flex-1 items-center gap-3 rounded-2xl px-2 py-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[#2554C7]/40 sm:px-3">
          {item.contact ? <ProfileAvatar name={item.name} imageUrl={item.contact.image} className="h-11 w-11" />
            : <span className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full bg-[#E4E7EC] text-[#475467]"><i className="ti ti-user text-[20px]" aria-hidden="true" /></span>}
          <span className="min-w-0 flex-1">
            <span className="flex items-baseline gap-1.5">
              <span className={`truncate text-[15px] font-semibold ${missed ? "text-[#B42318]" : "text-[#101828]"}`}>{title}</span>
              {item.count > 1 && <span className={`flex-shrink-0 text-[13px] ${missed ? "text-[#B42318]" : "text-[#667085]"}`} aria-label={`${bn(item.count)} বার`}>({bn(item.count)})</span>}
            </span>
            <span className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 text-[12px] text-[#667085]">
              <span className="flex items-center gap-0.5">{item.calls.slice(0, 3).map((c) => <KindIcon key={c.id} call={c} />)}</span>
              <span>{kindLabel(latest)}</span>
              {item.name && <span className="font-mono">{item.phone}</span>}
              <LineBadge line={item.line} />
              {access.sees_team && item.user_name && <span className="truncate">· কর্মী: {item.user_name}</span>}
            </span>
            {item.tags.length > 0 && !open && (
              <span className="mt-1 flex flex-wrap gap-1">
                {item.tags.map((t) => <span key={t} className="rounded-full bg-[#EEF4FF] px-2 py-px text-[11px] font-semibold text-[#1D3FA8]">{t}</span>)}
              </span>
            )}
          </span>
          <span className="flex-shrink-0 self-start pt-1.5 text-right text-[12px] tabular-nums text-[#667085]">
            {timeOnly(latest.started_at)}
            {latest.duration_seconds > 0 && (
              <span className="mt-0.5 block text-[13px] font-semibold text-[#101828]" title="কতক্ষণ কথা হয়েছে">
                <span className="sr-only">কথা হয়েছে </span>{talkTime(latest.duration_seconds)}
              </span>
            )}
          </span>
        </button>
        {canCall && !open && (
          <CallButton phone={item.phone} name={item.name} customerId={item.contact?.id} onError={onError} label={`${title}-কে কল করুন`}
            className="flex h-[44px] w-[44px] items-center justify-center rounded-full text-[0px] text-[#027A48] [&>svg]:h-5 [&>svg]:w-5 hover:bg-[#ECFDF3] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40 disabled:opacity-40" />
        )}
      </div>

      {item.calls.some((c) => c.message) && (
        <div className="flex flex-wrap gap-2 pb-2 pl-[64px] pr-2">{item.calls.filter((c) => c.message).map((c) => <Message key={c.id} call={c} />)}</div>
      )}

      {open && (
        <div id={panel} className="space-y-3 px-2 pb-3 sm:px-3">
          <div className="grid grid-cols-2 gap-1 [&>div]:w-full [&>div>span]:w-full">
            {canCall ? <CallButton phone={item.phone} name={item.name} customerId={item.contact?.id} onError={onError} className={`${actionCls} [&>svg]:h-5 [&>svg]:w-5 [&>svg]:text-[#027A48]`} />
              : <Action icon="ti-phone" label="কল" disabled title="কল করার অনুমতি বা সঠিক নম্বর নেই" />}
            <Action icon="ti-history" label="হিস্ট্রি" aria-expanded={history} onClick={() => setHistory((v) => !v)} />
          </div>
          <div className="flex flex-wrap items-start gap-2">
            {item.contact ? (
              <Link to={`/admin/customers/${item.contact.id}`} className={btnGhost}><i className="ti ti-user" aria-hidden="true" />প্রোফাইল দেখুন</Link>
            ) : access.can_add_contact && item.savable && !saving && (
              <button type="button" onClick={() => setSaving(true)} className={btnGhost}><i className="ti ti-user-plus" aria-hidden="true" />কন্টাক্টে যোগ করুন</button>
            )}
            {item.phone && <Tags item={item} labels={labels} onTags={(tags) => onChanged(item.phone, { tags })} />}
          </div>
          {saving && !item.contact && (
            <ContactForm item={item} onClose={() => setSaving(false)}
              onDone={(res) => { setSaving(false); onChanged(item.phone, { contact: res.contact, name: res.contact.name, tags: res.tags }); }} />
          )}
          {history ? <History phone={item.phone} showUser={access.sees_team} onOpen={onOpenCall} version={version} />
            : <ul className="max-h-80 overflow-y-auto">{item.calls.map((c) => <CallLine key={c.id} call={c} onOpen={onOpenCall} />)}</ul>}
        </div>
      )}
    </li>
  );
}

/** কল তালিকা: who called whom and when, like a phone's Recents — grouped by date, repeated calls in one entry. */
export default function CallRecents({ access, employees, onOpenCall, refreshKey }) {
  const [params] = useSearchParams();
  const isMobile = useIsMobile();
  const [text, setText] = useState(params.get("q") || "");
  const [filters, setFilters] = useState({ q: params.get("q") || "", kind: "", user_id: "", tag: "" });
  const [items, setItems] = useState(null);
  const [next, setNext] = useState(null);
  const [openKey, setOpenKey] = useState(null);
  const [labels, setLabels] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [version, setVersion] = useState(0);
  const pages = useRef(1);
  const turn = useRef(0);

  const loadLabels = useCallback(() => listCallTags().then((r) => setLabels(r.data.items.map((t) => t.label))).catch(() => {}), []);
  useEffect(() => { loadLabels(); }, [loadLabels]);
  useEffect(() => { const t = setTimeout(() => setFilters((f) => (f.q === text ? f : { ...f, q: text })), 350); return () => clearTimeout(t); }, [text]);

  /** Read the first `count` pages again (a new call, a changed filter, "আরও দেখুন"). */
  const load = useCallback(async (count) => {
    const mine = ++turn.current;
    setBusy(true);
    try {
      let all = [];
      let before = null;
      let read = 0;
      do {
        const { data } = await listRecents({ ...filters, ...(before ? { before } : {}) });
        if (mine !== turn.current) return;
        all = all.concat(data.items);
        before = data.next;
        read += 1;
      } while (before && read < count);
      pages.current = count;
      setItems(all);
      setNext(before);
      setError("");
    } catch (err) {
      if (mine === turn.current) setError(errText(err));
    } finally {
      if (mine === turn.current) setBusy(false);
    }
  }, [filters]);
  useEffect(() => { load(1); }, [load]);
  const reload = useCallback(() => { load(pages.current); setVersion((v) => v + 1); }, [load]);
  useEffect(() => { if (refreshKey) reload(); }, [refreshKey]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(["call_records"], reload);

  const set = (patch) => setFilters((f) => ({ ...f, ...patch }));
  const changed = (phone, patch) => {
    setItems((list) => list.map((i) => (i.phone === phone ? { ...i, ...patch } : i)));
    loadLabels();
    load(pages.current); // the same number written another way changes too
  };
  const days = [];
  (items || []).forEach((item) => {
    if (days.at(-1)?.day !== item.day) days.push({ day: item.day, items: [] });
    days.at(-1).items.push(item);
  });
  const filtered = filters.q || filters.kind || filters.user_id || filters.tag;

  return (
    <div className="mx-auto max-w-3xl space-y-3 pb-20">
      {access.can_call && isMobile && <DialPad />}
      <div className="flex items-center gap-2 [&>div>button]:h-12 [&>div>button]:rounded-full [&>div>button]:px-4">
        <label className="relative block min-w-0 flex-1">
          <span className="sr-only">কল খুঁজুন</span>
          <i className="ti ti-search pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-[18px] text-[#667085]" aria-hidden="true" />
          <input type="search" value={text} onChange={(e) => setText(e.target.value)} placeholder="নাম, ফোন বা SIP নম্বর খুঁজুন"
            className="min-h-[48px] w-full rounded-full border border-[#D0D5DD] bg-white pl-11 pr-4 text-[16px] text-[#101828] outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#2554C7]/15 sm:text-[14px]" />
        </label>
        <FilterPopover activeCount={[filters.kind, filters.user_id, filters.tag].filter(Boolean).length}
          onReset={() => set({ kind: "", user_id: "", tag: "" })}>
          <FilterField label="কলের ধরন">
            <div className="flex flex-wrap gap-2" role="group" aria-label="কলের ধরন">
              {FILTERS.map(([key, label]) => (
                <button key={key} type="button" aria-pressed={filters.kind === key} onClick={() => set({ kind: key })}
                  className={`min-h-[44px] rounded-full border px-3 text-[13px] font-semibold transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#2554C7]/40 sm:min-h-[36px] ${
                    filters.kind === key ? "border-[#2554C7] bg-[#EEF4FF] text-[#1D3FA8]" : "border-[#D0D5DD] bg-white text-[#475467] hover:bg-[#F9FAFB]"}`}>{label}</button>
              ))}
            </div>
          </FilterField>
          {access.sees_team && (
            <FilterField label="কর্মী">
              <select aria-label="কর্মী" value={filters.user_id} onChange={(e) => set({ user_id: e.target.value })} className={inputCls}>
                <option value="">সব কর্মী</option>
                {employees.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
              </select>
            </FilterField>
          )}
          {labels.length > 0 && (
            <FilterField label="ট্যাগ">
              <select aria-label="ট্যাগ" value={filters.tag} onChange={(e) => set({ tag: e.target.value })} className={inputCls}>
                <option value="">সব ট্যাগ</option>
                {labels.map((l) => <option key={l} value={l}>{l}</option>)}
              </select>
            </FilterField>
          )}
        </FilterPopover>
      </div>
      <ErrorNote text={error} />
      {!items ? (!error && <Loading />) : items.length === 0 ? (
        <Empty icon="ti-phone-off" text={filtered ? "এই ফিল্টারে কোনো কল নেই" : "এখনো কোনো কল নেই — কল করলে বা এলে এখানে দেখা যাবে"} />
      ) : (
        <div className="rounded-2xl border border-[#E4E7EC] bg-white p-1.5 sm:p-2">
          {days.map(({ day, items: list }) => (
            <section key={day} aria-label={dayTitle(day)}>
              <h2 className="px-2 pb-1 pt-3 text-[13px] font-bold text-[#475467] sm:px-3">{dayTitle(day)}</h2>
              <ul>
                {list.map((item) => {
                  const key = item.calls.at(-1).id; // stays the same when a new call joins the entry
                  return <Entry key={key} item={item} open={openKey === key} onToggle={() => setOpenKey(openKey === key ? null : key)} access={access}
                    labels={labels} onOpenCall={onOpenCall} onChanged={changed} onError={setError} version={version} />;
                })}
              </ul>
            </section>
          ))}
          {next && (
            <div className="p-2 text-center">
              <button type="button" disabled={busy} onClick={() => load(pages.current + 1)} className={btnGhost}>{busy ? "লোড হচ্ছে…" : "আরও দেখুন"}</button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
