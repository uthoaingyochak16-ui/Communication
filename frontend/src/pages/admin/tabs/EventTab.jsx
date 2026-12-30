import { useCallback, useEffect, useState, useRef } from "react";
import { useAutosave } from "../../../hooks/useAutosave.js";
import { updateEvent, uploadEcard, removeEcard } from "../../../api/guest.js";
import RichInstructionEditor from "../../../components/RichInstructionEditor.jsx";
import ContactInput from "../../../components/ContactInput.jsx";
import { isValidHelpline } from "../../../utils/contactValidation.js";
import { parseDhakaDate } from "../../../utils/format.js";
import { localDateTime } from "../../../utils/localTime.js";

// Big camera photos (8–15 MB) are shrunk in the browser before upload, so the
// upload is quick on mobile data and never hits the size limit.
async function shrinkImage(file, maxSide = 2000) {
  if (!file.type || file.type === "image/gif" || file.size < 1_500_000) return file;
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bitmap.width * scale);
    canvas.height = Math.round(bitmap.height * scale);
    canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.88));
    if (!blob) return file;
    return new File([blob], file.name.replace(/\.[^.]+$/, "") + ".jpg", { type: "image/jpeg" });
  } catch {
    return file; // the server resizes too
  }
}

function toLocalInputValue(iso) {
  if (!iso) return "";
  const date = parseDhakaDate(iso);
  return date ? localDateTime(date).slice(0, 16) : "";
}

