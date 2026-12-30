import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { registerAccount } from "../api/guest.js";
import ContactInput from "../components/ContactInput.jsx";
import PasswordInput from "../components/PasswordInput.jsx";
import { INPUT, errorText } from "./admin/ui.jsx";
import { USERNAME_RULES, normalizeUsername, validUsername, suggestUsername } from "../utils/username.js";

function Field({ label, hint, children }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-xs font-bold text-[#344054]">{label}</span>
      {children}
      {hint && <span className="text-[11px] text-[#667085]">{hint}</span>}
    </label>
  );
}

export default function Signup() {
  const navigate = useNavigate();
  const [form, setForm] = useState({ name: "", username: "", email: "", phone: "", password: "", confirm: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [usernameTouched, setUsernameTouched] = useState(false);
  const usernameInvalid = usernameTouched && Boolean(form.username.trim()) && !validUsername(form.username);
  const requestedSuggestion = suggestUsername(form.username.trim() || form.name);
  const usernameSuggestion = requestedSuggestion === "new_user" && form.name.trim() ? suggestUsername(form.name) : requestedSuggestion;

  const set = (key) => (event) => setForm((current) => ({ ...current, [key]: event.target.value }));

  async function handleSubmit(event) {
    event.preventDefault();
    setError("");
    setUsernameTouched(true);
    if (!validUsername(form.username)) return setError(`ইউজারনেমের format সঠিক নয়। ${USERNAME_RULES}`);
    if (form.password !== form.confirm) return setError("দুটি পাসওয়ার্ড মিলছে না।");
    setBusy(true);
    try {
      const { confirm: _confirm, ...payload } = form;
      const res = await registerAccount({ ...payload, username: normalizeUsername(payload.username) });
      sessionStorage.setItem("qf_admin_token", res.data.access_token);
      sessionStorage.setItem("qf_current_user", JSON.stringify(res.data.user));
      window.dispatchEvent(new Event("qf:auth-changed"));
      navigate("/admin", { replace: true });
    } catch (err) {
      setError(errorText(err, "অ্যাকাউন্ট তৈরি করা যায়নি। আবার চেষ্টা করুন।"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F7F9FC] px-4 py-8">
      <div className="w-full max-w-md rounded-2xl border border-[#E4E7EC] bg-white p-6 shadow-sm sm:p-8">
        <div className="flex items-center gap-3">
          <img src="/icon-192.png" alt="Quantum Foundation" className="h-11 w-11 rounded-full object-contain" />
          <div>
            <h1 className="text-lg font-black tracking-tight text-[#101828]">অ্যাকাউন্ট খুলুন</h1>
            <p className="text-xs text-[#667085]">Quantum Foundation প্ল্যাটফর্মে যোগ দিন</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 flex flex-col gap-4">
          <Field label="পুরো নাম">
            <input required className={INPUT} value={form.name} onChange={set("name")} autoComplete="name" />
          </Field>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Field label="ইউজারনেম">
              <input required className={`${INPUT} ${usernameInvalid ? "!border-[#D92D20]" : ""}`} value={form.username} onChange={(event) => { set("username")(event); setError(""); }} onBlur={() => setUsernameTouched(true)} autoComplete="username" autoCapitalize="none" spellCheck={false} aria-invalid={usernameInvalid} aria-describedby={usernameInvalid ? "username-format-error" : undefined} />
            </Field>
            <Field label="মোবাইল">
              <ContactInput kind="phone" required className={INPUT} value={form.phone} onChange={set("phone")} placeholder="01XXXXXXXXX" />
            </Field>
          </div>
          {usernameInvalid && <div id="username-format-error" role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-3 text-xs leading-relaxed text-[#B42318]">
            <p className="font-bold">ইউজারনেমের format সঠিক নয়</p>
            <p className="mt-1">{USERNAME_RULES}</p>
            <p className="mt-1">সঠিক উদাহরণ: <span className="font-semibold">rahim_ahmed · rahim.ahmed · rahim-123</span></p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <span>আপনার দেওয়া নাম থেকে প্রস্তাব: <strong className="break-all">{usernameSuggestion}</strong></span>
              <button type="button" onClick={() => { setForm((current) => ({ ...current, username: usernameSuggestion })); setError(""); }} className="rounded-lg bg-[#2554C7] px-3 py-1.5 font-bold text-white">এই ইউজারনেম ব্যবহার করুন</button>
            </div>
            <p className="mt-1 text-[#667085]">ইউজারনেমটি অন্য কেউ ব্যবহার করছেন কি না, জমা দেওয়ার সময় যাচাই হবে।</p>
          </div>}
          <Field label="ইমেইল">
            <ContactInput kind="email" required className={INPUT} value={form.email} onChange={set("email")} placeholder="name@example.com" />
          </Field>
          <Field label="পাসওয়ার্ড" hint="কমপক্ষে ১০ অক্ষর, একটি বর্ণ ও একটি সংখ্যা">
            <PasswordInput required className={INPUT} value={form.password} onChange={set("password")} autoComplete="new-password" />
          </Field>
          <Field label="পাসওয়ার্ড আবার লিখুন">
            <PasswordInput required className={INPUT} value={form.confirm} onChange={set("confirm")} autoComplete="new-password" />
          </Field>

          {error && (
            <div role="alert" className="rounded-lg bg-[#FEF3F2] px-3 py-2 text-xs font-medium text-[#D92D20]">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={busy}
            className="mt-1 w-full rounded-lg bg-[#2554C7] px-4 py-3 text-sm font-bold text-white transition hover:bg-[#17368F] disabled:opacity-60"
          >
            {busy ? "তৈরি হচ্ছে…" : "অ্যাকাউন্ট তৈরি করুন"}
          </button>
        </form>

        <p className="mt-5 text-center text-xs text-[#667085]">
          আগে থেকেই অ্যাকাউন্ট আছে?{" "}
          <Link to="/admin" className="font-bold text-[#2554C7] hover:underline">
            লগইন করুন
          </Link>
        </p>
      </div>
    </div>
  );
}
