import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { disconnectYouTube, getYouTube, saveYouTubeClient, startYouTubeConnect } from "../../../api/youtube.js";
import { Badge, Btn, Card, ErrorLine, INPUT, errorText } from "../ui.jsx";

/** সেটিংস → সোশ্যাল প্ল্যাটফর্ম সংযোগ → YouTube (19 Dec 2026). Google OAuth client (Client ID + Secret, kept
 *  encrypted) → "YouTube-এ সংযোগ" → Google's consent with the channel owner's account → back here (?youtube=ok|fail).
 *  Videos + comments then show in ইনবক্স → পোস্ট. MANY channels (19 Dec 2026, user: "multi channel, account add"):
 *  "আরও চ্যানেল যোগ করুন" = the same consent with another account / channel; each can be removed alone.
 *  backend/app/youtube_inbox.py */
export default function YouTubeCard() {
  const [params, setParams] = useSearchParams();
  const [st, setSt] = useState(null);
  const [cid, setCid] = useState("");
  const [secret, setSecret] = useState("");
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [help, setHelp] = useState(false);

  useEffect(() => { getYouTube().then(({ data }) => { setSt(data); setCid(data.client_id || ""); }).catch((e) => setErr(errorText(e))); }, []);

  // Google sent the browser back here
  useEffect(() => {
    const result = params.get("youtube");
    if (!result) return;
    if (result === "ok") setMsg("YouTube চ্যানেল সংযুক্ত হয়েছে");
    else setErr(params.get("note") || "সংযোগ হয়নি");
    document.getElementById("youtube-card")?.scrollIntoView({ block: "start" });
    const next = new URLSearchParams(params);
    next.delete("youtube"); next.delete("note");
    setParams(next, { replace: true });
  }, [params, setParams]);

  async function run(kind, fn) {
    setBusy(kind); setErr(""); setMsg("");
    try { await fn(); } catch (e) { setErr(errorText(e)); } finally { setBusy(""); }
  }
  const saveKeys = () => run("keys", async () => {
    const { data } = await saveYouTubeClient(cid.trim(), secret.trim());
    setSt(data); setSecret(""); setEditing(false); setMsg("Client সংরক্ষিত — এবার \"YouTube-এ সংযোগ\" চাপুন");
  });
  const connect = () => run("connect", async () => {
    const { data } = await startYouTubeConnect();
    window.location.assign(data.url);
  });
  const disconnect = (c) => {
    if (!window.confirm(`"${c.title || c.id}" বিচ্ছিন্ন করবেন? এর ভিডিও ও কমেন্ট ইনবক্সে আর দেখা যাবে না (YouTube-এ কিছু মোছে না)।`)) return;
    run(`off:${c.id}`, async () => setSt((await disconnectYouTube(c.id)).data));
  };

  if (!st && !err) return null;
  const connected = Boolean(st?.connected);
  const hasClient = Boolean(st?.client_id && st?.has_secret);
  const showKeys = !hasClient || editing;
  const redirect = `${window.location.origin}${st?.callback_path || "/api/social/youtube/callback"}`;
  const chans = st?.channels || (st?.channel ? [st.channel] : []);
  const ch = chans.length === 1 ? chans[0] : null;

  return (
    <div id="youtube-card" className="scroll-mt-24"><Card className="overflow-hidden">
      <div className="flex flex-wrap items-center gap-2 border-b border-[#F2F4F7] px-4 py-3">
        {ch?.thumb
          ? <img src={ch.thumb} alt="" className="h-8 w-8 rounded-lg object-cover" />
          : <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#FF0000] text-white"><i className="ti ti-brand-youtube" aria-hidden="true" /></span>}
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-black text-[#101828]">YouTube{ch?.title ? ` · ${ch.title}` : ""}</div>
          <div className="mt-0.5 flex flex-wrap gap-1 text-[11px]">
            {connected ? <Badge tone="teal">{chans.length > 1 ? `${chans.length}টি চ্যানেল সংযুক্ত` : `সংযুক্ত${ch?.handle ? ` · ${ch.handle}` : ""}`}</Badge> : <Badge tone="gray">সংযুক্ত নয়</Badge>}
            {connected && <Badge tone="gray">ইনবক্স → পোস্ট-এ ভিডিও ও কমেন্ট</Badge>}
          </div>
        </div>
        {msg && <span className="text-xs font-semibold text-[#067647]">{msg}</span>}
        {hasClient && !editing && (
          <>
            <Btn className="h-8" disabled={busy === "connect"} onClick={connect}>
              <i className={`ti ${busy === "connect" ? "ti-loader-2 animate-spin" : connected ? "ti-plus" : "ti-brand-google"}`} aria-hidden="true" />{connected ? "আরও চ্যানেল যোগ করুন" : "YouTube-এ সংযোগ"}
            </Btn>
            <Btn variant="outline" className="h-8" onClick={() => setEditing(true)}><i className="ti ti-key" aria-hidden="true" />Client বদলান</Btn>
          </>
        )}
      </div>
      <div className="space-y-3 px-4 py-3">
        {chans.length > 0 && (
          <ul className="divide-y divide-[#F2F4F7] overflow-hidden rounded-lg border border-[#E4E7EC]" aria-label="সংযুক্ত YouTube চ্যানেল">
            {chans.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-2 px-3 py-2 text-xs">
                {c.thumb ? <img src={c.thumb} alt="" className="h-7 w-7 rounded-full object-cover" referrerPolicy="no-referrer" />
                  : <span className="flex h-7 w-7 items-center justify-center rounded-full bg-[#FEF3F2]"><i className="ti ti-brand-youtube text-[#FF0000]" aria-hidden="true" /></span>}
                <span className="min-w-0 flex-1 truncate font-semibold text-[#101828]">
                  {c.title || c.id}{c.handle ? <span className="ml-1 font-normal text-[#667085]">{c.handle}</span> : null}
                </span>
                <Btn variant="ghost" className="h-7 py-0 text-[#B42318]" disabled={busy === `off:${c.id}`} onClick={() => disconnect(c)}
                  aria-label={`${c.title || c.id} বিচ্ছিন্ন করুন`}><i className="ti ti-plug-connected-x" aria-hidden="true" />বিচ্ছিন্ন</Btn>
              </li>
            ))}
          </ul>
        )}
        {showKeys && (
          <form className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]" onSubmit={(e) => { e.preventDefault(); saveKeys(); }}>
            <input value={cid} onChange={(e) => setCid(e.target.value)} placeholder="Client ID — ….apps.googleusercontent.com"
              aria-label="Google OAuth Client ID" className={`${INPUT} h-9 min-w-0`} />
            <input type="password" autoComplete="new-password" value={secret} onChange={(e) => setSecret(e.target.value)}
              placeholder={st?.has_secret ? "Client Secret (না বদলালে খালি রাখুন)" : "Client Secret — GOCSPX-…"}
              aria-label="Google OAuth Client Secret" className={`${INPUT} h-9 min-w-0`} />
            <div className="flex gap-2">
              <Btn type="submit" className="h-9" disabled={busy === "keys" || !cid.trim() || (!st?.has_secret && !secret.trim())}>
                <i className={`ti ${busy === "keys" ? "ti-loader-2 animate-spin" : "ti-device-floppy"}`} aria-hidden="true" />সংরক্ষণ
              </Btn>
              {editing && <Btn variant="outline" className="h-9" onClick={() => { setEditing(false); setSecret(""); setCid(st?.client_id || ""); }}>বাতিল</Btn>}
            </div>
          </form>
        )}
        <div className="rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] px-3 py-2 text-[11px] leading-5 text-[#475467]">
          <button type="button" className="flex w-full items-center gap-1 text-left font-bold text-[#344054]" onClick={() => setHelp((v) => !v)} aria-expanded={help}>
            <i className={`ti ti-chevron-${help ? "down" : "right"}`} aria-hidden="true" />কীভাবে সংযোগ করবেন
          </button>
          {help && (
            <ol className="mt-1 list-decimal space-y-0.5 pl-5">
              <li>console.cloud.google.com → একটি project → APIs &amp; Services → Library → <b>YouTube Data API v3</b> চালু করুন।</li>
              <li>OAuth consent screen পূরণ করুন (External; চ্যানেলের মালিকের ইমেইল Test user হিসেবে দিন)।</li>
              <li>Credentials → Create credentials → OAuth client ID → <b>Web application</b>। Authorized redirect URI-তে দিন:
                <code className="ml-1 break-all rounded bg-white px-1 py-0.5 font-mono text-[#101828]">{redirect}</code>
                <Btn variant="ghost" className="ml-1 h-6 py-0" onClick={() => navigator.clipboard?.writeText(redirect)}><i className="ti ti-copy" aria-hidden="true" />কপি</Btn>
              </li>
              <li>Client ID ও Client Secret এখানে দিয়ে সংরক্ষণ করুন, তারপর <b>YouTube-এ সংযোগ</b> চাপুন এবং চ্যানেলের মালিকের Google অ্যাকাউন্ট দিয়ে অনুমতি দিন।</li>
              <li>আরেকটি চ্যানেল: <b>আরও চ্যানেল যোগ করুন</b> চেপে সেই চ্যানেলের অ্যাকাউন্ট (বা একই অ্যাকাউন্টের অন্য চ্যানেল) বাছুন। অন্য অ্যাকাউন্ট হলে তার ইমেইলও OAuth consent screen-এ Test user হিসেবে দিন।</li>
              <li>যে ঠিকানায় সফটওয়্যার খোলেন সেটাই redirect URI — ঠিকানা বদলালে (যেমন নতুন tunnel লিংক) Google-এও নতুনটি যোগ করুন। localhost ছাড়া https লাগে।</li>
            </ol>
          )}
        </div>
        <ErrorLine>{err}</ErrorLine>
      </div>
    </Card></div>
  );
}
