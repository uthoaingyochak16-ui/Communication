import { useEffect, useMemo, useState } from "react";
import client from "../../../api/guest.js";

const DAYS = [[0, "সোম"], [1, "মঙ্গল"], [2, "বুধ"], [3, "বৃহস্পতি"], [4, "শুক্র"], [5, "শনি"], [6, "রবি"]];
const INPUT = "h-10 w-full rounded-lg border border-[#D0D5DD] bg-white px-3 text-sm text-[#101828] focus:border-[#84ADFF] focus:outline-none focus:ring-2 focus:ring-[#84ADFF]/30";
const EMPTY = {
  title: "", group_id: "", triggerType: "schedule", frequency: "once", date: "", time: "10:00",
  weekdays: [0], interval_weeks: 1, event: "task_completed", stage: "",
  actionType: "notify", recipients: [], message: "", taskTitle: "", description: "", due_days: 1,
};
const EVENT_LABELS = {
  task_completed: "করণীয় সম্পন্ন হলে", task_due: "করণীয় due/overdue হলে",
  guest_created: "নতুন guest হলে", registration_created: "নতুন registration হলে",
  guest_stage_changed: "Guest-এর stage বদলালে",
};

function makeTrigger(form, today) {
  if (form.triggerType === "event") {
    return { type: "event", event: form.event, stage: form.stage };
  }
  if (form.frequency === "once") return { type: "schedule", frequency: "once", at: `${form.date}T${form.time}` };
  if (form.frequency === "daily") {
    return { type: "schedule", frequency: "daily", time: form.time, start_date: today };
  }
  return {
    type: "schedule", frequency: "weekly", time: form.time,
    start_date: today, weekdays: form.weekdays,
    interval_weeks: Number(form.interval_weeks),
  };
}

function makeAction(form) {
  const recipients = form.recipients;
  if (form.actionType === "task") {
    return { type: "task", recipients, title: form.taskTitle, description: form.description, due_days: Number(form.due_days) };
  }
  return { type: form.actionType, recipients, message: form.message };
}

function fillForm(rule) {
  const trigger = rule.trigger || {};
  const action = rule.action || {};
  let date = "", time = "10:00";
  if (trigger.frequency === "once" && trigger.at) {
    [date, time] = trigger.at.slice(0, 16).split("T");
  } else if (trigger.time) time = trigger.time;
  return {
    ...EMPTY, title: rule.title || "", group_id: rule.group_id || "", triggerType: trigger.type || "schedule",
    frequency: trigger.frequency || "once", date, time, weekdays: trigger.weekdays || [0],
    interval_weeks: trigger.interval_weeks || 1, event: trigger.event || "task_completed",
    stage: trigger.stage || "", actionType: action.type || "notify", recipients: action.recipients || [],
    message: action.message || "", taskTitle: action.title || "", description: action.description || "",
    due_days: action.due_days ?? 1, id: rule.id,
  };
}

function describeTrigger(rule) {
  const trigger = rule.trigger || {};
  if (trigger.type === "event") return EVENT_LABELS[trigger.event] || trigger.event;
  if (trigger.frequency === "once") return `একবার · ${trigger.at?.replace("T", " ") || ""}`;
  if (trigger.frequency === "daily") return `প্রতিদিন · ${trigger.time}`;
  const days = (trigger.weekdays || []).map((day) => DAYS.find(([value]) => value === day)?.[1]).filter(Boolean).join(", ");
  return `প্রতি ${trigger.interval_weeks || 1} সপ্তাহে · ${days} · ${trigger.time}`;
}

