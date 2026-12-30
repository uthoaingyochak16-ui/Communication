import { useCallback, useEffect, useMemo, useState } from "react";
import { deleteSocialLead, getEntryLimits, getLeadRequirements, listSocialLeads, saveEntryLimits, saveLeadRequirements, socialLeadToTask, socialLeadsToTask, syncLeadAds } from "../../../api/social.js";
import { Btn, Empty, ErrorLine, errorText } from "../ui.jsx";
import GuestProfilesView from "./GuestProfilesView.jsx";
import LeadFormModal from "./LeadFormModal.jsx";
import { PopCard, Switch } from "./leadParts.jsx";
import { ContactAvatar, SourceBadge } from "./SocialBadges.jsx";
import { CHANNELS, EDGE, LEAD_FIELDS, PROFILE_FIELDS, channelMeta } from "./socialData.js";
import { IconBtn, MiniSelect, MobileFilters, SearchBox, Segmented, ToolBtn } from "./compactControls.jsx";
import DownloadButton from "../../../components/DownloadButton.jsx";
import { printPdf, saveCsv } from "../../../utils/exportList.js";
import { formatDate, formatDateTime } from "../../../utils/format.js";

const EXPORT_HEAD = ["তারিখ", "নাম", "মোবাইল", "চ্যানেল", "Page / নম্বর", "উৎস", "আগ্রহ", "বিস্তারিত", "মন্তব্য", "জেলা", "অতিরিক্ত", "সম্পূর্ণ", "এন্ট্রি দিয়েছেন", "এন্ট্রির সময়", "করণীয়"];
const SOURCE_TEXT = { ad: "বিজ্ঞাপন", post: "পোস্ট", link: "লিংক" };
const sourceText = (src) => (src?.kind ? [SOURCE_TEXT[src.kind] || src.kind, src.title || src.ad_id || src.ref].filter(Boolean).join(": ") : "");

const CHANNEL_OPTIONS = [{ value: "", label: "সব চ্যানেল" }, ...CHANNELS.map((c) => ({ value: c.key, label: c.label }))];
const PERIOD_OPTIONS = [
  { value: "", label: "সব তারিখ" }, { value: "today", label: "আজ" }, { value: "week", label: "শেষ ৭ দিন" }, { value: "month", label: "শেষ ৩০ দিন" },
];
const SOURCE_OPTIONS = [{ value: "", label: "সব উৎস" }, { value: "ad", label: "বিজ্ঞাপন থেকে" }];
const COMPLETE_OPTIONS = [{ value: "", label: "সম্পূর্ণ / অসম্পূর্ণ" }, { value: "yes", label: "সম্পূর্ণ লিড" }, { value: "no", label: "অসম্পূর্ণ লিড" }];
const VIA_OPTIONS = [{ value: "", label: "এন্ট্রি: সবাই" }, { value: "human", label: "স্টাফ" }, { value: "ai", label: "AI এজেন্ট" }, { value: "auto", label: "স্বয়ংক্রিয়" },
  { value: "lead_ad", label: "Facebook Lead Ads" }];
const VIA_ICON = { human: "ti-user", ai: "ti-sparkles", auto: "ti-robot", lead_ad: "ti-forms" };

async function exportRows(params, onProgress) {
  const all = [];
  for (let offset = 0; ; offset += 1000) {
    const { data } = await listSocialLeads({ ...params, limit: 1000, offset });
    all.push(...data);
    onProgress?.(all.length, null);
    if (data.length < 1000) break;
  }
  const flat = (v) => String(v ?? "").replace(/\r?\n/g, " ");
  return all.map((l) => [
    l.lead_date ? formatDate(l.lead_date) : "", l.name, l.phone, l.channel, l.channel_name, sourceText(l.source),
    l.data?.program, l.data?.details, l.data?.note, l.data?.district, (l.extra || []).map((x) => `${x.label}: ${x.value}`).join("; "),
    l.complete ? "হ্যাঁ" : "না", l.created_by_name, l.created_at ? formatDateTime(l.created_at) : "", l.task_id ? "পাঠানো" : "বাকি",
  ].map(flat));
}