export default function EventTab({ project, onSaved }) {
  const [form, setForm] = useState({
    title_part1: project.title_part1 || "",
    title_part2: project.title_part2 || "",
    place: project.place || "",
    event_date: toLocalInputValue(project.event_date),
    display_date: project.display_date || "",
    display_time: project.display_time || "",
    home_registration_instruction: project.home_registration_instruction || "",
    registration_instruction: project.registration_instruction || "",
    max_registrations: project.max_registrations ?? "",
    ecard_image_remote_url: project.ecard_image_remote_url || "",
    helpline_number: project.helpline_number || "",
  });
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");

  const lastEditRef = useRef(0);
  useEffect(() => {
    if (Date.now() - lastEditRef.current < 4000) return;
    setForm({
      title_part1: project.title_part1 || "",
      title_part2: project.title_part2 || "",
      place: project.place || "",
      event_date: toLocalInputValue(project.event_date),
      display_date: project.display_date || "",
      display_time: project.display_time || "",
      home_registration_instruction: project.home_registration_instruction || "",
      registration_instruction: project.registration_instruction || "",
      max_registrations: project.max_registrations ?? "",
      ecard_image_remote_url: project.ecard_image_remote_url || "",
      helpline_number: project.helpline_number || "",
    });
  }, [project]);

  function set(key, val) {
    lastEditRef.current = Date.now(); setForm((f) => ({ ...f, [key]: val }));
  }

  const saveEvent = useCallback(async (current) => {
    try {
      // Only this tab's own fields — payment & email automation live in the Settings tab.
      const res = await updateEvent(project.id, {
        ...current,
        // datetime-local is already the organiser's intended local wall-clock
        // time. Converting it to UTC shifted event/registration times by six
        // hours in Bangladesh and made running events look expired.
        event_date: current.event_date || null,
        max_registrations: current.max_registrations === "" ? null : parseInt(current.max_registrations, 10),
      });
      onSaved(res.data);
      return current;
    } catch (error) {
      const detail = error.response?.data?.detail;
      throw new Error(
        Array.isArray(detail)
          ? detail.map((item) => item.msg).join(", ")
          : detail || "প্রোগ্রাম সংরক্ষণ করা যায়নি।",
      );
    }
  }, [project.id, onSaved]);

  const { isSaving: saving, isSaved: saved, saveError, triggerSave } = useAutosave(
    form, saveEvent, 900,
    // a wrongly typed helpline is not saved until it is fixed (the field shows why)
    !String(form.helpline_number || "").trim() || isValidHelpline(form.helpline_number),
  );

  async function handleSave(e) {
    e.preventDefault();
    try { await triggerSave(); } catch { /* shown via saveError */ }
  }

  async function handleFile(e) {
    const input = e.target;
    const file = input.files?.[0];
    if (!file) return;
    setUploadError("");
    setUploading(true);
    try {
      const ready = await shrinkImage(file);
      const res = await uploadEcard(project.id, ready);
      onSaved(res.data);
      set("ecard_image_remote_url", "");
    } catch (err) {
      setUploadError(err?.response?.data?.detail || err?.message || "ছবি আপলোড ব্যর্থ হয়েছে। আবার চেষ্টা করুন।");
    } finally {
      setUploading(false);
      input.value = ""; // choosing the same file again fires onChange again
    }
  }

  async function handleRemoveImage() {
    if (!confirm("এই প্রোগ্রাম কার্ডের ছবিটি সরিয়ে ফেলবেন?")) return;
    const res = await removeEcard(project.id);
    onSaved(res.data);
  }

  return (
    <form onSubmit={handleSave} className="flex flex-col gap-5">
      <Card title="শিরোনাম" sub="প্রোগ্রামের হেডলাইন — দ্বিতীয় অংশ আলাদা রঙে ইটালিক দেখানো হবে।">
        <div className="grid grid-cols-2 gap-3.5">
          <Field label="শিরোনাম — অংশ ১">
            <input value={form.title_part1} onChange={(e) => set("title_part1", e.target.value)} className="input" />
          </Field>
          <Field label="শিরোনাম — অংশ ২ (আলাদা রঙে)">
            <input value={form.title_part2} onChange={(e) => set("title_part2", e.target.value)} className="input" />
          </Field>
        </div>
      </Card>

      <Card title="তারিখ, সময় ও স্থান">
        <div className="grid grid-cols-2 gap-3.5">
          <Field label="প্রোগ্রামের তারিখ ও সময় (কাউন্টডাউনের জন্য)">
            <input
              type="datetime-local"
              value={form.event_date}
              onChange={(e) => set("event_date", e.target.value)}
              className="input"
            />
          </Field>
          <Field label="স্থান">
            <input value={form.place} onChange={(e) => set("place", e.target.value)} className="input" />
          </Field>
          <Field label="প্রদর্শিত তারিখ (ঐচ্ছিক কাস্টম টেক্সট)">
            <input value={form.display_date} onChange={(e) => set("display_date", e.target.value)} className="input" placeholder="৩০ আগস্ট ২০২৬" />
          </Field>
          <Field label="প্রদর্শিত সময় (ঐচ্ছিক কাস্টম টেক্সট)">
            <input value={form.display_time} onChange={(e) => set("display_time", e.target.value)} className="input" placeholder="বিকাল ৪টা" />
          </Field>
        </div>
        <p className="mt-2 text-[11px] text-[#98A2B3]">প্রদর্শিত তারিখ/সময় খালি রাখলে প্রোগ্রামের তারিখ ও সময় থেকে স্বয়ংক্রিয়ভাবে দেখানো হবে।</p>
      </Card>

      <Card
        title="হেল্পলাইন"
        sub="রেজিস্ট্রেশন ফর্মে যেকোনো ত্রুটি বা সতর্কবার্তার (যেমন আগেই রেজিস্ট্রেশন করা থাকলে) সাথে অতিথিকে এই নম্বর দেখানো হবে। আগের প্রোগ্রামের নম্বর আগে থেকেই বসানো থাকে — চাইলে বদলাতে পারেন।"
      >
        <Field label="হেল্পলাইন নম্বর">
          <ContactInput
            kind="helpline"
            value={form.helpline_number}
            onChange={(e) => set("helpline_number", e.target.value)}
            className="input"
            placeholder="+8801XXXXXXXXX"
          />
        </Field>
      </Card>

      <Card
        title="হোম পেজের নির্দেশনা"
        sub="হোম পেজের রেজিস্ট্রেশন বাটনের উপরে দেখাবে। লম্বা লেখা ছোট স্ক্রল বক্সের মধ্যে থাকবে।"
      >
        <RichInstructionEditor
          value={form.home_registration_instruction}
          onChange={(value) => set("home_registration_instruction", value)}
          placeholder="রেজিস্ট্রেশন করার আগে প্রয়োজনীয় নির্দেশনা লিখুন…"
        />
      </Card>

      <Card
        title="রেজিস্ট্রেশন ফর্মের নির্দেশনা"
        sub="রেজিস্ট্রেশন ফর্মে প্রোগ্রামের শিরোনামের ঠিক নিচে দেখাবে।"
      >
        <RichInstructionEditor
          value={form.registration_instruction}
          onChange={(value) => set("registration_instruction", value)}
          placeholder="ফর্ম পূরণের নিয়ম ও প্রয়োজনীয় তথ্য লিখুন…"
        />
      </Card>

      <Card title="রেজিস্ট্রেশনের সীমা" sub="সিট সংখ্যা নির্ধারণ করুন — এই সংখ্যায় পৌঁছালে রেজিস্ট্রেশন ফর্ম স্বয়ংক্রিয়ভাবে বন্ধ হয়ে যাবে।">
        <div className="flex items-end gap-3.5">
          <Field label="সর্বোচ্চ সিট (খালি রাখলে সীমাহীন)">
            <input
              type="number"
              min="0"
              value={form.max_registrations}
              onChange={(e) => set("max_registrations", e.target.value)}
              className="input"
              placeholder="সীমাহীন"
            />
          </Field>
          <div className="pb-2.5 text-xs font-semibold text-[#667085]">
            এখন পর্যন্ত জমা হয়েছে: <span className="text-[#101828]">{project.registrations_count}</span>
            {project.max_registrations ? ` / ${project.max_registrations}` : ""}
          </div>
        </div>
      </Card>
      <Card title="প্রোগ্রাম কার্ডের ছবি" sub="নিজের ডিভাইস থেকে ছবি আপলোড করুন অথবা অনলাইন ছবির সরাসরি URL ব্যবহার করুন।">
        {project.ecard_image_url && (
          <div className="mb-4 flex items-start gap-4">
            <img
              src={project.ecard_image_url}
              alt="প্রোগ্রাম কার্ডের প্রিভিউ"
              className="h-28 w-40 rounded-lg border border-[#E4E7EC] bg-[#F9FAFB] object-contain"
            />
            <button type="button" onClick={handleRemoveImage} className="btn-danger">
              ছবি সরান
            </button>
          </div>
        )}

        <div className="space-y-4">
          <Field label="অনলাইন ছবির URL">
            <input
              type="url"
              value={form.ecard_image_remote_url}
              onChange={(e) => set("ecard_image_remote_url", e.target.value)}
              className="input"
              placeholder="https://example.com/event-card.jpg"
            />
          </Field>
          <p className="-mt-2 text-[11px] text-[#98A2B3]">
            ছবির সরাসরি লিংক দিন—URL অবশ্যই http:// অথবা https:// দিয়ে শুরু হতে হবে। এরপর “এখনই সংরক্ষণ করুন” চাপুন।
          </p>

          <div className="flex items-center gap-3 text-[10px] font-bold uppercase tracking-wider text-[#98A2B3]">
            <span className="h-px flex-1 bg-[#E4E7EC]" />
            অথবা
            <span className="h-px flex-1 bg-[#E4E7EC]" />
          </div>

          <label className="flex cursor-pointer flex-col items-center gap-1 rounded-xl border border-dashed border-[#D0D5DD] bg-[#FAFBFC] px-4 py-6 text-center hover:border-[#2554C7] hover:bg-[#EEF4FF]">
            <span className="text-sm font-semibold text-[#344054]">{uploading ? "আপলোড হচ্ছে…" : "ডিভাইস থেকে ছবি আপলোড করুন"}</span>
            <span className="text-[11px] text-[#98A2B3]">PNG, JPG, WEBP</span>
            <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" onChange={handleFile} disabled={uploading} className="hidden" />
          </label>
          {uploadError && (
            <p role="alert" className="rounded-lg border border-danger/30 bg-danger-soft px-3 py-2 text-xs font-semibold text-danger">{uploadError}</p>
          )}
        </div>
      </Card>

      <div className="flex items-center gap-3">
        <button type="submit" disabled={saving} className="btn-primary">
          {saving ? "সংরক্ষণ হচ্ছে…" : "এখনই সংরক্ষণ করুন"}
        </button>
        {saved && !saving && <span className="text-xs font-semibold text-[#027A48]">✓ স্বয়ংক্রিয়ভাবে সংরক্ষিত</span>}
        {saveError && <span className="text-xs font-semibold text-[#D92D20]">{saveError}</span>}
      </div>

      <style>{`
        .input { width: 100%; border: 1px solid #E4E7EC; border-radius: 8px; padding: 10px 12px; font-size: 13px; outline: none; }
        .input:focus { border-color: #2554C7; box-shadow: 0 0 0 3px #EEF4FF; }
        .btn-primary { background: #2554C7; color: #fff; font-weight: 700; font-size: 13px; padding: 10px 20px; border-radius: 999px; }
        .btn-primary:hover { background: #17368F; }
        .btn-primary:disabled { opacity: .6; }
        .btn-danger { background: #FEF3F2; color: #D92D20; border: 1px solid #F8B4AC; font-weight: 700; font-size: 12px; padding: 8px 14px; border-radius: 999px; }
      `}</style>
    </form>
  );
}

function Card({ title, sub, children }) {
  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-5">
      <div className="mb-3.5">
        <div className="text-sm font-bold text-[#101828]">{title}</div>
        {sub && <div className="mt-0.5 text-[12px] text-[#667085]">{sub}</div>}
      </div>
      {children}
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[11px] font-bold uppercase tracking-wide text-[#667085]">{label}</span>
      {children}
    </label>
  );
}
