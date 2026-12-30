import { useState } from "react";
import { createUser } from "../../api/guest.js";
import ContactInput from "../../components/ContactInput.jsx";
import PasswordInput from "../../components/PasswordInput.jsx";
import { Btn, ErrorLine, INPUT, Modal, errorText } from "./ui.jsx";

const EMPTY = { name: "", username: "", email: "", phone: "", designation: "", center: "", password: "" };

function Field({ label, children, className = "" }) {
  return (
    <label className={`flex min-w-0 flex-col gap-1 text-xs font-bold text-[#344054] ${className}`}>
      {label}
      {children}
    </label>
  );
}

/** Super Admin creates an account for somebody else. No role here: roles are only
 *  given when the person is added to a group. */
export function CreateAccountModal({ onClose, onCreated }) {
  const [form, setForm] = useState(EMPTY);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await createUser({ ...form, username: form.username.trim().toLowerCase() });
      onCreated();
    } catch (err) {
      setError(errorText(err, "অ্যাকাউন্ট তৈরি করা যায়নি।"));
      setBusy(false);
    }
  }

  return (
    <Modal title="নতুন অ্যাকাউন্ট" onClose={onClose}>
      <form onSubmit={submit} className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="পুরো নাম" className="sm:col-span-2"><input required className={INPUT} value={form.name} onChange={set("name")} /></Field>
        <Field label="ইউজারনেম"><input required className={INPUT} value={form.username} onChange={set("username")} autoComplete="off" /></Field>
        <Field label="মোবাইল"><ContactInput kind="phone" required className={INPUT} value={form.phone} onChange={set("phone")} placeholder="01XXXXXXXXX" /></Field>
        <Field label="ইমেইল" className="sm:col-span-2"><ContactInput kind="email" required className={INPUT} value={form.email} onChange={set("email")} autoComplete="off" placeholder="name@example.com" /></Field>
        <Field label="পদবি"><input className={INPUT} value={form.designation} onChange={set("designation")} /></Field>
        <Field label="সেন্টার"><input className={INPUT} value={form.center} onChange={set("center")} /></Field>
        <Field label="পাসওয়ার্ড (কমপক্ষে ১০ অক্ষর, ইংরেজি অক্ষর ও সংখ্যা মিলিয়ে)" className="sm:col-span-2">
          <PasswordInput required className={INPUT} value={form.password} onChange={set("password")} autoComplete="new-password" />
        </Field>
        <p className="text-[11px] text-[#667085] sm:col-span-2">অ্যাকাউন্ট খোলার পর “গ্রুপে যোগ করুন” দিয়ে গ্রুপ ও রোল দিন।</p>
        <div className="sm:col-span-2"><ErrorLine>{error}</ErrorLine></div>
        <div className="flex justify-end gap-2 sm:col-span-2">
          <Btn variant="outline" onClick={onClose}>বাতিল</Btn>
          <button type="submit" disabled={busy} className="rounded-lg bg-[#2554C7] px-4 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            {busy ? "তৈরি হচ্ছে…" : "তৈরি করুন"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
