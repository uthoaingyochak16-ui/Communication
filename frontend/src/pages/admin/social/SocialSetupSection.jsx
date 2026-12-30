import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  deleteSocialChannel,
  discoverPlatformPages,
  startMetaLogin,
  getChannelHistoryAll,
  getPlatformSetup,
  importPlatformPages,
  savePlatformSetup,
  listSocialChannels,
  setChannelHistoryAll,
  retryChannelHistory,
  subscribeSocialChannel,
  testSocialChannel,
  updateSocialChannel,
} from "../../../api/social.js";
import { Badge, Btn, Card, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { CHANNELS, META_CHANNELS, channelMeta } from "./socialData.js";
import TelegramBotCard from "./TelegramBotCard.jsx";
import YouTubeCard from "./YouTubeCard.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { formatDateTime } from "../../../utils/format.js";


function randomToken() {
  const bytes = new Uint8Array(24);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** "সব পুরোনো চ্যাট আনা": on = every conversation of the Page (old and new) is loaded into the app;
 *  off = only the chats that started after the Page was set up. */
function HistoryImport({ channel }) {
  const supported = channel.history_supported ?? (channel.channel === "messenger" || channel.channel === "instagram");
  const [on, setOn] = useState(Boolean(channel.history_all));
  const [job, setJob] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => { setOn(Boolean(channel.history_all)); }, [channel.history_all]);

  const refresh = useCallback(async () => {
    try {
      const response = await getChannelHistoryAll(channel.id);
      setOn(Boolean(response.data.on));
      setJob(response.data.job || null);
    } catch {
      // the switch still shows the last known state
    }
  }, [channel.id]);

  useEffect(() => { if (supported) refresh(); }, [supported, refresh]);
  // while loading runs, show its progress
  useEffect(() => {
    if (!job?.running) return undefined;
    const timer = setInterval(refresh, 4000);
    return () => clearInterval(timer);
  }, [job?.running, refresh]);

  async function toggle() {
    const next = !on;
    if (next && !window.confirm("এই Page-এর পুরোনো ও নতুন সব চ্যাট সফটওয়্যারে আনা হবে (ব্যাকগ্রাউন্ডে, কিছু সময় লাগতে পারে)। চালু করবেন?")) return;
    setBusy(true);
    setMessage("");
    try {
      const response = await setChannelHistoryAll(channel.id, next);
      setOn(Boolean(response.data.on));
      setJob({ ...(response.data.job || {}), running: next || response.data.job?.running });
      setMessage(response.data.message || "");
    } catch (err) {
      setMessage(errorText(err, "পরিবর্তন করা যায়নি।"));
    } finally {
      setBusy(false);
    }
  }

  async function retry() {
    setBusy(true);
    setMessage("");
    try {
      const response = await retryChannelHistory(channel.id);
      setJob({ ...(response.data.job || {}), running: true });
      setMessage(response.data.message || "");
    } catch (err) {
      setMessage(errorText(err, "আবার শুরু করা যায়নি।"));
    } finally {
      setBusy(false);
    }
  }

  if (!supported) {
    return (
      <p className="rounded-lg bg-[#F9FAFB] px-3 py-2 text-[11px] text-[#667085]">
        <i className="ti ti-history mr-1" aria-hidden="true" />
        WhatsApp-এর পুরোনো মেসেজ Meta দেয় না — সংযোগের পর থেকে আসা মেসেজই ইনবক্সে থাকে।
      </p>
    );
  }
  return (
    <div className="space-y-1.5 rounded-lg bg-[#F9FAFB] px-3 py-2">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-bold text-[#344054]">
            <i className="ti ti-history mr-1" aria-hidden="true" />সব পুরোনো চ্যাট আনা
          </div>
          <p className="text-[11px] text-[#667085]">
            {on
              ? "চালু: এই Page-এর নতুন ও পুরোনো সব চ্যাট সফটওয়্যারে আনা হয়।"
              : "বন্ধ: শুধু Page সেটআপের পরে শুরু হওয়া চ্যাটগুলো থাকবে।"}
          </p>
        </div>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-label="সব পুরোনো চ্যাট আনা"
          disabled={busy}
          onClick={toggle}
          className={`relative inline-flex h-6 w-11 flex-shrink-0 items-center rounded-full transition disabled:opacity-50 ${on ? "bg-[#0B6E63]" : "bg-[#D0D5DD]"}`}
        >
          <span className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${on ? "translate-x-5" : "translate-x-0.5"}`} />
        </button>
      </div>
      {job?.running && (
        <p className="text-[11px] text-[#2554C7]">
          <i className="ti ti-loader-2 mr-1 animate-spin" aria-hidden="true" />
          আনা হচ্ছে… {job.done || 0}টি কথোপকথন, {job.new_messages || 0}টি মেসেজ
        </p>
      )}
      {!job?.running && job?.finished_at && !job?.error && (
        <p className="text-[11px] text-[#0B6E63]">
          ✓ শেষ হয়েছে ({formatDateTime(job.finished_at)}): {job.done || 0}টি কথোপকথন, {job.new_guests || 0} জন নতুন অতিথি, {job.new_messages || 0}টি নতুন মেসেজ
        </p>
      )}
      {!job?.running && job?.skipped > 0 && (
        <p className="text-[11px] text-[#B54708]">
          {job.skipped}টি কথোপকথন Meta থেকে পুরো আসেনি (সংযোগ মাঝপথে কেটে গেছে) — "আবার চেষ্টা" চাপলে শুধু বাকিগুলো আনা হবে।
        </p>
      )}
      {!job?.running && job?.error && (
        <p className="text-[11px] text-[#B42318]">
          আনা যায়নি: {job.error}
          {job.done > 0 && <> (এর আগে {job.done}টি কথোপকথন, {job.new_messages || 0}টি মেসেজ আনা হয়ে গেছে)</>}
        </p>
      )}
      {on && !job?.running && (job?.error || job?.skipped > 0) && (
        <button type="button" onClick={retry} disabled={busy}
          className="rounded-md border border-[#2554C7] bg-white px-2.5 py-1 text-[11px] font-bold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50">
          <i className="ti ti-refresh mr-1" aria-hidden="true" />আবার চেষ্টা
        </button>
      )}
      {message && <p className="text-[11px] text-[#667085]">{message}</p>}
    </div>
  );
}

async function copyText(value) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(value);
      return true;
    }
  } catch {
    // Continue with a selection-based fallback for browsers without clipboard permission.
  }
  const input = document.createElement("textarea");
  input.value = value;
  input.setAttribute("readonly", "");
  input.style.position = "fixed";
  input.style.opacity = "0";
  document.body.appendChild(input);
  input.select();
  const copied = document.execCommand("copy");
  input.remove();
  return copied;
}

const ACTION_BTN =
  "inline-flex flex-shrink-0 items-center justify-center gap-1.5 px-3 text-xs font-bold transition disabled:cursor-not-allowed disabled:opacity-40";

/** A value with buttons attached to its right edge (copy, generate …) — one rounded control. */
function FieldWithActions({ children, actions }) {
  return (
    <div className="mt-1 flex overflow-hidden rounded-lg border border-[#D0D5DD] bg-white focus-within:border-[#2554C7] focus-within:ring-2 focus-within:ring-[#EEF4FF]">
      <div className="min-w-0 flex-1">{children}</div>
      <div className="flex divide-x divide-[#D0D5DD] border-l border-[#D0D5DD]">{actions}</div>
    </div>
  );
}

/** "কপি" that turns into "✓ কপি হয়েছে" for two seconds. */
function CopyButton({ value, label = "কপি" }) {
  const [done, setDone] = useState(false);
  useEffect(() => {
    if (!done) return undefined;
    const timer = setTimeout(() => setDone(false), 2000);
    return () => clearTimeout(timer);
  }, [done]);
  return (
    <button
      type="button"
      disabled={!value}
      onClick={async () => setDone(await copyText(value))}
      className={`${ACTION_BTN} ${done ? "bg-[#E6F7F5] text-[#0B6E63]" : "bg-[#F9FAFB] text-[#344054] hover:bg-[#EEF4FF] hover:text-[#2554C7]"}`}
    >
      <i className={`ti ${done ? "ti-check" : "ti-copy"}`} aria-hidden="true" /> {done ? "কপি হয়েছে" : label}
    </button>
  );
}

function emptyForm(channel = "messenger") {
  return { channel, external_id: "", display_name: "", graph_version: "v21.0", active: true,
    access_token: "", verify_token: "", app_secret: "" };
}

// one Page / number of the "add" form: only what differs between them (ID, name, its own token)
const emptyRow = () => ({ key: Math.random().toString(36).slice(2), external_id: "", display_name: "", access_token: "" });

export default function SocialSetupSection({ onBack }) {
  const [channels, setChannels] = useState([]);
  const [webhookUrl, setWebhookUrl] = useState("");
  const [platforms, setPlatforms] = useState({});  // channel type -> its shared setup (masked)
  const [form, setForm] = useState(null);  // the open setup form of one platform (shared values)
  const [rows, setRows] = useState([]);  // …and its Pages / numbers (existing ones + new lines)
  const [sharedHints, setSharedHints] = useState(null);
  const [testResults, setTestResults] = useState({});
  const [busyId, setBusyId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [verifyCopied, setVerifyCopied] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const [formError, setFormError] = useState("");
  const [discovery, setDiscovery] = useState(null);
  const [discoveryBusy, setDiscoveryBusy] = useState(false);
  const [importBusy, setImportBusy] = useState(false);
  const [discoveryError, setDiscoveryError] = useState("");
  const [params, setParams] = useSearchParams();
  const [loginApp, setLoginApp] = useState(null);  // the Meta app to sign in to: { app_id, app_secret }

  const load = useCallback(async () => {
    try {
      const response = await listSocialChannels();
      const list = response.data.channels || [];
      setChannels(list);
      setWebhookUrl(response.data.webhook_url || "");
      setError("");
      const types = [...new Set(list.filter((c) => c.id).map((c) => c.channel))];
      const shared = await Promise.all(types.map((t) => getPlatformSetup(t).then(({ data }) => [t, data.shared]).catch(() => [t, null])));
      setPlatforms(Object.fromEntries(shared));
    } catch (err) {
      setError(errorText(err, "সোশ্যাল চ্যানেল লোড করা যায়নি।"));
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useRealtimeRefresh(["social_channels"], load);

  const formChannel = form && form.target === "shared" ? form.channel : null;
  // editing the shared group: its saved values are shown as "সংরক্ষিত …" (a new form starts completely empty)
  useEffect(() => {
    if (!formChannel) return;
    setSharedHints(null);
    getPlatformSetup(formChannel)
      .then(({ data }) => {
        setSharedHints(data.shared);
        setForm((current) => {
          if (!current) return current;
          const next = { ...current };
          if (!current.graph_version_touched) next.graph_version = data.shared.graph_version || current.graph_version;
          // prefill the saved verify token so it can be reused / copied again (not a secret — see backend note)
          if (data.shared.verify_token_value && !current.verify_token) next.verify_token = data.shared.verify_token_value;
          return next;
        });
      })
      .catch(() => setSharedHints(null));
  }, [formChannel]);

  useEffect(() => {
    if (!saved) return undefined;
    const timer = setTimeout(() => setSaved(false), 2500);
    return () => clearTimeout(timer);
  }, [saved]);
  useEffect(() => {
    if (!verifyCopied) return undefined;
    const timer = setTimeout(() => setVerifyCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [verifyCopied]);
  useEffect(() => {
    if (!form) return undefined;
    const onKey = (event) => event.key === "Escape" && !busy && closeForm();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [form, busy]);

  function rowsOf(items, addEmpty) {
    const existing = items.map((c) => ({
      key: c.id, id: c.id, external_id: c.external_id, display_name: c.display_name, access_token: "",
      active: c.active, own_token: Boolean(c.own?.access_token), token_hint: c.access_token_hint || "",
    }));
    return addEmpty || existing.length === 0 ? [...existing, { ...emptyRow(), active: true }] : existing;
  }

  function resetMessages() {
    setSaved(false);
    setError("");
    setFormError("");
    setVerifyCopied(false);
  }

  /** "নতুন চ্যানেল যোগ করুন": a completely new setup — no saved values, no existing Pages. */
  function openNew() {
    setForm({ ...emptyForm("messenger"), target: "new", fixed: false });
    setRows([{ ...emptyRow(), active: true }]);
    setSharedHints(null);
    resetMessages();
  }

  /** A card's "সম্পাদনা": that setup (one Meta app) — its saved values on top, its Pages below (+ new lines). */
  function openGroup(group) {
    const shared = group.items.some((c) => c.uses_shared);
    setForm({ ...emptyForm(group.meta.key), target: shared ? "shared" : "own", fixed: true,
      app_name: group.items.find((c) => c.app_name)?.app_name || "" });
    setRows(rowsOf(group.items, false));
    if (!shared) {
      const first = group.items[0] || {};
      setSharedHints({ app_secret_set: first.app_secret_set, app_secret_hint: first.app_secret_hint,
        verify_token_set: first.verify_token_set, verify_token_hint: first.verify_token_hint });
    }
    setSaved(false);
    setError("");
    setFormError("");
    setVerifyCopied(false);
  }

  function setRow(key, patch) {
    setRows((current) => current.map((row) => (row.key === key ? { ...row, ...patch } : row)));
  }

  function setField(name, value) {
    setSaved(false);
    setForm((current) => ({ ...current, [name]: value }));
  }

  function changeType(type) {
    if (type === "youtube" || channelMeta(type).notMeta) {
      // Telegram / YouTube are not Meta apps: each has its own card (bot token / Google sign-in) — go there
      closeForm();
      requestAnimationFrame(() => {
        const card = document.getElementById(type === "youtube" ? "youtube-card" : "telegram-bot-card");
        card?.scrollIntoView({ behavior: "smooth", block: "center" });
        card?.querySelector("input, button")?.focus({ preventScroll: true });
      });
      return;
    }
    setField("channel", type);
    setRows([{ ...emptyRow(), active: true }]);
  }

  async function saveForm(event) {
    event.preventDefault();
    if (!form || busy) return;
    const items = rows.filter((row) => row.external_id.trim());
    if (items.length === 0) {
      setFormError(`অন্তত একটি ${meta.idLabel} দিন।`);
      return;
    }
    if (form.target === "new" && (!form.app_secret.trim() || !form.verify_token.trim())) {
      setFormError("Meta App Secret ও Verify Token দিন।");
      return;
    }
    setBusy(true);
    setFormError("");
    try {
      await savePlatformSetup(form.channel, {
        target: form.target,
        app_name: form.app_name || "",
        shared: { verify_token: form.verify_token, app_secret: form.app_secret, access_token: form.access_token,
          graph_version: form.graph_version },
        items: items.map((row) => ({ id: row.id || null, external_id: row.external_id.trim(), display_name: row.display_name,
          access_token: row.access_token, active: row.active !== false })),
      });
      await load();
      setForm(null);
      setSaved(true);
    } catch (err) {
      setFormError(errorText(err, "সংরক্ষণ করা যায়নি।"));
    } finally {
      setBusy(false);
    }
  }

  async function toggleActive(channel) {
    setBusyId(channel.id);
    setError("");
    try {
      const response = await updateSocialChannel(channel.id, { active: !channel.active });
      setChannels((current) => current.map((item) => item.id === channel.id ? { ...item, ...response.data } : item));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusyId(null);
    }
  }

  async function removeChannel(channel) {
    if (!window.confirm(`“${channel.display_name || channel.external_id}” মুছবেন?`)) return;
    setBusyId(channel.id);
    setError("");
    try {
      await deleteSocialChannel(channel.id);
      setChannels((current) => current.filter((item) => item.id !== channel.id));
    } catch (err) {
      setError(errorText(err, "মোছা যায়নি। কথোপকথন থাকলে নিষ্ক্রিয় করুন।"));
    } finally {
      setBusyId(null);
    }
  }

  async function runChannelAction(channel, action) {
    setBusyId(channel.id);
    setError("");
    try {
      const response = action === "test" ? await testSocialChannel(channel.id) : await subscribeSocialChannel(channel.id);
      setTestResults((current) => ({ ...current, [channel.id]: response.data }));
    } catch (err) {
      setTestResults((current) => ({ ...current, [channel.id]: { ok: false, message: errorText(err) } }));
    } finally {
      setBusyId(null);
    }
  }

  async function discoverPages(channel, groupKey) {
    setDiscoveryBusy(true);
    setError("");
    setDiscoveryError("");
    setDiscovery(null);
    try {
      const { data } = await discoverPlatformPages(channel);
      setDiscovery({
        channel,
        groupKey,
        items: data.items || [],
        selected: (data.items || []).filter((item) => !item.added).map((item) => item.external_id),
      });
    } catch (err) {
      setError(errorText(err, "Meta থেকে Page তালিকা আনা যায়নি।"));
    } finally {
      setDiscoveryBusy(false);
    }
  }

  async function connectFacebook() {
    setDiscoveryBusy(true);
    setError("");
    try {
      window.location.assign((await startMetaLogin(loginApp || {})).data.url);
    } catch (err) {
      setError(errorText(err, "Facebook-এ সংযোগ শুরু করা যায়নি।"));
      setDiscoveryBusy(false);
    }
  }

  // Facebook sent the browser back here: show the account's Pages at once
  const metaResult = params.get("meta");
  const metaCard = channels.find((c) => c.id && c.channel === "messenger" && c.uses_shared);
  const metaGroup = metaCard ? `messenger:${metaCard.cred_group || "-"}` : "";
  useEffect(() => {
    if (!metaResult || !metaGroup) return;  // the cards are loaded first (loading clears the error line)
    if (metaResult === "ok") discoverPages("messenger", metaGroup);
    else setError(params.get("note") || "Facebook-এ সংযোগ হয়নি।");
    const next = new URLSearchParams(params);
    next.delete("meta"); next.delete("note");
    setParams(next, { replace: true });
  }, [metaResult, metaGroup, params, setParams]);

  function toggleDiscoveredPage(externalId) {
    setDiscovery((current) => {
      if (!current) return current;
      const selected = new Set(current.selected);
      if (selected.has(externalId)) selected.delete(externalId);
      else selected.add(externalId);
      return { ...current, selected: [...selected] };
    });
  }

  async function importPages() {
    if (!discovery?.selected.length || importBusy) return;
    const moving = discovery.items.filter((item) => item.added && !item.belongs_to_this_app && discovery.selected.includes(item.external_id));
    if (moving.length && !window.confirm(`${moving.map((item) => item.display_name || item.external_id).join(", ")} এখন অন্য Meta অ্যাপে চলছে। এই অ্যাপে আনলে আগের সংযোগ বদলে যাবে। নতুন অ্যাপটি Development মোডে থাকলে সাধারণ অতিথির মেসেজ আর আসবে না। আনবেন?`)) return;
    setImportBusy(true);
    setDiscoveryError("");
    try {
      const { data } = await importPlatformPages(discovery.channel, discovery.selected, moving.length > 0);
      await load();
      setDiscovery(null);
      setSaved(true);
      if (data.skipped) setError(`${data.skipped}টি Page অন্য Meta অ্যাপের—সেগুলো পরিবর্তন করা হয়নি।`);
    } catch (err) {
      setDiscoveryError(errorText(err, "Page যোগ করা যায়নি।"));
    } finally {
      setImportBusy(false);
    }
  }

  async function generateVerifyToken() {
    const token = randomToken();
    setField("verify_token", token);
    setVerifyCopied(await copyText(token));
  }

  function closeForm() {
    setForm(null);
    setFormError("");
  }

  const meta = channelMeta(form?.channel);
  // one card per setup: the platform + the Meta app (same App Secret / Verify Token) its Pages use
  const groups = META_CHANNELS.flatMap((c) => {
    const items = channels.filter((ch) => ch.id && ch.channel === c.key);
    const keys = [...new Set(items.map((ch) => ch.cred_group || "-"))];
    keys.sort((x, y) => Number(items.some((ch) => (ch.cred_group || "-") === y && ch.uses_shared)) - Number(items.some((ch) => (ch.cred_group || "-") === x && ch.uses_shared)));
    return keys.map((key, index) => ({ key: `${c.key}:${key}`, meta: c, index, many: keys.length > 1,
      items: items.filter((ch) => (ch.cred_group || "-") === key) }));
  });
  const legacy = channels.filter((c) => !c.id);
  const unit = (type) => (type === "whatsapp" ? "নম্বর" : type === "instagram" ? "অ্যাকাউন্ট" : "Page");

  return (
    <main className="mx-auto max-w-4xl space-y-3 px-3 py-3">
      {onBack && <button onClick={onBack} className="back-button">ফিরে যান</button>}
      <ErrorLine>{error}</ErrorLine>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-black text-[#101828]">Page ও নম্বর ({channels.filter((c) => c.id).length})</h2>
        <Btn onClick={openNew}>
          <i className="ti ti-plus" aria-hidden="true" /> নতুন চ্যানেল যোগ করুন
        </Btn>
      </div>

      {groups.length === 0 && legacy.length === 0 && (
        <Card className="p-6 text-center text-sm text-[#667085]">এখনো কোনো চ্যানেল নেই।</Card>
      )}

      {groups.map((group) => {
        const { meta: g, items } = group;
        const shared = items.some((c) => c.uses_shared) ? (platforms[g.key] || {}) : (items[0] || {});
        const appName = items.find((c) => c.app_name)?.app_name || "";
        return (
          <Card key={group.key} className="overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-[#F2F4F7] px-4 py-3">
              <span className={`flex h-8 w-8 items-center justify-center rounded-lg text-white ${g.color || "bg-[#2554C7]"}`}>
                <i className={`ti ${g.icon}`} aria-hidden="true" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-sm font-black text-[#101828]">{g.typeLabel}{appName ? ` — ${appName}` : group.many ? ` — অ্যাপ ${group.index + 1}` : ""} <span className="font-semibold text-[#98A2B3]">({items.length})</span></div>
                <div className="mt-0.5 flex flex-wrap gap-1 text-[11px]">
                  {[["verify_token", "Verify"], ["app_secret", "App Secret"], ["access_token", "Access"]].map(([key, label]) => (
                    <Badge key={key} tone={shared[`${key}_set`] ? "teal" : key === "access_token" ? "gray" : "red"}>
                      {label} {shared[`${key}_set`] ? shared[`${key}_hint`] : key === "access_token" ? "—" : "নেই"}
                    </Badge>
                  ))}
                  {(shared.graph_version || items[0]?.graph_version) && <Badge tone="gray">{shared.graph_version || items[0]?.graph_version}</Badge>}
                </div>
              </div>
              <Btn variant="outline" onClick={() => openGroup(group)}>
                <i className="ti ti-edit" aria-hidden="true" /> সম্পাদনা / নতুন {unit(g.key)}
              </Btn>
              {g.key === "messenger" && items.some((item) => item.uses_shared) && (
                <Btn variant="outline" disabled={discoveryBusy || importBusy} aria-expanded={Boolean(loginApp)}
                  onClick={() => setLoginApp((cur) => (cur ? null : { app_id: platforms.messenger?.app_id || "", app_secret: "" }))}>
                  <i className="ti ti-brand-facebook" aria-hidden="true" /> Facebook দিয়ে সংযোগ
                </Btn>
              )}
              {items.some((item) => item.uses_shared) && (platforms[g.key]?.access_token_set || platforms[g.key]?.login_token_set) && (
                <Btn variant="outline" disabled={discoveryBusy || importBusy} onClick={() => discoverPages(g.key, group.key)}>
                  <i className={`ti ${discoveryBusy ? "ti-loader-2 animate-spin" : "ti-brand-meta"}`} aria-hidden="true" />
                  Meta থেকে {unit(g.key)} আনুন
                </Btn>
              )}
            </div>
            {loginApp && metaGroup === group.key && (
              <form className="grid gap-2 border-b border-[#F2F4F7] bg-[#FCFCFD] px-4 py-3 sm:grid-cols-[1fr_1fr_auto]"
                onSubmit={(event) => { event.preventDefault(); connectFacebook(); }}>
                <input value={loginApp.app_id} onChange={(event) => setLoginApp({ ...loginApp, app_id: event.target.value })}
                  inputMode="numeric" placeholder="Meta App ID" aria-label="Meta App ID" className={`${INPUT} h-9 min-w-0`} />
                <input type="password" autoComplete="new-password" value={loginApp.app_secret}
                  onChange={(event) => setLoginApp({ ...loginApp, app_secret: event.target.value })}
                  placeholder={platforms.messenger?.login_secret_set ? "App Secret (না বদলালে খালি রাখুন)" : "Meta App Secret"}
                  aria-label="Meta App Secret" className={`${INPUT} h-9 min-w-0`} />
                <Btn type="submit" className="h-9" disabled={discoveryBusy || !loginApp.app_id.trim()
                  || (!loginApp.app_secret.trim() && !(platforms.messenger?.login_secret_set && loginApp.app_id.trim() === platforms.messenger?.app_id))}>
                  <i className={`ti ${discoveryBusy ? "ti-loader-2 animate-spin" : "ti-brand-facebook"}`} aria-hidden="true" /> Facebook-এ লগইন
                </Btn>
                <p className="text-[11px] text-[#667085] sm:col-span-3">App ID ও App Secret: developers.facebook.com → আপনার অ্যাপ → App settings → Basic। আগের Page-গুলোর সংযোগ বদলায় না, যতক্ষণ না তালিকা থেকে বেছে আনেন।</p>
              </form>
            )}
            <ul className="divide-y divide-[#F2F4F7]">
              {items.map((channel) => {
                const result = testResults[channel.id];
                return (
                  <li key={channel.id} className="space-y-2 px-4 py-2.5">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-sm font-bold text-[#101828]">{channel.display_name || channel.external_id}</span>
                          <Badge tone={channel.active ? "teal" : "amber"}>{channel.active ? "সক্রিয়" : "নিষ্ক্রিয়"}</Badge>
                          {channel.own?.access_token && <Badge tone="gray">নিজের টোকেন</Badge>}
                        </div>
                        <div className="text-[11px] text-[#98A2B3]">
                          {g.idLabel}: {channel.external_id}{channel.created_at && ` · সেটআপ: ${formatDateTime(channel.created_at)}`}
                        </div>
                      </div>
                      <div className="flex flex-wrap gap-1">
                        <Btn variant="ghost" disabled={busyId === channel.id} onClick={() => runChannelAction(channel, "test")}>পরীক্ষা</Btn>
                        {g.canSubscribe && <Btn variant="ghost" disabled={busyId === channel.id} onClick={() => runChannelAction(channel, "subscribe")}>সাবস্ক্রাইব</Btn>}
                        <Btn variant="ghost" disabled={busyId === channel.id} onClick={() => toggleActive(channel)}>{channel.active ? "নিষ্ক্রিয়" : "সক্রিয়"}</Btn>
                        <Btn variant="ghost" disabled={busyId === channel.id} onClick={() => removeChannel(channel)}>
                          <i className="ti ti-trash text-[#D92D20]" aria-label="মুছুন" />
                        </Btn>
                      </div>
                    </div>
                    {result && <p className={`text-xs ${result.ok ? "text-[#0B6E63]" : "text-[#B42318]"}`}>{result.ok ? "✓ " : ""}{result.message}</p>}
                    <HistoryImport channel={channel} />
                  </li>
                );
              })}
            </ul>
            {discovery?.groupKey === group.key && (
              <div className="space-y-2 border-t border-[#F2F4F7] bg-[#FCFCFD] px-4 py-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="text-xs font-bold text-[#344054]">Meta অ্যাকাউন্টের {unit(g.key)}</div>
                  <button type="button" onClick={() => setDiscovery(null)} className="text-xs font-semibold text-[#667085] hover:text-[#101828]">বন্ধ</button>
                </div>
                <p className="text-[11px] text-[#667085]">
                  নির্বাচিত {unit(g.key)} যোগ হবে। প্রতিটি অ্যাকাউন্টের নিজস্ব Access Token সার্ভারে সংরক্ষিত হবে; টোকেন ব্রাউজারে দেখানো হয় না।
                </p>
                <div className="max-h-48 space-y-1 overflow-y-auto rounded-lg border border-[#E4E7EC] bg-white p-2">
                  {discovery.items.map((item) => (
                    <label key={item.external_id} className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-xs text-[#344054] hover:bg-[#F9FAFB]`}>
                      <input type="checkbox" checked={discovery.selected.includes(item.external_id)}
                        disabled={importBusy} onChange={() => toggleDiscoveredPage(item.external_id)} />
                      <span className="min-w-0 flex-1 truncate">{item.display_name || item.external_id}</span>
                      <span className="shrink-0 text-[10px]">{item.detail || item.external_id}</span>
                      {item.added && item.belongs_to_this_app && <span className="shrink-0 font-semibold">token আপডেট করা যাবে</span>}
                      {item.added && !item.belongs_to_this_app && <span className="shrink-0 font-semibold">অন্য Meta অ্যাপ</span>}
                    </label>
                  ))}
                  {!discovery.items.length && <p className="p-2 text-center text-xs text-[#667085]">এই Access Token-এ কোনো Page পাওয়া যায়নি।</p>}
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] text-[#667085]">{discovery.selected.length}টি {unit(g.key)} নির্বাচিত</span>
                  <Btn variant="primary" disabled={!discovery.selected.length || importBusy} onClick={importPages}>
                    <i className={`ti ${importBusy ? "ti-loader-2 animate-spin" : "ti-download"}`} aria-hidden="true" />
                    {importBusy ? "যোগ হচ্ছে…" : `নির্বাচিত ${unit(g.key)} যোগ / token আপডেট`}
                  </Btn>
                </div>
                {discoveryError && <p className="text-xs text-[#B42318]">{discoveryError}</p>}
              </div>
            )}
          </Card>
        );
      })}

      {legacy.map((channel) => (
        <Card key={`legacy-${channel.channel}`} className="p-4 text-xs text-[#667085]">
          <Badge tone="amber">পুরোনো</Badge> {channel.display_name} — নতুন চ্যানেল যোগ করে এটি বাদ দিন।
        </Card>
      ))}

      {/* Telegram: the app's own bot (not a Meta app; used by the Hermes report) */}
      <TelegramBotCard />

      {/* YouTube: Google sign-in of the channel owner → videos + comments in ইনবক্স → YouTube */}
      <YouTubeCard />

      {saved && !form && (
        <div className="fixed bottom-4 left-1/2 z-[80] -translate-x-1/2 rounded-xl bg-[#101828] px-4 py-2 text-xs font-semibold text-white shadow-lg">
          <i className="ti ti-circle-check mr-1 text-[#32D583]" aria-hidden="true" /> সংরক্ষিত হয়েছে
        </div>
      )}

      {form && (
        <div className="fixed inset-0 z-[70] flex items-center justify-center bg-[#101828]/40 p-3 backdrop-blur-sm sm:p-6"
          onMouseDown={(event) => event.target === event.currentTarget && !busy && closeForm()}>
          <div role="dialog" aria-modal="true" aria-label={`${meta.typeLabel} সেটআপ`}
            className="flex max-h-[92vh] w-full max-w-2xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl ring-1 ring-black/5">
            <div className="flex items-center gap-2.5 border-b border-[#F2F4F7] px-4 py-2.5">
              <span className={`flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-lg text-white ${meta.color}`}>
                <i className={`ti ${meta.icon} text-lg`} aria-hidden="true" />
              </span>
              <h3 className="min-w-0 flex-1 truncate text-sm font-black text-[#101828]">{form.fixed ? `${meta.typeLabel} সেটআপ` : "নতুন চ্যানেল যোগ করুন"}</h3>
              <button type="button" onClick={closeForm} disabled={busy} aria-label="বন্ধ করুন"
                className="rounded-lg p-1 text-[#667085] transition hover:bg-[#F2F4F7] hover:text-[#101828]">
                <i className="ti ti-x text-lg" aria-hidden="true" />
              </button>
            </div>

            <form onSubmit={saveForm} className="flex min-h-0 flex-1 flex-col">
              <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3 text-xs">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_6rem] sm:items-end">
                  <label className="block font-bold text-[#344054]">চ্যানেলের ধরন
                    <select className={`${INPUT} mt-1`} value={form.channel} disabled={form.fixed} onChange={(event) => changeType(event.target.value)}>
                      {CHANNELS.map((c) => <option key={c.key} value={c.key}>{c.typeLabel}</option>)}
                      <option value="youtube">YouTube চ্যানেল</option>
                    </select>
                  </label>
                  <label className="block font-bold text-[#344054]">অ্যাপের নাম (ঐচ্ছিক)
                    <input className={`${INPUT} mt-1`} value={form.app_name || ""} placeholder="যেমন Main app" maxLength={80}
                      onChange={(event) => setField("app_name", event.target.value)} />
                  </label>
                  <label className="block font-bold text-[#344054]">Graph version
                    <input className={`${INPUT} mt-1`} value={form.graph_version}
                      onChange={(event) => { setField("graph_version", event.target.value); setField("graph_version_touched", true); }} />
                  </label>
                </div>

                <div className="font-bold text-[#344054]">Callback URL
                  <FieldWithActions actions={<CopyButton value={webhookUrl} label="কপি" />}>
                    <input readOnly value={webhookUrl || "লোড হচ্ছে…"} onFocus={(event) => event.target.select()}
                      className="w-full bg-transparent px-3 py-2 font-mono text-xs text-[#101828] outline-none" aria-label="Callback URL" />
                  </FieldWithActions>
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {[["verify_token", "Meta Webhook Verify Token"], ["app_secret", "Meta App Secret"],
                    ["access_token", "User/System Access Token (ঐচ্ছিক)"]].map(([key, label]) => {
                    const hint = sharedHints?.[`${key}_set`] ? sharedHints[`${key}_hint`] : "";
                    const verify = key === "verify_token";
                    const field = (
                      <input type={verify ? "text" : "password"} autoComplete="new-password" spellCheck={false}
                        className={verify ? "w-full min-w-0 bg-transparent px-3 py-2 font-mono text-xs text-[#101828] outline-none" : `${INPUT} mt-1`}
                        value={form[key]} onChange={(event) => setField(key, event.target.value)} placeholder={hint ? `সংরক্ষিত: ${hint}` : ""} aria-label={label} />
                    );
                    return (
                      <div key={key} className={`font-bold text-[#344054] ${key === "access_token" ? "sm:col-span-2" : ""}`}>
                        <span>{label}</span>
                        {verify ? (
                          <FieldWithActions actions={(
                            <>
                              <button type="button" onClick={generateVerifyToken} title="নতুন টোকেন তৈরি করে কপি"
                                className={`${ACTION_BTN} ${verifyCopied ? "bg-[#E6F7F5] text-[#0B6E63]" : "bg-[#2554C7] text-white hover:bg-[#17368F]"}`}>
                                <i className={`ti ${verifyCopied ? "ti-check" : "ti-wand"}`} aria-hidden="true" />
                              </button>
                              <CopyButton value={form.verify_token} label="" />
                            </>
                          )}>
                            {field}
                          </FieldWithActions>
                        ) : field}
                      </div>
                    );
                  })}
                </div>
                {(form.channel === "messenger" || form.channel === "instagram") && (
                  <p className="rounded-lg bg-[#EEF4FF] px-3 py-2 text-[11px] text-[#344054]">
                    একাধিক Page/অ্যাকাউন্টের জন্য Meta থেকে Page আনুন ব্যবহার করুন—প্রতিটির আলাদা token নিজে থেকে সংরক্ষিত হবে। হাতে যোগ করলে প্রতিটি সারিতে সেই Page-এর নিজস্ব Access Token দিন।
                  </p>
                )}

                <div className="space-y-1.5 border-t border-[#F2F4F7] pt-3">
                  <div className="hidden grid-cols-[1fr_1fr_1fr_1.75rem] gap-2 px-0.5 text-[11px] font-bold text-[#667085] sm:grid">
                    <span>{meta.idLabel}</span><span>নাম</span><span>নিজের Access Token</span><span />
                  </div>
                  {rows.map((row) => (
                    <div key={row.key} className="grid grid-cols-1 gap-1.5 sm:grid-cols-[1fr_1fr_1fr_1.75rem] sm:items-center sm:gap-2">
                      <input className={`${INPUT} ${row.id ? "bg-[#F9FAFB] text-[#667085]" : ""}`} inputMode="numeric" value={row.external_id}
                        readOnly={Boolean(row.id)} placeholder={meta.idLabel} aria-label={meta.idLabel}
                        onChange={(event) => setRow(row.key, { external_id: event.target.value.replace(/\D/g, "") })} />
                      <input className={INPUT} value={row.display_name} placeholder="নাম" aria-label="নাম"
                        onChange={(event) => setRow(row.key, { display_name: event.target.value })} />
                      <div className="relative">
                        <input type="password" autoComplete="new-password" spellCheck={false}
                          className={`${INPUT} ${row.own_token || row.access_token ? "pr-8" : ""}`} value={row.access_token}
                          placeholder={row.own_token ? `সংরক্ষিত ${row.token_hint || ""}`.trim()
                            : form.access_token || sharedHints?.access_token_set ? "সাধারণ টোকেন" : "Access Token"}
                          aria-label="নিজের Access Token" onChange={(event) => setRow(row.key, { access_token: event.target.value })} />
                        {(row.own_token || row.access_token) && (
                          <i className={`ti ${row.access_token ? "ti-pencil text-[#2554C7]" : "ti-circle-check-filled text-[#12B76A]"} pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 text-base`}
                            title={row.access_token ? "নতুন টোকেন — সংরক্ষণ করলে বদলাবে" : "টোকেন সংরক্ষিত আছে"} aria-hidden="true" />
                        )}
                      </div>
                      {row.id ? <span /> : (
                        <button type="button" aria-label="বাদ দিন" className="justify-self-end rounded p-1 text-[#98A2B3] hover:text-[#D92D20]"
                          onClick={() => setRows((cur) => cur.filter((r) => r.key !== row.key))}>
                          <i className="ti ti-x" aria-hidden="true" />
                        </button>
                      )}
                    </div>
                  ))}
                  <button type="button" onClick={() => setRows((cur) => [...cur, { ...emptyRow(), active: true }])}
                    className="text-xs font-bold text-[#2554C7] hover:underline">
                    <i className="ti ti-plus mr-0.5" aria-hidden="true" />আরেকটি {unit(form.channel)} যোগ করুন
                  </button>
                </div>
                <ErrorLine>{formError}</ErrorLine>
              </div>

              <div className="flex justify-end gap-2 border-t border-[#F2F4F7] bg-[#FCFCFD] px-4 py-2.5">
                <Btn type="button" variant="outline" onClick={closeForm} disabled={busy}>বাতিল</Btn>
                <Btn type="submit" variant="primary" disabled={busy}>
                  <i className={`ti ${busy ? "ti-loader-2 animate-spin" : "ti-device-floppy"}`} aria-hidden="true" /> {busy ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
                </Btn>
              </div>
            </form>
          </div>
        </div>
      )}
    </main>
  );
}
