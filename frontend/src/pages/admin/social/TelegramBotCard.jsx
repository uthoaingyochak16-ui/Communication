import { useEffect, useState } from "react";
import { addTelegramBot, connectTelegramBot, disconnectTelegramBot, getTelegramBot, getTelegramChats, removeTelegramBot,
  setTelegramBotInbox, setTelegramInbox, testTelegramBot } from "../../../api/telegram.js";
import { Badge, Btn, Card, ErrorLine, INPUT, errorText } from "../ui.jsx";

/** সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → the app's one Telegram bot (token from BotFather; checked, kept encrypted).
 *  Used by the Hermes daily report. Recent chats show each chat's ID to copy into a report.
 *  "অতিথির মেসেজ ইনবক্সে আনুন" (19 Dec 2026): guests' private chats with the bot become Social Inbox conversations.
 *  "ইনবক্সের আরও bot" (19 Dec 2026, user: "multi telegram ... add korar feature"): more bots, only for guests' chats. */
export default function TelegramBotCard() {
  const [st, setSt] = useState(null);
  const [token, setToken] = useState("");
  const [editing, setEditing] = useState(false);
  const [chats, setChats] = useState(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");

  useEffect(() => { getTelegramBot().then(({ data }) => setSt(data)).catch((e) => setErr(errorText(e))); }, []);

  async function run(kind, fn) {
    setBusy(kind); setErr(""); setMsg("");
    try { await fn(); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  const connect = () => run("save", async () => {
    setSt((await connectTelegramBot(token.trim())).data);
    setToken(""); setEditing(false); setMsg("সংযুক্ত হয়েছে");
  });
  const disconnect = () => {
    if (!window.confirm("Telegram bot বিচ্ছিন্ন করবেন? Telegram-এ রিপোর্ট যাওয়া বন্ধ হবে।")) return;
    run("off", async () => { setSt((await disconnectTelegramBot()).data); setChats(null); });
  };
  const findChats = () => run("chats", async () => setChats((await getTelegramChats()).data));
  const toggleInbox = () => run("inbox", async () => {
    const on = !st?.inbox;
    setSt((await setTelegramInbox(on)).data);
    setMsg(on ? "এখন থেকে অতিথির Telegram মেসেজ ইনবক্সে আসবে" : "Telegram মেসেজ আর ইনবক্সে আসবে না");
  });
  const [newBot, setNewBot] = useState("");
  const [adding, setAdding] = useState(false);
  const addBot = () => run("add", async () => {
    setSt((await addTelegramBot(newBot.trim())).data);
    setNewBot(""); setAdding(false); setMsg("নতুন bot যোগ হয়েছে — এর মেসেজ ইনবক্সে আসবে");
  });
  const botInbox = (b) => run(`bot:${b.id}`, async () => setSt((await setTelegramBotInbox(b.id, !b.inbox)).data));
  const dropBot = (b) => {
    if (!window.confirm(`@${b.username || b.id} সরাবেন? এর কথোপকথন ইনবক্সে থাকবে, কিন্তু এখান থেকে আর উত্তর যাবে না।`)) return;
    run(`bot:${b.id}`, async () => setSt((await removeTelegramBot(b.id)).data));
  };
  const test = (id) => run(`test:${id}`, async () => { await testTelegramBot(id); setMsg(`পরীক্ষার মেসেজ গেছে: ${id}`); });

  if (!st && !err) return null;
  const connected = Boolean(st?.has_token);
  const showForm = !connected || editing;

  return (
    <div id="telegram-bot-card" className="scroll-mt-24"><Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 border-b border-[#F2F4F7] px-4 py-3">
        <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#229ED9] text-white"><i className="ti ti-brand-telegram" aria-hidden="true" /></span>
        <div className="min-w-0 flex-1">
          <div className="text-sm font-black text-[#101828]">Telegram bot</div>
          <div className="mt-0.5 flex flex-wrap gap-1 text-[11px]">
            {connected
              ? <Badge tone="teal">সংযুক্ত{st.bot?.username ? ` · @${st.bot.username}` : ""}</Badge>
              : <Badge tone="gray">সংযুক্ত নয়</Badge>}
            <Badge tone="gray">Hermes রিপোর্টে ব্যবহার হয়</Badge>
            {connected && st?.inbox && <Badge tone="blue">ইনবক্সে মেসেজ আসে</Badge>}
          </div>
        </div>
        {msg && <span className="text-xs font-semibold text-[#067647]">{msg}</span>}
        {connected && !editing && (
          <>
            <Btn variant="outline" className="h-8" disabled={busy === "chats"} onClick={findChats}><i className="ti ti-users" aria-hidden="true" />Chat ID খুঁজুন</Btn>
            <Btn variant="outline" className="h-8" onClick={() => setEditing(true)}><i className="ti ti-edit" aria-hidden="true" />token বদলান</Btn>
            <Btn variant="danger" className="h-8" disabled={busy === "off"} onClick={disconnect}><i className="ti ti-plug-connected-x" aria-hidden="true" />বিচ্ছিন্ন</Btn>
          </>
        )}
      </div>
      <div className="space-y-3 px-4 py-3">
        {showForm && (
          <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); connect(); }}>
            <input type="password" autoComplete="new-password" value={token} onChange={(e) => setToken(e.target.value)}
              placeholder="Bot token — 123456789:AAE… (BotFather থেকে)" aria-label="Telegram bot token" className={`${INPUT} h-9 min-w-0 flex-1`} />
            <Btn type="submit" className="h-9" disabled={busy === "save" || !token.trim()}>
              <i className={`ti ${busy === "save" ? "ti-loader-2 animate-spin" : "ti-plug-connected"}`} aria-hidden="true" />সংযোগ ও যাচাই
            </Btn>
            {editing && <Btn variant="outline" className="h-9" onClick={() => { setEditing(false); setToken(""); }}>বাতিল</Btn>}
          </form>
        )}
        {connected && !editing && (
          <div className="flex items-start gap-3 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] px-3 py-2.5">
            <button type="button" role="switch" aria-checked={Boolean(st?.inbox)} disabled={busy === "inbox"} onClick={toggleInbox}
              aria-label="অতিথির মেসেজ ইনবক্সে আনুন"
              className={`relative mt-0.5 h-6 w-11 flex-shrink-0 rounded-full transition ${st?.inbox ? "bg-[#229ED9]" : "bg-[#D0D5DD]"} disabled:opacity-60`}>
              <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${st?.inbox ? "left-[22px]" : "left-0.5"}`} />
            </button>
            <div className="min-w-0 text-xs">
              <div className="font-bold text-[#101828]">অতিথির মেসেজ ইনবক্সে আনুন</div>
              <div className="mt-0.5 text-[11px] leading-5 text-[#667085]">
                কেউ Telegram-এ bot{st?.bot?.username ? ` (@${st.bot.username})` : ""}-কে মেসেজ দিলে ইনবক্সে কথোপকথন হবে — Messenger-এর মতো কর্মী বা AI উত্তর দেবে।
                Hermes রিপোর্ট তালিকার chat-গুলো আগের মতো Hermes-এর কমান্ড থাকবে; গ্রুপ / চ্যানেলের মেসেজ ইনবক্সে আসে না।
              </div>
            </div>
          </div>
        )}
        {connected && !editing && (
          <div className="rounded-lg border border-[#E4E7EC]">
            <div className="flex flex-wrap items-center gap-2 px-3 py-2">
              <div className="min-w-0 flex-1 text-xs">
                <div className="font-bold text-[#101828]">ইনবক্সের আরও bot{(st?.bots || []).length ? ` (${st.bots.length})` : ""}</div>
                <div className="text-[11px] text-[#667085]">আলাদা আলাদা Telegram bot — প্রতিটির অতিথির মেসেজ ইনবক্সে আসে, উত্তর যায় সেই bot থেকেই। Hermes রিপোর্টে এগুলো ব্যবহার হয় না।</div>
              </div>
              {!adding && <Btn variant="outline" className="h-8" onClick={() => setAdding(true)}><i className="ti ti-plus" aria-hidden="true" />bot যোগ করুন</Btn>}
            </div>
            {adding && (
              <form className="flex flex-wrap items-center gap-2 border-t border-[#F2F4F7] px-3 py-2" onSubmit={(e) => { e.preventDefault(); addBot(); }}>
                <input type="password" autoComplete="new-password" value={newBot} onChange={(e) => setNewBot(e.target.value)} autoFocus
                  placeholder="নতুন bot-এর token — 123456789:AAE…" aria-label="নতুন Telegram bot token" className={`${INPUT} h-9 min-w-0 flex-1`} />
                <Btn type="submit" className="h-9" disabled={busy === "add" || !newBot.trim()}>
                  <i className={`ti ${busy === "add" ? "ti-loader-2 animate-spin" : "ti-plus"}`} aria-hidden="true" />যাচাই করে যোগ
                </Btn>
                <Btn variant="outline" className="h-9" onClick={() => { setAdding(false); setNewBot(""); }}>বাতিল</Btn>
              </form>
            )}
            {(st?.bots || []).length > 0 && (
              <ul className="divide-y divide-[#F2F4F7] border-t border-[#F2F4F7]">
                {st.bots.map((b) => (
                  <li key={b.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs">
                    <i className="ti ti-brand-telegram text-base text-[#229ED9]" aria-hidden="true" />
                    <span className="min-w-0 flex-1 truncate font-semibold text-[#101828]">
                      {b.name || "Bot"}{b.username ? <span className="ml-1 font-normal text-[#667085]">@{b.username}</span> : null}
                    </span>
                    <button type="button" role="switch" aria-checked={Boolean(b.inbox)} disabled={busy === `bot:${b.id}`} onClick={() => botInbox(b)}
                      aria-label={`@${b.username || b.id}: অতিথির মেসেজ ইনবক্সে আনুন`} title={b.inbox ? "ইনবক্সে মেসেজ আসে — বন্ধ করতে চাপুন" : "বন্ধ — চালু করতে চাপুন"}
                      className={`relative h-5 w-9 flex-shrink-0 rounded-full transition ${b.inbox ? "bg-[#229ED9]" : "bg-[#D0D5DD]"} disabled:opacity-60`}>
                      <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${b.inbox ? "left-[18px]" : "left-0.5"}`} />
                    </button>
                    <Btn variant="ghost" className="h-7 py-0 text-[#B42318]" disabled={busy === `bot:${b.id}`} onClick={() => dropBot(b)}
                      aria-label={`@${b.username || b.id} সরান`}><i className="ti ti-trash" aria-hidden="true" />সরান</Btn>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {showForm && <p className="text-[11px] text-[#667085]">Telegram-এ @BotFather → /newbot → যে token দেয় সেটা এখানে দিন। সংরক্ষণের আগে Telegram-এ যাচাই হয়।</p>}
        <ErrorLine>{err}</ErrorLine>
        {chats && (
          chats.length === 0
            ? <p className="text-xs text-[#667085]">কোনো chat পাওয়া যায়নি — যাকে পাঠাবেন তিনি আগে bot-এ /start দিন (গ্রুপ হলে bot যোগ করে একটা মেসেজ দিন), তারপর আবার খুঁজুন।</p>
            : (
              <ul className="divide-y divide-[#F2F4F7] overflow-hidden rounded-lg border border-[#E4E7EC]">
                {chats.map((c) => (
                  <li key={c.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs">
                    <span className="min-w-0 flex-1 truncate font-semibold text-[#101828]">{c.name || c.username || "—"}</span>
                    <Badge tone="gray">{c.type}</Badge>
                    <code className="rounded bg-[#F2F4F7] px-1.5 py-0.5 font-mono text-[#344054]">{c.id}</code>
                    <Btn variant="ghost" className="h-7 py-0" onClick={() => navigator.clipboard?.writeText(c.id)}><i className="ti ti-copy" aria-hidden="true" />কপি</Btn>
                    <Btn variant="outline" className="h-7 py-0" disabled={busy === `test:${c.id}`} onClick={() => test(c.id)}>পরীক্ষা</Btn>
                  </li>
                ))}
              </ul>
            )
        )}
      </div>
    </Card></div>
  );
}