export default function ReminderAutomationSection({ onBack }) {
  const [data, setData] = useState(null);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function load() {
    try {
      const { data: result } = await client.get("/api/reminder-automations");
      setData(result);
    } catch (e) {
      setError(e.response?.data?.detail || "Reminder settings লোড করা যায়নি।");
    }
  }
  useEffect(() => { load(); }, []);

  const targets = useMemo(() => {
    if (!data) return [];
    if (!form?.group_id) return data.targets.filter((target) => target.id === data.current_user_id);
    const group = data.groups.find((item) => item.id === form.group_id);
    return group ? data.targets.filter((target) => target.group_ids?.includes(group.id)) : [];
  }, [data, form?.group_id]);

  function change(patch) {
    setError("");
    setNotice("");
    setForm((current) => ({ ...current, ...patch }));
  }

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setNotice("");
    const payload = {
      title: form.title, group_id: form.group_id || null,
      trigger: makeTrigger(form, data.today), action: makeAction(form),
    };
    try {
      const url = `/api/reminder-automations${form.id ? `/${form.id}` : ""}`;
      if (form.id) await client.put(url, payload);
      else await client.post(url, payload);
      setForm(null);
      setNotice("Reminder/automation সংরক্ষণ হয়েছে।");
      await load();
    } catch (e) {
      setError(e.response?.data?.detail || "সংরক্ষণ করা যায়নি।");
    } finally {
      setSaving(false);
    }
  }

  async function toggle(rule) {
    setBusyId(rule.id);
    setError("");
    try {
      await client.patch(`/api/reminder-automations/${rule.id}/enabled`, { enabled: !rule.enabled });
      await load();
    } catch (e) {
      setError(e.response?.data?.detail || "অবস্থা বদলানো যায়নি।");
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-4 px-3 py-3">
      <button onClick={onBack} className="back-button">সেটিংসে ফিরে যান</button>
      <section className="rounded-2xl border border-[#E4E7EC] bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-sm font-bold text-[#101828]">রিমাইন্ডার ও অটোমেশন</h2>
            <p className="mt-1 max-w-2xl text-xs text-[#667085]">
              Hermes দিয়ে reminder তৈরি করুন; এখানে একবার, প্রতিদিন, সাপ্তাহিক বা event condition-এ action চালু/বন্ধ ও বদলান।
              Action কেবল bell notification, internal task বা internal team chat—অতিথিকে কোনো message পাঠায় না।
            </p>
          </div>
          {!form && data && <button type="button" onClick={() => { setError(""); setForm({ ...EMPTY, recipients: [data.current_user_id] }); }}
            className="h-10 rounded-lg bg-[#2554C7] px-4 text-sm font-semibold text-white hover:bg-[#1D3FA8]">
            + নতুন rule
          </button>}
        </div>
        {notice && <p className="mt-3 text-xs font-semibold text-[#067647]">{notice}</p>}
        {error && <p role="alert" className="mt-3 text-xs font-semibold text-[#B42318]">{error}</p>}
        {!data && !error && <p className="py-6 text-sm text-[#667085]">লোড হচ্ছে…</p>}
        {data && !form && (
          <div className="mt-4 space-y-3">
            {data.rules.length === 0 && <p className="rounded-lg bg-[#F9FAFB] p-4 text-sm text-[#667085]">এখনো কোনো reminder বা automation নেই।</p>}
            {data.rules.map((rule) => (
              <article key={rule.id} className="rounded-xl border border-[#E4E7EC] p-4">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-0 flex-1">
                    <h3 className="break-words text-sm font-semibold text-[#101828]">{rule.title}</h3>
                    <p className="mt-1 text-xs text-[#475467]">Trigger: {describeTrigger(rule)}</p>
                    <p className="mt-1 break-words text-xs text-[#667085]">
                      Action: {rule.action.type === "notify" ? "bell notification" : rule.action.type === "task" ? "internal task" : "internal chat"}
                      {" · "}{rule.recipient_names.join(", ")}
                    </p>
                    <p className="mt-1 break-words text-xs text-[#667085]">{rule.action.message || rule.action.title}</p>
                  </div>
                  <label className="flex items-center gap-2 text-xs font-semibold text-[#344054]">
                    <input type="checkbox" checked={rule.enabled} disabled={!rule.can_manage || busyId === rule.id}
                      onChange={() => toggle(rule)} />
                    {rule.enabled ? "চালু" : "বন্ধ"}
                  </label>
                  {rule.can_manage && <button type="button" onClick={() => { setError(""); setForm(fillForm(rule)); }}
                    className="h-9 rounded-lg border border-[#D0D5DD] px-3 text-xs font-semibold text-[#344054]">বদলান</button>}
                </div>
              </article>
            ))}
          </div>
        )}
        {form && data && (
          <form onSubmit={save} className="mt-5 space-y-4 border-t border-[#EAECF0] pt-4">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-[#101828]">{form.id ? "Rule বদলান" : "নতুন reminder/automation"}</h3>
              <button type="button" onClick={() => setForm(null)} className="text-xs font-semibold text-[#475467]">বন্ধ</button>
            </div>
            <label className="block space-y-1 text-xs font-semibold text-[#344054]">
              নাম
              <input required maxLength={160} className={INPUT} value={form.title} onChange={(e) => change({ title: e.target.value })} />
            </label>
            {data.groups.length > 0 && (
              <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                Scope
                <select className={INPUT} value={form.group_id} onChange={(e) => change({ group_id: e.target.value, recipients: e.target.value ? [] : [data.current_user_id] })}>
                  <option value="">শুধু আমার জন্য</option>
                  {data.groups.map((group) => <option key={group.id} value={group.id}>গ্রুপ: {group.name}</option>)}
                </select>
              </label>
            )}
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                Trigger-এর ধরন
                <select className={INPUT} value={form.triggerType} onChange={(e) => change({ triggerType: e.target.value })}>
                  <option value="schedule">সময়সূচি</option><option value="event">Condition / event</option>
                </select>
              </label>
              {form.triggerType === "schedule" ? (
                <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                  Frequency
                  <select className={INPUT} value={form.frequency} onChange={(e) => change({ frequency: e.target.value })}>
                    <option value="once">একবার</option><option value="daily">প্রতিদিন</option><option value="weekly">সাপ্তাহিক</option>
                  </select>
                </label>
              ) : (
                <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                  Condition
                  <select className={INPUT} value={form.event} onChange={(e) => change({ event: e.target.value })}>
                    {Object.entries(EVENT_LABELS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                  </select>
                </label>
              )}
            </div>
            {form.triggerType === "schedule" && (
              <div className="grid gap-3 sm:grid-cols-2">
                {form.frequency === "once" && <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                  তারিখ<input type="date" required className={INPUT} value={form.date} onChange={(e) => change({ date: e.target.value })} />
                </label>}
                <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                  সময়<input type="time" required className={INPUT} value={form.time} onChange={(e) => change({ time: e.target.value })} />
                </label>
                {form.frequency === "weekly" && (
                  <>
                    <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                      কত সপ্তাহ পরপর
                      <input type="number" min="1" max="52" required className={INPUT} value={form.interval_weeks}
                        onChange={(e) => change({ interval_weeks: e.target.value })} />
                    </label>
                    <div className="flex flex-wrap gap-3 sm:col-span-2">
                      {DAYS.map(([day, label]) => <label key={day} className="flex items-center gap-1 text-xs text-[#344054]">
                        <input type="checkbox" checked={form.weekdays.includes(day)}
                          onChange={(e) => change({ weekdays: e.target.checked ? [...form.weekdays, day] : form.weekdays.filter((item) => item !== day) })} />
                        {label}
                      </label>)}
                    </div>
                  </>
                )}
              </div>
            )}
            {form.triggerType === "event" && form.event === "guest_stage_changed" && (
              <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                নির্দিষ্ট stage (ঐচ্ছিক)
                <input maxLength={100} className={INPUT} value={form.stage} onChange={(e) => change({ stage: e.target.value })} />
              </label>
            )}
            <label className="block space-y-1 text-xs font-semibold text-[#344054]">
              Action
              <select className={INPUT} value={form.actionType} onChange={(e) => change({ actionType: e.target.value })}>
                <option value="notify">Bell notification</option><option value="task">Internal task তৈরি</option>
                <option value="chat">Internal chat message</option>
              </select>
            </label>
            <div className="space-y-2">
              <div className="text-xs font-semibold text-[#344054]">প্রাপক (এক বা একাধিক)</div>
              <div className="flex max-h-36 flex-wrap gap-x-4 gap-y-2 overflow-auto rounded-lg border border-[#D0D5DD] p-3">
                {targets.map((target) => <label key={target.id} className="flex items-center gap-1.5 text-xs text-[#344054]">
                  <input type="checkbox" checked={form.recipients.includes(target.id)}
                    onChange={(e) => change({ recipients: e.target.checked ? [...form.recipients, target.id] : form.recipients.filter((id) => id !== target.id) })} />
                  {target.name}
                </label>)}
              </div>
            </div>
            {form.actionType === "task" ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                  Task title<input required maxLength={160} className={INPUT} value={form.taskTitle} onChange={(e) => change({ taskTitle: e.target.value })} />
                </label>
                <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                  Due (দিন পর)<input type="number" min="0" max="365" className={INPUT} value={form.due_days} onChange={(e) => change({ due_days: e.target.value })} />
                </label>
                <label className="block space-y-1 text-xs font-semibold text-[#344054] sm:col-span-2">
                  বিবরণ<textarea maxLength={1000} className={`${INPUT} h-20 py-2`} value={form.description} onChange={(e) => change({ description: e.target.value })} />
                </label>
              </div>
            ) : (
              <label className="block space-y-1 text-xs font-semibold text-[#344054]">
                {form.actionType === "chat" ? "Internal chat message" : "Notification"}<textarea required maxLength={1000}
                  className={`${INPUT} h-20 py-2`} value={form.message} onChange={(e) => change({ message: e.target.value })} />
              </label>
            )}
            <p className="rounded-lg bg-[#FFFAEB] p-3 text-xs text-[#93370D]">
              Automation কেবল নির্বাচিত কর্মীদের জন্য internal action চালায়। Guest-কে Messenger/WhatsApp/email-এ message পাঠায় না।
            </p>
            <div className="flex gap-2">
              <button type="submit" disabled={saving} className="h-10 rounded-lg bg-[#2554C7] px-4 text-sm font-semibold text-white disabled:opacity-50">
                {saving ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ"}
              </button>
              <button type="button" onClick={() => setForm(null)} className="h-10 rounded-lg border border-[#D0D5DD] px-4 text-sm text-[#344054]">বাতিল</button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}
