import { useCallback, useEffect, useState } from "react";
import {
  getCommentPeople,
  getCommentPermissions,
  likeSocialComment,
  listSocialAccounts,
  listSocialComments,
  messageSocialCommenter,
  moderateSocialComment,
  replySocialComment,
  scanSocialComments,
  suggestForComment,
} from "../../../api/social.js";
import ReplySuggestions from "./ReplySuggestions.jsx";
import MentionTextarea from "./MentionTextarea.jsx";
import { mentionsIn, tagPerson } from "./mentions.js";
import useDraft from "../../../hooks/useDraft.js";
import useAutoGrow from "../../../hooks/useAutoGrow.js";
import { Badge, Empty, ErrorLine, INPUT, errorText } from "../ui.jsx";
import { EDGE, timeLabel } from "./socialData.js";
import { IconBtn, MiniSelect, MobileFilters, SearchBox, Segmented, ToolBtn } from "./compactControls.jsx";
import { COMMENT_FILTERS, OmniCommentBadges, OmniCommentFilterChips, OmniCommentPanel, useOmniComments } from "./OmniCommentBits.jsx";

const GROUPS = [
  { value: "todo", label: "নতুন", hint: "এখনো উত্তর দেওয়া হয়নি", alert: true },
  { value: "done", label: "উত্তর দেওয়া", hint: "রিপ্লাই দেওয়া বা সম্পন্ন" },
  { value: "removed", label: "লুকানো / মোছা", hint: "লুকানো বা মুছে ফেলা কমেন্ট" },
  { value: "", label: "সব", hint: "সব কমেন্ট" },
];

const PLATFORM = {
  facebook: { label: "Facebook", icon: "ti-brand-facebook", color: "bg-[#1877F2]", channel: "messenger" },
  instagram: { label: "Instagram", icon: "ti-brand-instagram", color: "bg-gradient-to-br from-[#F58529] via-[#DD2A7B] to-[#8134AF]", channel: "instagram" },
};
const PLATFORM_OPTIONS = [
  { value: "", label: "FB + Instagram" },
  { value: "facebook", label: "Facebook" },
  { value: "instagram", label: "Instagram" },
];

const STATUS = {
  new: { label: "নতুন", tone: "amber" },
  replied: { label: "রিপ্লাই দেওয়া", tone: "teal" },
  done: { label: "সম্পন্ন", tone: "gray" },
  hidden: { label: "লুকানো", tone: "gray" },
  deleted: { label: "মোছা হয়েছে", tone: "red" },
};

const DEFAULT_PRIVATE_TEXT = "আসসালামু আলাইকুম! আপনার কমেন্টের জন্য ধন্যবাদ। বিস্তারিত জানাতে এখানে মেসেজ করলাম।";

