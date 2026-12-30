import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import useProjectRef, { withProjectParam } from "../hooks/useProjectRef.js";
import { API_BASE, getPublicConfig } from "../api/guest.js";
import RegistrationProgress from "../components/RegistrationProgress.jsx";

const DEFAULT_HELPLINE = "+8801335138633";

const PAYMENT_TEXT = {
  failed: ["পেমেন্ট সম্পন্ন হয়নি", "পেমেন্ট ব্যর্থ হয়েছে। আপনার রেজিস্ট্রেশনের তথ্য সংরক্ষিত আছে — আবার চেষ্টা করলে একই রেজিস্ট্রেশনে পেমেন্ট নেওয়া হবে, নতুন এন্ট্রি হবে না।"],
  cancelled: ["পেমেন্ট বাতিল করা হয়েছে", "আপনি পেমেন্ট বাতিল করেছেন। আপনার তথ্য সংরক্ষিত আছে — আবার চেষ্টা করে পেমেন্ট সম্পন্ন করুন।"],
  pending: ["পেমেন্ট যাচাই হচ্ছে", "পেমেন্ট এখনো নিশ্চিত হয়নি। টাকা কেটে থাকলে কয়েক মিনিট পর এই পেজটি রিলোড করুন অথবা হেল্পলাইনে ট্রানজেকশন আইডি জানান।"],
};

export default function RegistrationError() {
  const projectRef = useProjectRef();
  const [regData, setRegData] = useState({});
  const [errorMsg, setErrorMsg] = useState("সার্ভারের সাথে সংযোগ করা যায়নি। আবার চেষ্টা করুন।");
  const [searchParams] = useSearchParams();
  const paymentState = searchParams.get("payment");
  const tranId = searchParams.get("tran_id");
  const receiptKey = searchParams.get("k") || "";
  const [payment, setPayment] = useState(null);
  const [helpline, setHelpline] = useState(DEFAULT_HELPLINE);

  useEffect(() => {
    if (!projectRef) return;
    getPublicConfig(projectRef)
      .then((res) => { if (res.data?.helpline_number) setHelpline(res.data.helpline_number); })
      .catch(() => { /* keep the default number */ });
  }, [projectRef]);

  useEffect(() => {
    if (paymentState && tranId) {
      fetch(`${API_BASE}/api/public/payments/${encodeURIComponent(tranId)}/status?k=${encodeURIComponent(receiptKey)}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (!d) return;
          if (d.status === "success") {
            window.location.replace(withProjectParam("/register/success", projectRef) + `&payment=success&tran_id=${encodeURIComponent(tranId)}&k=${encodeURIComponent(receiptKey)}`);
            return;
          }
          setPayment(d);
          setRegData({ ...(d.data || {}), reg_id: d.reg_id });
          try { if (d.data) sessionStorage.setItem(`qf_retry_values_${projectRef}`, JSON.stringify(d.data)); } catch { /* ignore */ }
        })
        .catch(() => {});
      return;
    }
    const raw = sessionStorage.getItem(`qf_last_registration_${projectRef}`);
    setRegData(raw ? JSON.parse(raw) : {});
    const msg = sessionStorage.getItem(`qf_error_message_${projectRef}`);
    if (msg) setErrorMsg(msg);
  }, [projectRef, paymentState, tranId]);

  const paymentText = paymentState ? PAYMENT_TEXT[payment?.status || paymentState] || PAYMENT_TEXT.failed : null;

  return (
    <div className="flex min-h-screen items-center justify-center bg-bg px-4 py-6">
      <RegistrationProgress step={2} />
      <div className="w-full max-w-md rounded-2xl border border-border bg-white p-9 text-center shadow-xl">
        <div className="mx-auto mb-4.5 flex h-16 w-16 items-center justify-center rounded-full bg-danger-soft text-danger">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="h-8 w-8">
            <circle cx="12" cy="12" r="9" />
            <path strokeLinecap="round" d="M15 9l-6 6M9 9l6 6" />
          </svg>
        </div>

        <h1 className="font-display text-lg font-black text-danger">{paymentText ? paymentText[0] : "রেজিস্ট্রেশন সংরক্ষিত হয়নি"}</h1>
        <p className="mt-1.5 text-xs text-muted">{paymentText ? (tranId ? `ট্রানজেকশন আইডি: ${tranId}` : "") : "তথ্য সংরক্ষণ নিশ্চিত হয়নি, তাই সফল দেখানো হয়নি।"}</p>

        <div className="mt-5 rounded-lg border border-danger/25 border-l-[3px] border-l-danger bg-danger-soft px-3.5 py-3 text-left text-xs leading-relaxed text-danger-700">
          <strong className="mb-0.5 block text-xs">{paymentText ? "কী হয়েছে" : "কেন ব্যর্থ হলো"}</strong>
          <span>{paymentText ? paymentText[1] : errorMsg}</span>
        </div>

        <div className="mt-3 rounded-lg border border-warning/25 border-l-[3px] border-l-warning bg-warning-soft px-3.5 py-3 text-left text-xs leading-relaxed text-warning">
          <strong className="mb-0.5 block text-xs">এখন কী করবেন</strong>
          <span>“আবার চেষ্টা করুন” চাপুন। একই সমস্যা হলে হেল্পলাইন <a href={`tel:${helpline.replace(/[^\d+]/g, "")}`} className="font-bold underline">{helpline}</a>-এ যোগাযোগ করুন এবং নিচের রেজিস্ট্রেশন আইডি/নাম/মোবাইল জানান।</span>
        </div>

        <div className="mt-5 rounded-xl border border-dashed border-border bg-bg px-4 py-4 text-left">
          <div className="mb-3 text-center text-[10px] font-bold uppercase tracking-wide text-muted">জমা দেওয়া তথ্যের প্রিভিউ</div>
          <Row label="রেজিস্ট্রেশন আইডি" value={regData.reg_id} accent />
          <Row label="নাম" value={regData.full_name} />
          <Row label="মোবাইল" value={regData.mobile} />
          <Row label="ইমেইল" value={regData.email} />
        </div>

        <div className="mt-5 flex flex-col gap-2.5 sm:flex-row">
          <Link
            to={withProjectParam("/register", projectRef)}
            className="flex-1 rounded-full bg-danger px-4 py-3 text-sm font-bold text-white hover:opacity-90"
          >
            আবার চেষ্টা করুন
          </Link>
          <a href={`tel:${helpline.replace(/[^\d+]/g, "")}`} className="flex-1 rounded-full bg-accent px-4 py-3 text-sm font-bold text-white hover:bg-accent-hover">
            হেল্পলাইন
          </a>
          <Link
            to={withProjectParam("/", projectRef)}
            className="flex-1 rounded-full bg-muted px-4 py-3 text-sm font-bold text-white hover:opacity-90"
          >
            হোম
          </Link>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value, accent }) {
  return (
    <div className="flex items-center justify-between gap-3 border-b border-border py-2.5 last:border-none">
      <span className="text-xs text-muted">{label}</span>
      <span className={`text-sm font-semibold ${accent ? "text-accent" : "text-ink"}`}>{value || "---"}</span>
    </div>
  );
}