/** অতিথি লিড: the lead list and the guest profiles. */
export default function SocialLeadsTab({ can, onOpenChat, isAdmin, duplicates = 0 }) {
  const [view, setView] = useState("leads");
  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <Segmented
        value={view}
        onChange={setView}
        items={[
          { value: "leads", label: "লিড তালিকা" },
          { value: "guests", label: "অতিথি প্রোফাইল", count: duplicates || null, alert: true, hint: "একজন অতিথি — এক প্রোফাইল; সংখ্যাটি ডুপ্লিকেট প্রোফাইল" },
        ]}
      />
      <div className="min-h-0 flex-1">
        {view === "leads"
          ? <LeadList can={can} onOpenChat={onOpenChat} isAdmin={isAdmin} />
          : <GuestProfilesView onOpenChat={onOpenChat} can={can} />}
      </div>
    </div>
  );
}

/** The lead entries made with the "লিড" button or automatically (one per guest per day). Each can be edited,
 *  and sent to the Task list one by one or many at once. */
function LeadList({ can, onOpenChat, isAdmin }) {
  const [rows, setRows] = useState([]);
  const [q, setQ] = useState("");
  const [channel, setChannel] = useState("");
  const [period, setPeriod] = useState("");
  const [source, setSource] = useState("");
  const [complete, setComplete] = useState("");
  const [via, setVia] = useState("");
  const [showRules, setShowRules] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState(null);
  const [viewing, setViewing] = useState(null); // the lead whose full data is shown
  const [showLimits, setShowLimits] = useState(false);
  const [limitsEditable, setLimitsEditable] = useState(false);
  const [selected, setSelected] = useState(() => new Set());
  const [sending, setSending] = useState(false);
  const canTask = can("tasks.manual_entry");

  const params = {
    q: q || undefined, channel: channel || undefined, period: period || undefined,
    from_ad: source === "ad" || undefined, complete: complete || undefined, via: via || undefined,
  };
  const paramKey = JSON.stringify(params);
  const [leadAdsBusy, setLeadAdsBusy] = useState(false);
  async function pullLeadAds() {
    setLeadAdsBusy(true);
    setError("");
    try {
      const { data } = await syncLeadAds();
      if (data.errors?.length) setError(`Lead Ads: ${data.errors.join(" | ")}`);
      setNotice(data.pages === 0 ? "কোনো Facebook Page সংযুক্ত নেই"
        : `Lead Ads: ${data.forms}টি ফর্ম দেখা হলো, ${data.new}টি নতুন লিড এসেছে`);
      if (data.new) load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLeadAdsBusy(false);
    }
  }
  const load = useCallback(async () => {
    try {
      const res = await listSocialLeads(JSON.parse(paramKey));
      setRows(res.data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }, [paramKey]);

  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);

  useEffect(() => {
    getEntryLimits().then(({ data }) => setLimitsEditable(Boolean(data.can_edit))).catch(() => {});
  }, []);

  useEffect(() => {
    window.addEventListener("qf:social", load);
    return () => window.removeEventListener("qf:social", load);
  }, [load]);

  // leads that can still go to the Task list
  // only the person who entered a lead (admins: every lead) sends it
  const sendable = useMemo(() => new Set(rows.filter((l) => !l.task_id && l.name && l.phone && l.can_send).map((l) => l.id)), [rows]);
  useEffect(() => {
    setSelected((prev) => {
      const next = new Set([...prev].filter((id) => sendable.has(id)));
      return next.size === prev.size ? prev : next;
    });
  }, [sendable]);
  const filtered = Boolean(q || channel || period || source || complete || via);

  const toggle = (id) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const toggleAll = () => setSelected((prev) => (prev.size === sendable.size ? new Set() : new Set(sendable)));

  async function sendSelected() {
    if (!selected.size || sending) return;
    setSending(true);
    setError("");
    setNotice("");
    try {
      const { data } = await socialLeadsToTask([...selected]);
      setSelected(new Set());
      setNotice(`${data.sent.length}টি লিড করণীয় তালিকায় পাঠানো হয়েছে।`);
      if (data.failed.length) setError(`${data.failed.length}টি পাঠানো যায়নি: ${data.failed.map((f) => f.reason).filter((v, i, a) => a.indexOf(v) === i).join(" | ")}`);
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setSending(false);
    }
  }

  async function sendOne(lead) {
    setError("");
    try {
      await socialLeadToTask(lead.id);
      setNotice(`"${lead.name}" করণীয় তালিকায় পাঠানো হয়েছে।`);
      load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  async function remove(lead) {
    if (!window.confirm(`${formatDate(lead.lead_date)} তারিখের "${lead.name || lead.phone}" লিডটি মুছবেন?`)) return;
    try {
      await deleteSocialLead(lead.id);
      load();
    } catch (err) {
      setError(errorText(err));
    }
  }

  const sendHint = (l) => (l.task_id ? "ইতিমধ্যে করণীয় তালিকায় পাঠানো হয়েছে"
    : !l.can_send ? "শুধু যিনি এন্ট্রি দিয়েছেন (বা এডমিন) করণীয়তে পাঠাতে পারেন"
    : !l.name || !l.phone ? "করণীয় বানাতে নাম ও মোবাইল নম্বর দুটোই লাগবে" : "করণীয়তে পাঠান");

  const actions = (l) => (
    <div className="inline-flex items-center" onClick={(event) => event.stopPropagation()}>
      <IconBtn icon="ti-eye" title="পুরো লিড দেখুন" onClick={() => setViewing(l)} />
      {l.created_via !== "lead_ad" && <IconBtn icon="ti-message-circle" title="চ্যাট খুলুন" tone="blue" onClick={() => onOpenChat(l.contact_id)} />}
      {l.can_edit && <IconBtn icon="ti-edit" title="লিড সম্পাদনা" onClick={() => setEditing(l)} />}
      {canTask && (l.task_id
        ? <IconBtn icon="ti-circle-check" title={sendHint(l)} tone="teal" disabled />
        : l.can_send && <IconBtn icon="ti-clipboard-plus" title={sendHint(l)} tone="teal" disabled={!sendable.has(l.id)} onClick={() => sendOne(l)} />)}
      {can("social.manage") && <IconBtn icon="ti-trash" title="মুছুন" tone="red" onClick={() => remove(l)} />}
    </div>
  );
  const asContact = (l) => ({ channel: l.channel, profile_pic: l.profile_pic, name: l.name, profile_name: l.profile_name, phone: l.phone });
  const missing = <span className="font-normal text-[#B42318]">নেই</span>;
  const audit = (l) => (
    <div className="leading-tight">
      <div className={`flex items-center gap-1 truncate font-semibold ${l.created_via === "ai" ? "text-[#7A5AF8]" : l.created_via === "auto" ? "text-[#0E9384]" : "text-[#344054]"}`} title={l.created_by_name}>
        <i className={`ti ${VIA_ICON[l.created_via] || "ti-user"} text-xs`} aria-hidden="true" />{l.created_by_name || "—"}
      </div>
      <div className="text-[10px] text-[#98A2B3]">{l.created_at ? formatDateTime(l.created_at) : ""}</div>
      {l.updated_at && <div className="truncate text-[10px] text-[#B54708]" title={`এডিট: ${l.updated_by_name} · ${formatDateTime(l.updated_at)}`}>এডিট: {l.updated_by_name}</div>}
    </div>
  );

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <SearchBox value={q} onChange={setQ} placeholder="নাম / নম্বর / Page…" className="w-full sm:w-52" />
        <MobileFilters count={[channel, period, source, complete, via].filter(Boolean).length}>
        <MiniSelect label="তারিখ" icon="ti-calendar" value={period} onChange={setPeriod} options={PERIOD_OPTIONS} />
        <MiniSelect label="চ্যানেল" icon="ti-messages" value={channel} onChange={setChannel} options={CHANNEL_OPTIONS} />
        <MiniSelect label="উৎস" icon="ti-speakerphone" value={source} onChange={setSource} options={SOURCE_OPTIONS} />
        <MiniSelect label="সম্পূর্ণ" icon="ti-circle-check" value={complete} onChange={setComplete} options={COMPLETE_OPTIONS} />
        <MiniSelect label="কে এন্ট্রি দিয়েছেন" icon="ti-user-check" value={via} onChange={setVia} options={VIA_OPTIONS} />
        {filtered && (
          <button type="button" onClick={() => { setQ(""); setChannel(""); setPeriod(""); setSource(""); setComplete(""); setVia(""); }}
            className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-xs font-semibold text-[#667085] hover:bg-[#F2F4F7] hover:text-[#101828]">
            <i className="ti ti-x" aria-hidden="true" /> মুছুন
          </button>
        )}
        </MobileFilters>
        <span className="inline-flex h-8 items-center rounded-lg bg-[#F2F4F7] px-2 text-xs font-bold text-[#475467] sm:ml-auto sm:px-2.5">{rows.length}টি</span>
        <ToolBtn icon={leadAdsBusy ? "ti-loader-2 animate-spin" : "ti-forms"} onClick={pullLeadAds} disabled={leadAdsBusy}
          title="Facebook Lead Ads (Instant Form)-এর নতুন লিড এখনই আনুন — এমনিতেও সাথে সাথে / ৩০ মিনিট পরপর নিজে আসে">
          <span className="hidden sm:inline">Lead Ads থেকে আনুন</span>
        </ToolBtn>
        {limitsEditable && <ToolBtn icon="ti-hourglass" onClick={() => setShowLimits(true)} title="এন্ট্রির সীমা: কত দিন পর আবার এন্ট্রি, এক ডিভাইস থেকে কতবার (শুধু সুপার এডমিন)"><span className="hidden sm:inline">এন্ট্রির সীমা</span></ToolBtn>}
        {isAdmin && <ToolBtn icon="ti-adjustments" onClick={() => setShowRules(true)} title="লিডের শর্ত: কোন ঘরগুলো পূরণ হলে লিড সম্পূর্ণ (শুধু এডমিন)"><span className="hidden sm:inline">লিডের শর্ত</span></ToolBtn>}
        {canTask && (
          <ToolBtn variant="teal" icon="ti-clipboard-plus" onClick={sendSelected} disabled={!selected.size || sending}
            title="টিক দেওয়া লিডগুলো করণীয় তালিকায় পাঠান">
            {sending ? "পাঠানো হচ্ছে…" : <>করণীয়তে<span className="hidden sm:inline"> পাঠান</span>{selected.size ? ` (${selected.size})` : ""}</>}
          </ToolBtn>
        )}
        {can("social.export") && rows.length > 0 && (
          <DownloadButton label="" filtered={filtered} total={null}
            buttonClassName="inline-flex h-8 flex-shrink-0 items-center gap-1 rounded-lg border border-[#D0D5DD] bg-white px-2.5 text-[#344054] hover:border-[#84ADFF] hover:bg-[#F5F8FF] [&>i]:text-sm"
            onCsv={async ({ onProgress }) => saveCsv("social-leads.csv", EXPORT_HEAD, await exportRows(params, onProgress))}
            onPdf={async ({ onProgress }) => {
              const body = await exportRows(params, onProgress);
              await printPdf({ title: "সোশ্যাল লিড", subtitle: `${body.length} টি · ${formatDateTime(new Date())}`, headers: EXPORT_HEAD, rows: body, filename: "social-leads" });
            }} />
        )}
      </div>
      {notice && (
        <div className="flex items-center justify-between gap-2 rounded-lg bg-[#E6F7F5] px-3 py-1.5 text-xs font-medium text-[#0B6E63]">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice("")} aria-label="বন্ধ"><i className="ti ti-x" aria-hidden="true" /></button>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>

      {rows.length === 0 ? (
        <Empty flat>
          {filtered ? "এই ফিল্টারে কোনো লিড নেই।" : "এখনো কোনো লিড নেই।"}
          <div className="mt-1 text-xs text-[#98A2B3]">ইনবক্সে কথোপকথন খুলে "লিড" বাটন চেপে লিড এন্ট্রি দিন।</div>
        </Empty>
      ) : (
        <>
          {/* phones */}
          <ul className={`min-h-0 flex-1 divide-y divide-[#F2F4F7] overflow-y-auto border-t border-[#E4E7EC] ${EDGE} md:hidden`}>
            {rows.map((l) => (
              <li key={l.id} className="flex cursor-pointer items-start gap-2.5 px-3 py-2" onClick={() => setViewing(l)}>
                {canTask && (
                  <input type="checkbox" className="mt-2 h-4 w-4 flex-shrink-0" disabled={!sendable.has(l.id)} onClick={(e) => e.stopPropagation()}
                    checked={selected.has(l.id)} onChange={() => toggle(l.id)} aria-label="করণীয়তে পাঠানোর জন্য নির্বাচন" />
                )}
                <ContactAvatar contact={asContact(l)} size="h-8 w-8" />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-bold text-[#101828]">{l.name || missing}</span>
                    <span className="flex-shrink-0 text-[10px] text-[#98A2B3]">{formatDate(l.lead_date)}</span>
                  </div>
                  <div className="text-xs font-mono text-[#475467]">{l.phone || missing}</div>
                  {(l.data?.program || l.data?.details) && <p className="line-clamp-1 text-[11px] text-[#667085]">{l.data.program || l.data.details}</p>}
                  <p className="text-[10px] text-[#98A2B3]">
                    এন্ট্রি: {l.created_by_name || "—"}{l.updated_at ? ` · এডিট: ${l.updated_by_name}` : ""}
                    {" · "}<span className={l.complete ? "text-[#0B6E63]" : "text-[#B54708]"}>{l.complete ? "সম্পূর্ণ" : "অসম্পূর্ণ"}</span>
                  </p>
                  <div className="mt-1 flex items-center justify-between gap-1">
                    <div className="min-w-0">{l.source?.kind && <SourceBadge source={l.source} />}</div>
                    {actions(l)}
                  </div>
                </div>
              </li>
            ))}
          </ul>

          {/* desktop */}
          <div className={`hidden min-h-0 flex-1 overflow-auto border-t border-[#E4E7EC] md:block ${EDGE}`}>
            <table className="w-full min-w-[1000px] border-collapse text-left text-xs">
              <thead className="sticky top-0 z-10 bg-[#F9FAFB] text-[11px] text-[#667085]">
                <tr>
                  {canTask && (
                    <th className="w-8 border-b border-[#E4E7EC] px-3 py-2">
                      <input type="checkbox" className="h-3.5 w-3.5" checked={sendable.size > 0 && selected.size === sendable.size}
                        onChange={toggleAll} disabled={!sendable.size} aria-label="সবগুলো নির্বাচন করুন" title="করণীয়তে পাঠানো যায় এমন সবগুলো নির্বাচন করুন" />
                    </th>
                  )}
                  {["তারিখ", "অতিথি", "মোবাইল", "চ্যানেল", "উৎস", "আগ্রহ / মন্তব্য", "সম্পূর্ণ", "এন্ট্রি", "করণীয়", ""].map((h) => (
                    <th key={h} className="whitespace-nowrap border-b border-[#E4E7EC] px-3 py-2 font-semibold">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((l) => {
                  const meta = channelMeta(l.channel);
                  return (
                    <tr key={l.id} onClick={() => setViewing(l)} title="পুরো লিড দেখতে চাপুন"
                      className={`cursor-pointer border-b border-[#F2F4F7] align-middle hover:bg-[#F9FAFB] ${selected.has(l.id) ? "bg-[#F5F8FF]" : ""}`}>
                      {canTask && (
                        <td className="px-3 py-1.5" onClick={(e) => e.stopPropagation()}>
                          {sendable.has(l.id) && <input type="checkbox" className="h-3.5 w-3.5" checked={selected.has(l.id)} onChange={() => toggle(l.id)} aria-label="করণীয়তে পাঠানোর জন্য নির্বাচন" />}
                        </td>
                      )}
                      <td className="whitespace-nowrap px-3 py-1.5 font-semibold text-[#344054]">{formatDate(l.lead_date)}</td>
                      <td className="px-3 py-1.5">
                        <div className="flex items-center gap-2">
                          <ContactAvatar contact={asContact(l)} size="h-7 w-7" />
                          <div className="min-w-0 max-w-[10rem]">
                            <div className="truncate font-bold text-[#101828]">{l.name || missing}</div>
                            {l.data?.district && <div className="truncate text-[10px] text-[#98A2B3]">{l.data.district}</div>}
                          </div>
                        </div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-1.5 font-mono text-[#344054]">{l.phone || missing}</td>
                      <td className="px-3 py-1.5">
                        <div className="flex max-w-[9rem] items-center gap-1.5 text-[#475467]" title={`${meta.label}${l.channel_name ? ` · ${l.channel_name}` : ""}`}>
                          <i className={`ti ${meta.icon} text-sm`} aria-hidden="true" />
                          <span className="truncate">{l.channel_name || meta.label}</span>
                        </div>
                      </td>
                      <td className="max-w-[10rem] px-3 py-1.5">{l.source?.kind ? <SourceBadge source={l.source} /> : <span className="text-[#98A2B3]">সরাসরি</span>}</td>
                      <td className="max-w-[15rem] px-3 py-1.5 text-[#475467]">
                        {l.data?.program && <div className="truncate font-semibold text-[#344054]" title={l.data.program}>{l.data.program}</div>}
                        <div className="truncate" title={l.data?.note || l.data?.details}>{l.data?.note || l.data?.details || (l.data?.program ? "" : "—")}</div>
                      </td>
                      <td className="whitespace-nowrap px-3 py-1.5">
                        {l.complete
                          ? <span className="rounded-full bg-[#E6F7F5] px-2 py-0.5 text-[11px] font-semibold text-[#0B6E63]">সম্পূর্ণ</span>
                          : <span className="rounded-full bg-[#FFF6E5] px-2 py-0.5 text-[11px] font-semibold text-[#B54708]" title={`বাকি: ${l.missing.join(", ")}`}>অসম্পূর্ণ</span>}
                      </td>
                      <td className="max-w-[9rem] px-3 py-1.5">{audit(l)}</td>
                      <td className="whitespace-nowrap px-3 py-1.5">
                        {l.task_id
                          ? <span className="rounded-full bg-[#E6F7F5] px-2 py-0.5 text-[11px] font-semibold text-[#0B6E63]">পাঠানো</span>
                          : <span className="rounded-full bg-[#F2F4F7] px-2 py-0.5 text-[11px] font-semibold text-[#667085]">বাকি</span>}
                      </td>
                      <td className="whitespace-nowrap px-2 py-1 text-right">{actions(l)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      {showRules && <RequirementsModal onClose={() => setShowRules(false)} onSaved={load} />}
      {showLimits && <EntryLimitsModal onClose={() => setShowLimits(false)} />}
      {viewing && (
        <LeadViewCard lead={viewing} onClose={() => setViewing(null)}
          onEdit={viewing.can_edit ? () => { setEditing(viewing); setViewing(null); } : null}
          onSend={canTask && viewing.can_send && sendable.has(viewing.id) ? () => { sendOne(viewing); setViewing(null); } : null}
          onOpenChat={() => { onOpenChat(viewing.contact_id); setViewing(null); }} />
      )}
      {editing && (
        <LeadFormModal
          contact={{ id: editing.contact_id, channel: editing.channel, name: editing.name }}
          lead={editing}
          onClose={() => setEditing(null)}
          onSaved={load}
        />
      )}
    </div>
  );
}

/** Everything a lead holds, read only — with Edit (the person who entered it, admins) and Send to Tasks. */
function LeadViewCard({ lead, onClose, onEdit, onSend, onOpenChat }) {
  const row = (label, value) => (value ? (
    <div key={label} className="flex gap-3 border-b border-[#F2F4F7] py-1.5 text-xs">
      <dt className="w-36 flex-shrink-0 font-bold text-[#344054]">{label}</dt>
      <dd className="min-w-0 flex-1 whitespace-pre-line break-words text-[#475467]">{value}</dd>
    </div>
  ) : null);
  const data = lead.data || {};
  return (
    <PopCard title={lead.name || lead.phone || "লিড"} subtitle={`${formatDate(lead.lead_date)} · ${channelMeta(lead.channel).label}${lead.channel_name ? ` · ${lead.channel_name}` : ""}`}
      icon="ti-id-badge-2" onClose={onClose} width="max-w-xl"
      footer={<>
        {lead.created_via !== "lead_ad" && <Btn variant="outline" onClick={onOpenChat}><i className="ti ti-message-circle" aria-hidden="true" /> চ্যাট</Btn>}
        {onSend && <Btn variant="teal" onClick={onSend}><i className="ti ti-clipboard-plus" aria-hidden="true" /> করণীয়তে পাঠান</Btn>}
        {onEdit && <Btn onClick={onEdit}><i className="ti ti-edit" aria-hidden="true" /> সম্পাদনা</Btn>}
      </>}>
      <dl>
        {row("নাম", lead.name)}
        {row("মোবাইল", lead.phone)}
        {LEAD_FIELDS.map((f) => row(f.label, data[f.key]))}
        {PROFILE_FIELDS.map((f) => row(f.label, data[f.key]))}
        {(lead.extra || []).map((x) => row(x.label, x.value))}
        {row("উৎস", sourceText(lead.source))}
        {row("সম্পূর্ণ", lead.complete ? "হ্যাঁ" : `না — বাকি: ${(lead.missing || []).join(", ")}`)}
        {row("এন্ট্রি দিয়েছেন", `${lead.created_by_name || "—"}${lead.created_at ? ` · ${formatDateTime(lead.created_at)}` : ""}`)}
        {lead.updated_at && row("শেষ এডিট", `${lead.updated_by_name || "—"} · ${formatDateTime(lead.updated_at)}`)}
        {row("করণীয়", lead.task_id ? "করণীয় তালিকায় পাঠানো হয়েছে" : "এখনো পাঠানো হয়নি")}
      </dl>
      {!onEdit && <p className="mt-2 text-[11px] text-[#98A2B3]">এই লিড সম্পাদনা করতে পারেন যিনি এন্ট্রি দিয়েছেন, সুপার এডমিন বা এডমিন।</p>}
    </PopCard>
  );
}

/** এন্ট্রির সীমা (Super Admin only): how often the same data may be entered again. */
function EntryLimitsModal({ onClose }) {
  const [values, setValues] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    getEntryLimits().then(({ data }) => setValues(data)).catch((err) => setError(errorText(err)));
  }, []);
  const field = (key, label, hint, max) => (
    <label className="block">
      <span className="mb-1 block text-xs font-bold text-[#344054]">{label}</span>
      <input type="number" min={1} max={max} className="w-full rounded-lg border border-[#D0D5DD] px-3 py-2 text-sm outline-none focus:border-[#84ADFF] focus:ring-2 focus:ring-[#EEF4FF]"
        value={values[key] ?? ""} onChange={(e) => setValues({ ...values, [key]: e.target.value })} required />
      <span className="mt-0.5 block text-[11px] text-[#98A2B3]">{hint}</span>
    </label>
  );
  async function save() {
    setBusy(true);
    setError("");
    try {
      await saveEntryLimits({
        social_lead_gap_days: Number(values.social_lead_gap_days),
        reg_duplicate_days: Number(values.reg_duplicate_days),
        reg_device_limit: Number(values.reg_device_limit),
      });
      onClose();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return (
    <PopCard title="এন্ট্রির সীমা" subtitle="একই তথ্য আবার কখন / কতবার দেওয়া যাবে — শুধু সুপার এডমিন" icon="ti-hourglass" onClose={onClose} busy={busy} width="max-w-lg"
      footer={<><Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn><Btn onClick={save} disabled={busy || !values}>{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}</Btn></>}>
      {!values ? <p className="text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</p> : (
        <div className="space-y-4">
          <section className="space-y-3 rounded-lg border border-[#E4E7EC] p-3">
            <h3 className="text-xs font-black text-[#101828]">ইনবক্সের লিড এন্ট্রি</h3>
            {field("social_lead_gap_days", "একই অতিথির পরের এন্ট্রি কত দিন পর", "ডিফল্ট ৪ দিন। ১ = দিনে একবার। এর আগে নতুন এন্ট্রি দিলে আগেরটি এডিট করতে বলা হয়।", 365)}
          </section>
          <section className="space-y-3 rounded-lg border border-[#E4E7EC] p-3">
            <h3 className="text-xs font-black text-[#101828]">প্রোগ্রামের রেজিস্ট্রেশন ফর্ম</h3>
            {field("reg_duplicate_days", "একই নম্বর / ইমেইলে একই প্রোগ্রামে আবার রেজিস্ট্রেশন কত দিন পর", "আগে ছিল ৭ দিন।", 3650)}
            {field("reg_device_limit", "এক ডিভাইস থেকে একই প্রোগ্রামে সর্বোচ্চ কতবার রেজিস্ট্রেশন", "আগে ছিল ৩ বার। অন্য প্রোগ্রামে আলাদা হিসাব।", 100)}
          </section>
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </PopCard>
  );
}

/** লিডের শর্ত (Super Admin / Admin): which fields a lead needs to count as complete, and automatic leads. */
function RequirementsModal({ onClose, onSaved }) {
  const [rules, setRules] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getLeadRequirements().then(({ data }) => setRules(data)).catch((err) => setError(errorText(err)));
  }, []);

  const toggle = (key) => setRules((r) => ({
    ...r, required: r.required.includes(key) ? r.required.filter((k) => k !== key) : [...r.required, key],
  }));

  async function save() {
    setBusy(true);
    setError("");
    try {
      await saveLeadRequirements({ required: rules.required, auto_create: rules.auto_create });
      onSaved?.();
      onClose();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <PopCard title="লিডের শর্ত" subtitle="কোন ঘরগুলো পূরণ হলে লিড সম্পূর্ণ ধরা হবে" icon="ti-adjustments" onClose={onClose} busy={busy} width="max-w-lg"
      footer={<><Btn variant="outline" onClick={onClose} disabled={busy}>বাতিল</Btn><Btn onClick={save} disabled={busy || !rules}>{busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}</Btn></>}>
      {!rules ? <p className="text-sm text-[#667085]">{error || "লোড হচ্ছে…"}</p> : (
        <div className="space-y-4">
          <p className="text-xs text-[#667085]">চালু করা ঘরগুলো পূরণ না হলে লিডটি "অসম্পূর্ণ" দেখাবে (লিড তবু সংরক্ষণ করা যায়)। মোবাইল নম্বর সবসময় বাধ্যতামূলক — এ দিয়েই অতিথিকে চেনা ও ডুপ্লিকেট ধরা হয়। শুরুতে: নাম, মোবাইল ও মন্তব্য।</p>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {rules.fields.map((f) => (
              <label key={f.key} className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold ${rules.required.includes(f.key) ? "border-[#84ADFF] bg-[#F5F8FF] text-[#17368F]" : "border-[#E4E7EC] text-[#344054]"}`}>
                <input type="checkbox" className="h-4 w-4 accent-[#2554C7]" checked={rules.required.includes(f.key)} disabled={f.key === "phone"} onChange={() => toggle(f.key)} />
                {f.label}{f.key === "phone" && <span className="text-[10px] text-[#98A2B3]">(সবসময়)</span>}
              </label>
            ))}
          </div>
          <div className="rounded-lg border border-[#E4E7EC] p-3">
            <Switch checked={rules.auto_create} onChange={(v) => setRules({ ...rules, auto_create: v })} label="কথোপকথনে নাম ও নম্বর পেলে আপনা থেকেই লিড তৈরি" />
            <p className="mt-1 pl-11 text-[11px] text-[#98A2B3]">এমন লিডে "এন্ট্রি" ঘরে লেখা থাকে AI এজেন্ট বা স্বয়ংক্রিয়।</p>
          </div>
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </PopCard>
  );
}
