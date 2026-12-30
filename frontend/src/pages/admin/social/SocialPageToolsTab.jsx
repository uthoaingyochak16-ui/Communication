import { useEffect, useState } from "react";
import {
  createSocialLabel, deleteSocialLabel, getCommentFilter, listChatButtons, pushChatButtons, checkChatButtons, removeChatButtons,
  saveChatButtons, saveCommentFilter, testCommentFilter, updateSocialLabel,
} from "../../../api/social.js";
import { formatDateTime } from "../../../utils/format.js";
import { Btn, Card, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { LabelChip } from "./ContactLabels.jsx";
import { LABEL_DOT, useSocialLabels } from "./labelData.js";
import { Switch } from "./leadParts.jsx";
import { channelMeta } from "./socialData.js";

// Social Inbox → পেজ টুলস (social.manage): conversation labels, chat start buttons (ice breakers / menu / Get Started),
// and the comment keyword filter. Everything here is a manager's setting for the whole team.
export default function SocialPageToolsTab({ can }) {
  const SECTIONS = [
    { key: "labels", icon: "ti-tags", label: "লেবেল" },
    { key: "buttons", icon: "ti-message-chatbot", label: "চ্যাট শুরুর বাটন ও মেনু" },
    { key: "filter", icon: "ti-filter-off", label: "কমেন্ট ফিল্টার" },
  ];
  const [section, setSection] = useState("labels");
  return (
    <div className="h-full overflow-y-auto pb-6">
      <div className="mb-3 flex flex-wrap gap-1.5">
        {SECTIONS.map((s) => (
          <button key={s.key} type="button" onClick={() => setSection(s.key)} aria-pressed={section === s.key}
            className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-bold transition ${section === s.key ? "bg-[#2554C7] text-white" : "bg-[#F2F4F7] text-[#344054] hover:bg-[#EEF4FF]"}`}>
            <i className={`ti ${s.icon}`} aria-hidden="true" />{s.label}
          </button>
        ))}
      </div>
      {section === "labels" && <LabelsManager />}
      {section === "buttons" && <ChatButtons />}
      {section === "filter" && <CommentFilter canEdit={Boolean(can?.("social.manage"))} />}
    </div>
  );
}

const COLOR_NAMES = { blue: "নীল", green: "সবুজ", orange: "কমলা", red: "লাল", purple: "বেগুনি", pink: "গোলাপি", teal: "টিল", gray: "ধূসর" };

function ColorPick({ value, onChange }) {
  return (
    <span className="flex flex-wrap gap-1" role="radiogroup" aria-label="রং">
      {Object.keys(COLOR_NAMES).map((c) => (
        <button key={c} type="button" role="radio" aria-checked={value === c} title={COLOR_NAMES[c]} aria-label={COLOR_NAMES[c]}
          onClick={() => onChange(c)}
          className={`h-5 w-5 rounded-full ${LABEL_DOT[c]} ${value === c ? "ring-2 ring-offset-1 ring-[#101828]" : ""}`} />
      ))}
    </span>
  );
}

function LabelsManager() {
  const { labels, reload } = useSocialLabels();
  const [name, setName] = useState("");
  const [color, setColor] = useState("blue");
  const [edit, setEdit] = useState(null); // { id, name, color }
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const changed = () => { reload(); window.dispatchEvent(new Event("qf:social-labels")); };

  async function run(fn) {
    setBusy(true);
    setError("");
    try {
      await fn();
      changed();
      return true;
    } catch (err) {
      setError(errorText(err));
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function add(e) {
    e.preventDefault();
    if (await run(() => createSocialLabel({ name, color }))) setName("");
  }
  return (
    <Card className="max-w-3xl p-4">
      <h3 className="text-sm font-black text-[#101828]">কথোপকথনের লেবেল</h3>
      <p className="mt-1 text-xs text-[#667085]">
        দলের সবার জন্য একই লেবেল (যেমন “প্রোগ্রাম আগ্রহী”, “পরে কল”)। কথোপকথনের উপরে “লেবেল” চেপে লাগান; কথোপকথনের তালিকার ফিল্টারে লেবেল দিয়ে খুঁজুন।
        লেবেল মুছলে শুধু লেবেলটি সব কথোপকথন থেকে সরে যায়, কথোপকথন থাকে।
      </p>
      <form onSubmit={add} className="mt-3 flex flex-wrap items-center gap-2">
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="নতুন লেবেলের নাম" aria-label="নতুন লেবেলের নাম"
          className={`${INPUT} !w-56`} />
        <ColorPick value={color} onChange={setColor} />
        <Btn type="submit" disabled={busy || !name.trim()}><i className="ti ti-plus" aria-hidden="true" />যোগ করুন</Btn>
      </form>
      <div className="mt-2"><ErrorLine>{error}</ErrorLine></div>
      <ul className="mt-3 divide-y divide-[#F2F4F7] rounded-lg border border-[#EAECF0]">
        {labels.length === 0 && <li className="px-3 py-6 text-center text-xs text-[#667085]">এখনো কোনো লেবেল নেই।</li>}
        {labels.map((l) => (
          <li key={l.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
            {edit?.id === l.id ? (
              <span className="flex flex-wrap items-center gap-2">
                <input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} maxLength={60} aria-label="লেবেলের নাম"
                  className={`${INPUT} !w-48 !py-1`} />
                <ColorPick value={edit.color} onChange={(c) => setEdit({ ...edit, color: c })} />
              </span>
            ) : (
              <span className="flex items-center gap-2"><LabelChip label={l} /><span className="text-[11px] text-[#98A2B3]">{l.used}টি কথোপকথনে</span></span>
            )}
            <span className="flex gap-1">
              {edit?.id === l.id ? (
                <>
                  <Btn variant="primary" disabled={busy} onClick={async () => { if (await run(() => updateSocialLabel(l.id, { name: edit.name, color: edit.color }))) setEdit(null); }}>রাখুন</Btn>
                  <Btn variant="outline" onClick={() => setEdit(null)}>বাতিল</Btn>
                </>
              ) : (
                <>
                  <Btn variant="ghost" onClick={() => setEdit({ id: l.id, name: l.name, color: l.color })} aria-label={`${l.name} বদলান`}><i className="ti ti-pencil" aria-hidden="true" /></Btn>
                  <Btn variant="danger" disabled={busy} aria-label={`${l.name} মুছুন`}
                    onClick={() => window.confirm(`“${l.name}” লেবেল মুছবেন? ${l.used}টি কথোপকথন থেকে সরে যাবে।`) && run(() => deleteSocialLabel(l.id))}>
                    <i className="ti ti-trash" aria-hidden="true" />
                  </Btn>
                </>
              )}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function ChatButtons() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const load = () => listChatButtons().then(({ data: d }) => setData(d)).catch((err) => setError(errorText(err)));
  useEffect(() => { load(); }, []);
  if (error) return <ErrorLine>{error}</ErrorLine>;
  if (!data) return <div className="text-sm text-[#667085]">লোড হচ্ছে…</div>;
  return (
    <div className="max-w-3xl space-y-3">
      <Card className="p-4">
        <h3 className="text-sm font-black text-[#101828]">চ্যাট শুরুর বাটন ও মেনু</h3>
        <p className="mt-1 text-xs text-[#667085]">
          অতিথি Page-এর সাথে চ্যাট খুললে যা দেখেন: স্বাগত লেখা, তৈরি প্রশ্ন (Ice breaker, সর্বোচ্চ {data.limits.ice_breakers}টি) আর স্থায়ী মেনু।
          অতিথি কোনো প্রশ্ন / মেনু বাটন চাপলে সেটি তাঁর মেসেজ হিসেবে ইনবক্সে আসে এবং AI এজেন্ট (চালু থাকলে) উত্তর দেয়।
          “রাখুন” শুধু এখানে রাখে; “Meta-তে পাঠান” চাপলে অতিথিরা দেখবেন।
        </p>
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[11px] text-[#475467]">
          <li><b>কোথায় দেখা যায়:</b> শুরুর প্রশ্ন, “শুরু করুন” ও স্বাগত লেখা শুধু <b>নতুন</b> চ্যাটে (যে আগে কখনো মেসেজ দেননি), মূলত মোবাইলের Messenger / Instagram অ্যাপে। আগে কথা হয়েছে এমন চ্যাটে এগুলো আর আসে না।</li>
          <li><b>মেনু</b> সব চ্যাটে থাকে — মেসেজ লেখার ঘরের পাশের ☰ / মেনু চিহ্নে; Meta-র অ্যাপ কয়েক মিনিট থেকে ২৪ ঘণ্টা পরে নতুন মেনু দেখায়।</li>
          <li>পরীক্ষা: যে অ্যাকাউন্ট থেকে Page-কে আগে মেসেজ দেননি, সেটি দিয়ে মোবাইলের Messenger-এ Page খুলুন।</li>
          <li>শুরুর প্রশ্ন দিলে Meta অনেক সময় স্বাগত লেখা রাখে না — “Meta-তে যা আছে” অংশে তা দেখাবে।</li>
        </ul>
      </Card>
      {data.accounts.length === 0 && <Card className="p-4 text-sm text-[#667085]">কোনো Messenger Page বা Instagram অ্যাকাউন্ট সংযুক্ত নেই।</Card>}
      {data.accounts.map((a) => <ChatButtonsCard key={a.channel_id} account={a} limits={data.limits} />)}
    </div>
  );
}

function ChatButtonsCard({ account, limits }) {
  const [cfg, setCfg] = useState(account.config);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null); // { ok, text }
  const ig = account.channel === "instagram";
  const meta = channelMeta(account.channel);
  const setIce = (i, value) => setCfg({ ...cfg, ice_breakers: cfg.ice_breakers.map((x, j) => (j === i ? { question: value } : x)) });
  const setMenu = (i, patch) => setCfg({ ...cfg, menu: cfg.menu.map((x, j) => (j === i ? { ...x, ...patch } : x)) });

  async function act(kind) {
    setBusy(kind);
    setMsg(null);
    try {
      const saved = (await saveChatButtons(account.channel_id, cfg)).data;
      let result = saved;
      if (kind === "push") result = (await pushChatButtons(account.channel_id)).data;
      if (kind === "remove") result = (await removeChatButtons(account.channel_id)).data;
      setCfg(result);
      const dropped = (result.dropped || []).length;
      setMsg(result.error ? { ok: false, text: `Meta: ${result.error}` }
        : { ok: true, text: kind === "push" ? `Meta-তে পাঠানো হয়েছে — অতিথিরা নতুন চ্যাটে দেখবেন${dropped ? " (কিছু অংশ Meta রাখেনি — নিচে দেখুন)" : ""}` : kind === "remove" ? "Meta থেকে সরানো হয়েছে" : "রাখা হয়েছে (Meta-তে এখনো পাঠানো হয়নি)" });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy("");
    }
  }

  async function checkMeta() {
    setBusy("check");
    setMsg(null);
    try {
      const { data } = await checkChatButtons(account.channel_id);
      setCfg((c) => ({ ...c, on_meta: data.on_meta, dropped: data.dropped, checked_at: data.checked_at, error: data.error }));
      if (data.error) setMsg({ ok: false, text: data.error });
    } catch (err) {
      setMsg({ ok: false, text: errorText(err) });
    } finally {
      setBusy("");
    }
  }

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-black text-[#101828]">
          <i className={`ti ${meta.icon || "ti-brand-messenger"}`} aria-hidden="true" />{meta.label} · {account.name}
          {!account.active && <span className="text-[11px] font-semibold text-[#98A2B3]">(নিষ্ক্রিয়)</span>}
        </div>
        <span className="text-[11px] text-[#667085]">{cfg.pushed_at ? `শেষ পাঠানো: ${formatDateTime(cfg.pushed_at)}` : "Meta-তে এখনো পাঠানো হয়নি"}</span>
      </div>
      {!ig && (
        <div className="mt-3 space-y-2">
          <label className="block text-xs font-bold text-[#344054]">স্বাগত লেখা (চ্যাট শুরুর আগে, সর্বোচ্চ ১৬০ অক্ষর)
            <textarea value={cfg.greeting || ""} maxLength={160} rows={2} onChange={(e) => setCfg({ ...cfg, greeting: e.target.value })}
              className={`${INPUT} mt-1`} placeholder="আসসালামু আলাইকুম! কোয়ান্টাম ফাউন্ডেশনে স্বাগতম।" />
          </label>
          <Switch checked={cfg.get_started !== false} onChange={(v) => setCfg({ ...cfg, get_started: v })} label="“শুরু করুন” (Get Started) বাটন" />
        </div>
      )}
      <div className="mt-3">
        <div className="text-xs font-bold text-[#344054]">তৈরি প্রশ্ন (Ice breaker) — {cfg.ice_breakers.length}/{limits.ice_breakers}</div>
        <div className="mt-1 space-y-1.5">
          {cfg.ice_breakers.map((x, i) => (
            <div key={i} className="flex gap-1.5">
              <input value={x.question} maxLength={80} onChange={(e) => setIce(i, e.target.value)} aria-label={`প্রশ্ন ${i + 1}`}
                className={`${INPUT} !py-1.5`} placeholder="যেমন: কোয়ান্টাম মেথড কোর্স কবে?" />
              <Btn variant="ghost" aria-label="প্রশ্ন সরান" onClick={() => setCfg({ ...cfg, ice_breakers: cfg.ice_breakers.filter((_, j) => j !== i) })}>
                <i className="ti ti-x" aria-hidden="true" />
              </Btn>
            </div>
          ))}
          {cfg.ice_breakers.length < limits.ice_breakers && (
            <Btn variant="outline" onClick={() => setCfg({ ...cfg, ice_breakers: [...cfg.ice_breakers, { question: "" }] })}>
              <i className="ti ti-plus" aria-hidden="true" />প্রশ্ন যোগ
            </Btn>
          )}
        </div>
      </div>
      <div className="mt-3">
        <div className="text-xs font-bold text-[#344054]">স্থায়ী মেনু — {cfg.menu.length}/{limits.menu}</div>
        <div className="mt-1 space-y-1.5">
          {cfg.menu.map((m, i) => (
            <div key={i} className="flex flex-wrap gap-1.5">
              <input value={m.title} maxLength={30} onChange={(e) => setMenu(i, { title: e.target.value })} aria-label={`মেনু ${i + 1}-এর নাম`}
                className={`${INPUT} !w-44 !py-1.5`} placeholder="বাটনের নাম" />
              <select value={m.kind} onChange={(e) => setMenu(i, { kind: e.target.value })} aria-label="বাটনের ধরন" className={`${INPUT} !w-36 !py-1.5`}>
                <option value="reply">প্রশ্ন হিসেবে পাঠাবে</option>
                <option value="link">লিংক খুলবে</option>
              </select>
              {m.kind === "link" && (
                <input value={m.value} onChange={(e) => setMenu(i, { value: e.target.value })} aria-label="লিংক (https://)"
                  className={`${INPUT} !w-auto min-w-[200px] flex-1 !py-1.5`} placeholder="https://quantummethod.org.bd" />
              )}
              <Btn variant="ghost" aria-label="মেনু সরান" onClick={() => setCfg({ ...cfg, menu: cfg.menu.filter((_, j) => j !== i) })}>
                <i className="ti ti-x" aria-hidden="true" />
              </Btn>
            </div>
          ))}
          {cfg.menu.length < limits.menu && (
            <Btn variant="outline" onClick={() => setCfg({ ...cfg, menu: [...cfg.menu, { title: "", kind: "reply", value: "" }] })}>
              <i className="ti ti-plus" aria-hidden="true" />মেনু বাটন যোগ
            </Btn>
          )}
        </div>
        <p className="mt-1 text-[11px] text-[#98A2B3]">লিংক অবশ্যই https:// দিয়ে শুরু হবে; না হলে বাটনটি বাদ পড়বে।</p>
      </div>
      {msg && <div className={`mt-3 rounded-lg px-3 py-2 text-xs font-semibold ${msg.ok ? "bg-[#ECFDF3] text-[#067647]" : "bg-[#FEF3F2] text-[#B42318]"}`}>{msg.text}</div>}
      {!msg && cfg.error && <div className="mt-3 rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-semibold text-[#B42318]">শেষবার Meta: {cfg.error}</div>}
      <OnMeta cfg={cfg} ig={ig} />
      <div className="mt-3 flex flex-wrap gap-2">
        <Btn variant="outline" disabled={Boolean(busy)} onClick={() => act("save")}>রাখুন</Btn>
        <Btn disabled={Boolean(busy)} onClick={() => act("push")}>
          <i className={`ti ${busy === "push" ? "ti-loader-2 animate-spin" : "ti-send"}`} aria-hidden="true" />Meta-তে পাঠান
        </Btn>
        <Btn variant="danger" disabled={Boolean(busy)} onClick={() => window.confirm("Meta থেকে সব বাটন ও মেনু সরাবেন? এখানে রাখা তালিকা থাকবে।") && act("remove")}>
          Meta থেকে সরান
        </Btn>
        <Btn variant="ghost" disabled={Boolean(busy)} onClick={checkMeta} title="Meta-তে এখন কী আছে পড়ে দেখায়, কিছু বদলায় না">
          <i className={`ti ${busy === "check" ? "ti-loader-2 animate-spin" : "ti-zoom-check"}`} aria-hidden="true" />Meta-তে মিলিয়ে দেখুন
        </Btn>
      </div>
    </Card>
  );
}

const META_FIELDS = [
  { key: "get_started", label: "“শুরু করুন” বাটন", fb: true },
  { key: "greeting", label: "স্বাগত লেখা", fb: true },
  { key: "ice_breakers", label: "শুরুর প্রশ্ন" },
  { key: "persistent_menu", label: "মেনু" },
];

/** What Meta really keeps for the account (read back after "Meta-তে পাঠান" / "মিলিয়ে দেখুন"). */
function OnMeta({ cfg, ig }) {
  if (!cfg.checked_at || !cfg.on_meta) return null;
  const dropped = new Set(cfg.dropped || []);
  return (
    <div className="mt-3 rounded-lg border border-[#EAECF0] bg-[#F9FAFB] px-3 py-2 text-xs" aria-label="Meta-তে যা আছে">
      <div className="mb-1 font-bold text-[#344054]">Meta-তে যা আছে <span className="font-normal text-[#98A2B3]">({formatDateTime(cfg.checked_at)} মিলিয়ে দেখা)</span></div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1">
        {META_FIELDS.filter((f) => !(ig && f.fb)).map((f) => {
          const v = cfg.on_meta[f.key];
          const has = v !== undefined && v !== null && v !== false;
          return (
            <li key={f.key} className={has ? "text-[#067647]" : dropped.has(f.key) ? "font-semibold text-[#B42318]" : "text-[#98A2B3]"}>
              <i className={`ti ${has ? "ti-circle-check" : dropped.has(f.key) ? "ti-alert-triangle" : "ti-circle-dashed"} mr-1`} aria-hidden="true" />
              {f.label}: {has ? (typeof v === "number" ? `${v.toLocaleString("bn-BD")}টি` : "আছে") : dropped.has(f.key) ? "পাঠানো হয়েছিল, Meta রাখেনি" : "নেই"}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function CommentFilter({ canEdit }) {
  const [cfg, setCfg] = useState(null);
  const [words, setWords] = useState("");
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const [probe, setProbe] = useState("");
  const [probeResult, setProbeResult] = useState(null);
  useEffect(() => {
    getCommentFilter().then(({ data }) => { setCfg(data); setWords((data.words || []).join("\n")); }).catch((err) => setError(errorText(err)));
  }, []);
  async function save(patch = {}) {
    setBusy(true);
    setError("");
    setMsg("");
    try {
      const { data } = await saveCommentFilter({ ...cfg, ...patch, words });
      setCfg(data);
      setWords((data.words || []).join("\n"));
      setMsg("রাখা হয়েছে");
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }
  async function test() {
    try {
      const { data } = await testCommentFilter(probe);
      setProbeResult(data);
    } catch (err) {
      setError(errorText(err));
    }
  }
  if (error && !cfg) return <ErrorLine>{error}</ErrorLine>;
  if (!cfg) return <div className="text-sm text-[#667085]">লোড হচ্ছে…</div>;
  return (
    <Card className="max-w-3xl p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-black text-[#101828]">কমেন্ট কী-ওয়ার্ড ফিল্টার</h3>
        {canEdit && <Switch checked={cfg.enabled} onChange={(v) => { setCfg({ ...cfg, enabled: v }); save({ enabled: v }); }} label={cfg.enabled ? "চালু" : "বন্ধ"} />}
      </div>
      <p className="mt-1 text-xs text-[#667085]">
        নতুন কমেন্টে তালিকার কোনো শব্দ থাকলে সেটি Facebook / Instagram-এ নিজে থেকে লুকানো (বা মোছা) হয় — AI মডেল লাগে না, AI কমেন্ট এজেন্ট বন্ধ থাকলেও কাজ করে।
        লুকানো কমেন্ট লেখক ও তাঁর বন্ধুরা দেখতে পান; “পোস্ট কমেন্ট” ট্যাবের “সরানো” অংশ থেকে আবার দেখানো যায়।
        ইংরেজি / বাংলিশ শব্দ পুরো শব্দ মিললে ধরা হয় (“ass” দিয়ে “class” লুকাবে না); বাংলা শব্দ লম্বা শব্দের ভেতরেও ধরা হয় (“বাজে” দিলে “বাজেভাবে”-ও)।
      </p>
      <label className="mt-3 block text-xs font-bold text-[#344054]">শব্দের তালিকা (প্রতি লাইনে বা কমা দিয়ে একটি)
        <textarea value={words} onChange={(e) => setWords(e.target.value)} rows={6} disabled={!canEdit} className={`${INPUT} mt-1 font-mono`}
          placeholder={"ফালতু\nভুয়া\nscam"} />
      </label>
      <div className="mt-2 flex flex-wrap gap-4">
        <Switch checked={cfg.abuse} onChange={(v) => canEdit && setCfg({ ...cfg, abuse: v })} label="গালাগালির বিল্ট-ইন শব্দও" />
        <Switch checked={cfg.spam} onChange={(v) => canEdit && setCfg({ ...cfg, spam: v })} label="স্প্যাম / লিংকের শব্দও (লোন, ক্যাসিনো, bit.ly…)" />
        <label className="inline-flex items-center gap-2 text-xs font-bold text-[#344054]">যা করবে
          <select value={cfg.action} disabled={!canEdit} onChange={(e) => setCfg({ ...cfg, action: e.target.value })} className={`${INPUT} !w-32 !py-1`}>
            <option value="hide">লুকাবে</option>
            <option value="delete">মুছবে</option>
          </select>
        </label>
      </div>
      {canEdit && <div className="mt-3"><Btn disabled={busy} onClick={() => save()}>রাখুন</Btn>{msg && <span className="ml-2 text-xs font-semibold text-[#067647]">{msg}</span>}</div>}
      <div className="mt-2"><ErrorLine>{error}</ErrorLine></div>
      <div className="mt-4 rounded-lg border border-[#EAECF0] bg-[#FCFCFD] p-3">
        <div className="text-xs font-bold text-[#344054]">পরীক্ষা করুন (রাখা তালিকা দিয়ে)</div>
        <div className="mt-1 flex gap-2">
          <input value={probe} onChange={(e) => { setProbe(e.target.value); setProbeResult(null); }} aria-label="পরীক্ষার কমেন্ট"
            className={`${INPUT} !py-1.5`} placeholder="একটি কমেন্ট লিখুন" />
          <Btn variant="outline" disabled={!probe.trim()} onClick={test}>দেখুন</Btn>
        </div>
        {probeResult && (
          <div className={`mt-2 text-xs font-semibold ${probeResult.word ? "text-[#B42318]" : "text-[#067647]"}`}>
            {probeResult.word ? `“${probeResult.word}” শব্দের জন্য ${probeResult.action === "delete" ? "মোছা" : "লুকানো"} হবে${probeResult.enabled ? "" : " (ফিল্টার এখন বন্ধ)"}` : "এই কমেন্ট থাকবে"}
          </div>
        )}
      </div>
    </Card>
  );
}