export default function SocialCommentsTab({ can, onOpenPost }) {
  const [data, setData] = useState({ items: [], groups: {}, total: 0 });
  const [group, setGroup] = useState("todo");
  const [platform, setPlatform] = useState("");
  const [channelId, setChannelId] = useState("");
  const [accounts, setAccounts] = useState([]);
  const [q, setQ] = useState("");
  const [openId, setOpenId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [scanning, setScanning] = useState(false);
  const [problems, setProblems] = useState([]);
  const [aiFilter, setAiFilter] = useState(""); // Omni AI moderation filter
  const omni = useOmniComments(data.items.map((c) => c.id));
  const omniOn = Object.keys(omni.map).length > 0;
  const aiTest = COMMENT_FILTERS.find((f) => f.key === aiFilter)?.test;
  const shownItems = aiTest ? data.items.filter((c) => aiTest(omni.map[c.id])) : data.items;

  useEffect(() => {
    getCommentPermissions().then(({ data }) => setProblems(data.problems || [])).catch(() => {});
  }, []);

  const load = useCallback(async () => {
    try {
      const res = await listSocialComments({
        group: group || undefined, platform: platform || undefined, channel_id: channelId || undefined, q: q || undefined, limit: 200,
      });
      setData(res.data);
      setError("");
    } catch (err) {
      setError(errorText(err));
    }
  }, [group, platform, channelId, q]);

  useEffect(() => {
    const timer = setTimeout(load, 250);
    return () => clearTimeout(timer);
  }, [load]);

  // live: a new comment arrives through the webhook (realtime event) at once; every 30 s as a fallback
  useEffect(() => {
    window.addEventListener("qf:social", load);
    const timer = setInterval(() => document.visibilityState === "visible" && load(), 30000);
    return () => {
      window.removeEventListener("qf:social", load);
      clearInterval(timer);
    };
  }, [load]);

  // Pages and Instagram accounts (WhatsApp has no posts)
  useEffect(() => {
    listSocialAccounts().then((res) => setAccounts(res.data.filter((a) => a.channel !== "whatsapp"))).catch(() => {});
  }, []);

  async function scan() {
    setScanning(true);
    setError("");
    setNotice("");
    try {
      const { data: r } = await scanSocialComments({ posts: 10, channel_id: channelId || undefined });
      setNotice(`${r.accounts}টি Page/অ্যাকাউন্টের শেষ ১০টি পোস্টে ${r.comments}টি কমেন্ট · নতুন ${r.new}টি`);
      if (r.errors?.length) setError(r.errors.join(" | "));
      load();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setScanning(false);
    }
  }

  const shownAccounts = accounts.filter((a) => !platform || a.channel === PLATFORM[platform].channel);
  const pageOptions = [{ value: "", label: "সব Page / অ্যাকাউন্ট" }, ...shownAccounts.map((a) => ({ value: a.id, label: a.name }))];

  return (
    <div className="flex h-full min-h-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <div className="w-full overflow-x-auto sm:w-auto">
          <Segmented
            value={group}
            onChange={(v) => { setGroup(v); setOpenId(null); }}
            items={GROUPS.map((g) => ({ ...g, count: g.value ? data.groups?.[g.value] : data.total }))}
          />
        </div>
        <SearchBox value={q} onChange={setQ} placeholder="কমেন্ট / নাম / পোস্ট…" className="w-full sm:w-52" />
        <MobileFilters count={[platform, channelId].filter(Boolean).length}>
        <MiniSelect label="প্ল্যাটফর্ম" icon="ti-world" value={platform} onChange={(v) => { setPlatform(v); setChannelId(""); }} options={PLATFORM_OPTIONS} />
        {shownAccounts.length > 1 && (
          <MiniSelect label="Page / অ্যাকাউন্ট" icon="ti-building-store" value={channelId} onChange={setChannelId} options={pageOptions} className="max-w-[13rem]" />
        )}
        </MobileFilters>
        <span className="hidden sm:ml-auto sm:block" />
        <ToolBtn icon={`ti-refresh ${scanning ? "animate-spin" : ""}`} onClick={scan} disabled={scanning}
          title="সংযুক্ত সব Page ও Instagram অ্যাকাউন্টের শেষ ১০টি পোস্টের কমেন্ট আনুন">
          <span className="hidden sm:inline">{scanning ? "আনা হচ্ছে…" : "কমেন্ট আনুন"}</span>
        </ToolBtn>
      </div>
      {omniOn && (
        <div className="flex flex-wrap items-center gap-1.5">
          <OmniCommentFilterChips value={aiFilter} onChange={setAiFilter} map={omni.map} items={data.items} />
        </div>
      )}
      {problems.map((p) => (
        <div key={p.channel_id} className="rounded-lg border border-[#FEDF89] bg-[#FFFAEB] px-3 py-2 text-xs text-[#B54708]">
          <p className="font-bold">
            <i className="ti ti-lock-exclamation mr-1" aria-hidden="true" />
            {p.name}: {p.can_read ? "কমেন্টে রিপ্লাই / লাইক / লুকানো যাবে না" : "কমেন্ট আনা ও রিপ্লাই দেওয়া যাচ্ছে না"}
          </p>
          <p className="mt-0.5">
            Page টোকেনে এই Meta অনুমতিগুলো নেই: <b className="font-mono">{p.missing.join(", ")}</b>। Meta for Developers → Graph API Explorer-এ
            এগুলোসহ নতুন Page Access Token নিয়ে <b>সেটআপ → সম্পাদনা</b>-তে বসান, তারপর "Page সাবস্ক্রাইব করুন" চাপুন।
          </p>
        </div>
      ))}
      {notice && (
        <div className="flex items-center justify-between gap-2 rounded-lg bg-[#E6F7F5] px-3 py-1.5 text-xs font-medium text-[#0B6E63]">
          <span>{notice}</span>
          <button type="button" onClick={() => setNotice("")} aria-label="বন্ধ"><i className="ti ti-x" aria-hidden="true" /></button>
        </div>
      )}
      <ErrorLine>{error}</ErrorLine>

      {shownItems.length === 0 && aiFilter ? (
        <Empty flat>এই AI ফিল্টারে কোনো কমেন্ট নেই।</Empty>
      ) : data.items.length === 0 ? (
        <Empty flat>
          {group === "todo" ? "নতুন কোনো কমেন্ট নেই।" : "এখানে কোনো কমেন্ট নেই।"}
          <div className="mt-1 text-xs text-[#98A2B3]">
            কমেন্ট পেতে সেটআপে Page / Instagram অ্যাকাউন্ট "সাবস্ক্রাইব" করুন, অথবা "কমেন্ট আনুন" চাপুন।
          </div>
        </Empty>
      ) : (
        <ul className={`min-h-0 flex-1 divide-y divide-[#F2F4F7] overflow-y-auto border-t border-[#E4E7EC] ${EDGE}`}>
          {shownItems.map((c) => (
            <CommentRow key={c.id} c={c} can={can} onOpenPost={onOpenPost} open={openId === c.id} ev={omni.map[c.id]} omniCanAct={omni.canAct && can("social.comments")}
              onToggle={() => setOpenId(openId === c.id ? null : c.id)} onChanged={() => { load(); omni.reload(); }} />
          ))}
        </ul>
      )}
    </div>
  );
}

function CommentRow({ c, can, onOpenPost, open, ev, omniCanAct, onToggle, onChanged }) {
  const [text, setText, replyDraft] = useDraft(`social-comment-reply:${c.id}`, "");
  const [alsoLike, setAlsoLike] = useState(c.platform === "facebook");
  const [privateText, setPrivateText, privateDraft] = useDraft(`social-comment-message:${c.id}`, "");
  const privateRef = useAutoGrow(privateText, 120);
  const [showPrivate, setShowPrivate] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const status = STATUS[c.status] || STATUS.new;
  const meta = PLATFORM[c.platform] || PLATFORM.facebook;
  const [people, setPeople] = useState([]);
  const [tagged, setTagged] = useState([]);
  const [faceBroken, setFaceBroken] = useState(false);
  const author = c.from_id && c.from_name ? { id: c.from_id, name: c.from_name.replace(/^@/, "") } : null;
  useEffect(() => {
    if (open) getCommentPeople(c.id).then(({ data }) => setPeople(data || [])).catch(() => setPeople([]));
  }, [open, c.id]);
  const manage = can("social.manage");
  const live = c.status !== "deleted";

  async function run(name, fn) {
    setBusy(name);
    setError("");
    try {
      await fn();
      onChanged();
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy("");
    }
  }

  const sendReply = () => run("reply", async () => {
    await replySocialComment(c.id, text.trim(), alsoLike, mentionsIn(text, tagged));
    setText("");
    setTagged([]);
    replyDraft.clear();
  });
  const sendPrivate = () => run("message", async () => {
    await messageSocialCommenter(c.id, (privateText || DEFAULT_PRIVATE_TEXT).trim());
    setPrivateText("");
    privateDraft.clear();
    setShowPrivate(false);
  });
  const act = (action) => run(action, () => moderateSocialComment(c.id, action));
  const remove = () => {
    if (window.confirm(`এই কমেন্টটি ${meta.label} থেকে স্থায়ীভাবে মুছে ফেলবেন?\n\n"${c.message}"\n\n(মুছলে আর ফেরানো যাবে না; লুকালে ফেরানো যায়।)`)) act("delete");
  };

  return (
    <li className={open ? "bg-[#FCFCFD]" : ""}>
      <button type="button" onClick={onToggle} aria-expanded={open}
        className="flex w-full items-center gap-2.5 px-3 py-2 text-left transition hover:bg-[#F9FAFB]">
        <span className="relative flex-shrink-0">
          {c.avatar && !faceBroken ? (
            <img src={c.avatar} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setFaceBroken(true)}
              className="h-8 w-8 rounded-full bg-[#E4E7EC] object-cover" />
          ) : (
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[#E4E7EC] text-xs font-black text-[#475467]">
              {(c.from_name || "?").replace(/^@/, "").charAt(0).toUpperCase()}
            </span>
          )}
          <span className={`absolute -bottom-0.5 -right-0.5 flex h-3.5 w-3.5 items-center justify-center rounded-full border-2 border-white text-white ${meta.color}`}>
            <i className={`ti ${meta.icon} text-[8px]`} aria-hidden="true" />
          </span>
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="truncate text-xs font-bold text-[#101828]">{c.from_name || "অজানা"}</span>
            <span className="flex-shrink-0 text-[10px] text-[#98A2B3]">{timeLabel(c.received_at)}</span>
            {c.channel_name && <span className="hidden truncate text-[10px] text-[#98A2B3] sm:inline">· {c.channel_name}</span>}
            {c.in_thread && <span className="flex-shrink-0 text-[10px] text-[#98A2B3]">· থ্রেডে</span>}
          </div>
          <div className="truncate text-sm text-[#344054]">{c.message || <span className="text-[#98A2B3]">(লেখা নেই)</span>}</div>
        </div>
        <div className="flex flex-shrink-0 items-center gap-1">
          {c.liked && <i className="ti ti-thumb-up text-sm text-[#2554C7]" title="লাইক দেওয়া হয়েছে" aria-label="লাইক দেওয়া হয়েছে" />}
          {c.private_replied && <i className="ti ti-brand-messenger text-sm text-[#2554C7]" title="মেসেজ পাঠানো হয়েছে" aria-label="মেসেজ পাঠানো হয়েছে" />}
          <span className="hidden flex-wrap justify-end gap-1 sm:flex"><OmniCommentBadges ev={ev} /></span>
          <Badge tone={status.tone}>{status.label}</Badge>
          <i className={`ti ${open ? "ti-chevron-up" : "ti-chevron-down"} text-sm text-[#98A2B3]`} aria-hidden="true" />
        </div>
      </button>

      {open && (
        <div className="space-y-2 border-t border-[#F2F4F7] px-3 pb-3 pt-2 text-sm sm:pl-[3.25rem]">
          {c.profile_url && (
            <a href={c.profile_url} target="_blank" rel="noreferrer"
              className="inline-flex items-center gap-1 text-xs font-semibold text-[#2554C7] hover:underline">
              <i className={`ti ${meta.icon}`} aria-hidden="true" />{c.from_name || "কমেন্টকারী"}-এর প্রোফাইল দেখুন
            </a>
          )}
          <p className="whitespace-pre-wrap break-words text-[#101828]">{c.message}</p>
          {c.post_text && (
            <button type="button" disabled={!onOpenPost} onClick={() => onOpenPost?.(c)} title="পুরো পোস্ট ও কমেন্ট ট্রিতে দেখুন"
              className="line-clamp-2 block w-full border-l-2 border-[#D0D5DD] pl-2 text-left text-xs text-[#667085] hover:border-[#2554C7] hover:text-[#2554C7]">
              পোস্ট: {c.post_text}
            </button>
          )}
          {c.error && <p className="text-xs text-[#B42318]">{c.error}</p>}
          {ev && <OmniCommentPanel ev={ev} canAct={omniCanAct} onDone={onChanged} />}
          {c.reply_text && (
            <div className="rounded-lg bg-[#EEF4FF] px-2.5 py-1.5 text-xs text-[#17368F]">
              <b>Page-এর রিপ্লাই:</b> {c.reply_text}
              <span className="ml-1 text-[#667085]">({[c.replied_by_name, timeLabel(c.replied_at)].filter(Boolean).join(" · ")})</span>
            </div>
          )}

          {live && (
            <ReplySuggestions targetKey={c.id} fetcher={() => suggestForComment(c.id)} onPick={(t) => setText(t)} />
          )}
          {live && author && !text.includes(`@${author.name}`) && (
            <button type="button" onClick={() => { setText(tagPerson(text, author)); setTagged((all) => [...all, author]); }}
              className="inline-flex items-center gap-1 rounded-full border border-[#D1E0FF] bg-[#F5F8FF] px-2.5 py-0.5 text-[11px] font-semibold text-[#17368F] hover:border-[#84ADFF]">
              <i className="ti ti-at" aria-hidden="true" />{author.name}-কে ট্যাগ করুন
            </button>
          )}
          {live && (
            <div className="flex items-end gap-1.5">
              <MentionTextarea
                rows={1}
                className={`${INPUT} min-h-[2.25rem] w-full resize-none py-1.5`}
                placeholder={c.reply_text ? "আরেকটি রিপ্লাই… (@ লিখে ট্যাগ করুন)" : "পাবলিক রিপ্লাই লিখুন… (@ লিখে ট্যাগ করুন)"}
                value={text}
                onChange={setText}
                people={people}
                onMention={(m) => setTagged((all) => [...all, m])}
                maxLength={2000}
                aria-label={`${c.from_name || "কমেন্ট"}-এর রিপ্লাই`}
              />
              <ToolBtn variant="primary" icon="ti-send" onClick={sendReply} disabled={!text.trim() || !!busy}>
                {busy === "reply" ? "…" : "রিপ্লাই"}
              </ToolBtn>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-1 border-t border-[#F2F4F7] pt-2">
            {live && c.platform === "facebook" && !c.liked && (
              <label className="mr-1 inline-flex items-center gap-1 text-[11px] text-[#475467]">
                <input type="checkbox" className="h-3.5 w-3.5" checked={alsoLike} onChange={(e) => setAlsoLike(e.target.checked)} /> রিপ্লাইয়ের সঙ্গে লাইক
              </label>
            )}
            {live && c.platform === "facebook" && !c.liked && (
              <IconBtn icon="ti-thumb-up" title="শুধু লাইক" tone="blue" disabled={!!busy} onClick={() => run("like", () => likeSocialComment(c.id))} />
            )}
            {live && c.platform === "facebook" && !c.private_replied && (
              <IconBtn icon="ti-brand-messenger" title="Messenger-এ মেসেজ পাঠান (উত্তর এলে ইনবক্স ও লিডে আসবে)" tone="blue" disabled={!!busy} onClick={() => setShowPrivate((v) => !v)} />
            )}
            {onOpenPost && c.post_id && (
              <IconBtn icon="ti-hierarchy-3" title="পুরো পোস্ট ও কমেন্ট ট্রিতে দেখুন" tone="blue" onClick={() => onOpenPost(c)} />
            )}
            {c.comment_url && (
              <a href={c.comment_url} target="_blank" rel="noreferrer" title={`${meta.label}-এ খুলুন`} aria-label={`${meta.label}-এ খুলুন`}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[15px] text-[#667085] hover:bg-[#F2F4F7] hover:text-[#101828]">
                <i className="ti ti-external-link" aria-hidden="true" />
              </a>
            )}
            <span className="flex-1" />
            {manage && live && c.status === "new" && <IconBtn icon="ti-check" title="সম্পন্ন" tone="teal" disabled={!!busy} onClick={() => act("done")} />}
            {manage && live && c.status === "done" && <IconBtn icon="ti-arrow-back-up" title="আবার নতুনে" disabled={!!busy} onClick={() => act("reopen")} />}
            {manage && live && (c.status === "hidden"
              ? <IconBtn icon="ti-eye" title="আবার দেখান" disabled={!!busy} onClick={() => act("unhide")} />
              : <IconBtn icon="ti-eye-off" title="লুকান" disabled={!!busy} onClick={() => act("hide")} />)}
            {manage && live && <IconBtn icon="ti-trash" title="মুছুন" tone="red" disabled={!!busy} onClick={remove} />}
          </div>

          {showPrivate && (
            <div className="space-y-1.5 rounded-lg border border-[#E4E7EC] bg-white p-2">
              <p className="text-[11px] text-[#667085]">প্রতি কমেন্টে একবার, ৭ দিনের মধ্যে। উত্তর এলে ইনবক্স ও লিড ট্যাবে আসবে।</p>
              <div className="flex items-end gap-1.5">
                <textarea ref={privateRef} rows={1} className={`${INPUT} max-h-32 min-h-9 flex-1 resize-none py-1.5`} value={privateText} placeholder={DEFAULT_PRIVATE_TEXT}
                  onChange={(e) => setPrivateText(e.target.value)} maxLength={2000} aria-label="Messenger মেসেজ" />
                <ToolBtn variant="teal" icon="ti-send" onClick={sendPrivate} disabled={!!busy}>{busy === "message" ? "…" : "পাঠান"}</ToolBtn>
              </div>
            </div>
          )}
          <ErrorLine>{error}</ErrorLine>
        </div>
      )}
    </li>
  );
}
