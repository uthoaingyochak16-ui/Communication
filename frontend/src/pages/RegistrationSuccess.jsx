import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import useProjectRef from "../hooks/useProjectRef.js";
import { getPublicConfig, getRegistrationEmailStatus, API_BASE, publicOrigin } from "../api/guest.js";
import { arrangeDataKeys } from "../utils/dataArrangement.js";
import QRCode from "qrcode";
import { formatDateTime } from "../utils/format.js";
import { PageTransition } from "../components/PageTransition.jsx";
import RegistrationProgress from "../components/RegistrationProgress.jsx";

// stagger helper for the entrance animation
const stagger = (i) => ({ "--i": i });

const EXCLUDE_KEYS = new Set(["project_id", "source", "email_sent", "email_status", "verify_sig"]);
const SPECIAL_LABELS = { reg_date: "রেজিস্ট্রেশনের তারিখ", reg_id: "রেজিস্ট্রেশন আইডি" };

function titleize(key) {
  return String(key || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export default function RegistrationSuccess() {
  return (
    <PageTransition>
      <RegistrationProgress step={2} completed />
      <RegistrationSuccessPage />
    </PageTransition>
  );
}

function RegistrationSuccessPage() {
  const projectRef = useProjectRef();
  const [searchParams] = useSearchParams();
  const [labelMap, setLabelMap] = useState({});
  const [regData, setRegData] = useState({});
  const [paymentInfo, setPaymentInfo] = useState(null);

  useEffect(() => {
    const paymentParam = searchParams.get("payment");
    const tranId = searchParams.get("tran_id");
    const receiptKey = searchParams.get("k") || ""; // proof from the gateway redirect: opens the full receipt

    if (paymentParam === "success" && tranId) {
      // Fallback only — the status endpoint returns the full registration, so
      // the receipt also works when the gateway opened in another browser/app.
      const backed = localStorage.getItem("pending_payment_event");
      if (backed) {
        try {
          const saved = JSON.parse(backed);
          setRegData(saved.regData || {});
          setLabelMap(saved.labelMap || {});
        } catch { /* ignore broken storage */ }
        localStorage.removeItem("pending_payment_event");
      }
      let cancelled = false;
      let tries = 0;
      const load = () => {
        fetch(`${API_BASE}/api/public/payments/${encodeURIComponent(tranId)}/status?k=${encodeURIComponent(receiptKey)}`)
          .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
          .then((d) => {
            if (cancelled) return;
            setPaymentInfo(d);
            if (d?.labels && Object.keys(d.labels).length) setLabelMap(d.labels);
            if (d?.data && Object.keys(d.data).length) {
              setRegData({
                ...d.data,
                reg_id: d.reg_id,
                reg_date: d.reg_date,
                verify_sig: d.verify_sig || "",
                email_status: d.email_status || "pending",
                email_sent: d.email_status === "sent",
              });
            } else if (d?.reg_id) {
              setRegData((cur) => ({ ...cur, reg_id: cur.reg_id || d.reg_id, email_status: cur.email_status || "pending" }));
            }
            // gateway sometimes confirms a few seconds after the redirect
            if (d?.status === "pending" && tries < 6) {
              tries += 1;
              window.setTimeout(load, 2500);
            }
          })
          .catch(() => !cancelled && setPaymentInfo((cur) => cur || { tran_id: tranId }));
      };
      load();
      return () => { cancelled = true; };
    }

    const ref = projectRef;
    if (!ref) return;
    const raw = sessionStorage.getItem(`qf_last_registration_${ref}`);
    setRegData(raw ? JSON.parse(raw) : {});
  }, [projectRef, searchParams]);

  useEffect(() => {
    if (!projectRef || !regData.reg_id || regData.email_status !== "pending") return;
    let attempts = 0;
    const timer = window.setInterval(async () => {
      attempts += 1;
      try {
        const response = await getRegistrationEmailStatus(projectRef, regData.reg_id);
        const status = response.data.status;
        setRegData((current) => ({
          ...current,
          email_status: status,
          email_sent: Boolean(response.data.email_sent),
        }));
        if (status !== "pending") window.clearInterval(timer);
      } catch {
        if (attempts >= 30) window.clearInterval(timer);
      }
      if (attempts >= 30) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [projectRef, regData.reg_id, regData.email_status]);

  useEffect(() => {
    const paymentParam = searchParams.get("payment");
    if (paymentParam === "success") return;

    if (!projectRef) return;
    getPublicConfig(projectRef)
      .then((res) => {
        const map = {};
        res.data.form_fields.forEach((f) => (map[f.key] = f.label));
        setLabelMap(map);
      })
      .catch(() => { });
  }, [projectRef, searchParams]);

  const orderedKeys = [];
  Object.keys(labelMap).forEach((k) => {
    if (k in regData && !EXCLUDE_KEYS.has(k) && !orderedKeys.includes(k)) orderedKeys.push(k);
  });
  Object.keys(regData).forEach((k) => {
    if (EXCLUDE_KEYS.has(k) || orderedKeys.includes(k) || k === "reg_id" || k === "reg_date") return;
    orderedKeys.push(k);
  });
  if (regData.reg_id) orderedKeys.unshift("reg_id");
  if (regData.reg_date) orderedKeys.push("reg_date");
  const arrangedKeys = [
    ...(regData.reg_id ? ["reg_id"] : []),
    ...arrangeDataKeys(orderedKeys.filter((key) => !["reg_id", "reg_date"].includes(key))),
    ...(regData.reg_date ? ["reg_date"] : []),
  ];

  const isPaymentSuccess = searchParams.get("payment") === "success";
  const paymentPending = isPaymentSuccess && paymentInfo?.status === "pending";
  const eventTitle = paymentInfo?.event_title || "";
  const receiptRows = arrangedKeys.map((key) => ({
    label: SPECIAL_LABELS[key] || labelMap[key] || titleize(key),
    value: formatValue(key, regData[key]),
  }));
  if (paymentInfo?.amount) {
    receiptRows.push({ label: "পরিশোধিত টাকা", value: `৳${paymentInfo.amount}${paymentInfo.status && paymentInfo.status !== "success" ? ` (${paymentInfo.status})` : ""}` });
    if (paymentInfo.tran_id) receiptRows.push({ label: "ট্রানজেকশন আইডি", value: paymentInfo.tran_id });
  }
  // The QR opens the verify page: the server checks the signed ID and shows
  // VALID / INVALID with the full registration (a fake or edited card fails).
  const verifyUrl = regData.reg_id && regData.verify_sig
    ? `${publicOrigin()}/verify/${encodeURIComponent(regData.reg_id)}?s=${encodeURIComponent(regData.verify_sig)}`
    : "";
  const qrText = verifyUrl || [
    eventTitle || "Quantum Foundation — রেজিস্ট্রেশন",
    ...receiptRows.map((row) => `${row.label}: ${row.value}`),
  ].join("\n");

  const detailKeys = arrangedKeys.filter((key) => key !== "reg_id");

  return (
    <div
      className="flex min-h-[100dvh] items-start justify-center px-3 py-4 sm:items-center sm:p-6"
      style={{ fontFamily: "'DM Sans', 'Noto Sans Bengali', sans-serif" }}
    >
      <div
        className="pt-card w-full max-w-[400px] overflow-hidden rounded-2xl border"
        style={{ background: "#FFFFFF", borderColor: "#E2E8F0", boxShadow: "0 18px 44px -20px rgba(15, 23, 42, 0.22)" }}
      >
        {/* Header */}
        <div className="flex items-center gap-3 px-4 pb-3 pt-4 sm:px-5">
          <div className="pt-pop flex h-9 w-9 flex-none items-center justify-center rounded-full" style={{ background: "#ECFDF3", color: "#15803D" }}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" style={{ width: 18, height: 18 }}>
              <path className="pt-draw" pathLength="1" d="M20 6L9 17l-5-5" />
            </svg>
          </div>
          <div className="pt-item min-w-0" style={stagger(0)}>
            <h1 className="text-[17px] font-black leading-tight sm:text-[18px]" style={{ fontFamily: "'Playfair Display', serif", color: "#0F172A" }}>
              {paymentPending ? "পেমেন্ট যাচাই হচ্ছে…" : isPaymentSuccess ? "পেমেন্ট সফল হয়েছে" : "রেজিস্ট্রেশন সফল হয়েছে"}
            </h1>
            <p className="text-[12px] leading-snug" style={{ color: "#64748B" }}>
              {isPaymentSuccess ? "আপনার পেমেন্ট সফলভাবে সম্পন্ন হয়েছে।" : "আপনার আবেদনটি সফলভাবে গৃহীত হয়েছে।"}
            </p>
          </div>
        </div>

        {/* QR + registration ID side by side */}
        {regData.reg_id && (
          <div className="pt-item mx-4 flex items-center gap-3 rounded-xl border p-2.5 sm:mx-5" style={{ ...stagger(1), borderColor: "#E2E8F0", background: "#F8FAFC" }}>
            <RegistrationQr text={qrText} />
            <div className="min-w-0 flex-1">
              <div className="text-[10px] font-semibold uppercase tracking-wide" style={{ color: "#94A3B8" }}>রেজিস্ট্রেশন আইডি</div>
              <div className="break-all font-mono text-[15px] font-black leading-tight sm:text-[16px]" style={{ color: "#0F172A" }}>{regData.reg_id}</div>
              {eventTitle && <div className="mt-1 line-clamp-2 text-[11.5px] font-semibold leading-snug" style={{ color: "#334155" }}>{eventTitle}</div>}
              <div className="mt-1.5 text-[10.5px] leading-snug" style={{ color: "#64748B" }}>QR স্ক্যান করে কার্ডটি সঠিক কিনা যাচাই করুন</div>
            </div>
          </div>
        )}

        {paymentInfo?.amount && (
          <div className="pt-item mx-4 mt-2 flex flex-wrap items-center gap-1.5 sm:mx-5" style={stagger(2)}>
            <span className="rounded-full px-2.5 py-0.5 text-[11px] font-bold" style={{ background: "#EFF6FF", color: "#2563EB" }}>৳{paymentInfo.amount}</span>
            {paymentInfo.card_type && <span className="rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase" style={{ background: "#EFF6FF", color: "#2563EB" }}>{paymentInfo.card_type}</span>}
            {paymentInfo.tran_id && <span className="min-w-0 max-w-full truncate rounded-full px-2.5 py-0.5 text-[11px] font-semibold" style={{ background: "#F1F5F9", color: "#475569" }} title={paymentInfo.tran_id}>ট্রানজেকশন: {paymentInfo.tran_id}</span>}
          </div>
        )}

        {/* Details — long values wrap instead of being cut */}
        <div className="px-4 pb-4 pt-2 sm:px-5">
          {detailKeys.length === 0 ? (
            <div className="py-2 text-center text-[12px]" style={{ color: "#94A3B8" }}>কোনো বিস্তারিত তথ্য নেই</div>
          ) : (
            <dl className="pt-item" style={stagger(3)}>
              {detailKeys.map((key, idx) => (
                <div
                  key={key}
                  className="grid gap-x-3 py-[7px]"
                  style={{ gridTemplateColumns: "minmax(84px, 36%) minmax(0, 1fr)", borderBottom: idx === detailKeys.length - 1 ? "none" : "1px solid #EEF2F6" }}
                >
                  <dt className="text-[11px] font-medium leading-snug" style={{ color: "#64748B" }}>
                    {SPECIAL_LABELS[key] || labelMap[key] || titleize(key)}
                  </dt>
                  <dd className="text-right text-[12.5px] font-semibold leading-snug" style={{ color: "#1E293B", overflowWrap: "anywhere" }}>
                    {formatValue(key, regData[key])}
                  </dd>
                </div>
              ))}
            </dl>
          )}

          {regData.email_sent && (
            <div role="status" className="mt-3 flex items-start gap-2 rounded-xl border px-3 py-2.5" style={{ background: "#F0FDF4", borderColor: "#BBF7D0" }}>
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" className="mt-0.5 flex-none" style={{ width: 16, height: 16, color: "#15803D" }}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M3 7.5l8.1 5.4a1.6 1.6 0 001.8 0L21 7.5M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
              </svg>
              <p className="text-[11.5px] leading-snug" style={{ color: "#166534" }}>
                <b>নিশ্চিতকরণ ইমেইল পাঠানো হয়েছে।</b> ইনবক্স দেখুন — না পেলে Spam / Junk ফোল্ডারও দেখুন।
              </p>
            </div>
          )}

          <div className="pt-item mt-3 flex items-center gap-2" style={stagger(4)}>
            {regData.reg_id && (
              <button
                type="button"
                onClick={() => downloadReceipt({ title: eventTitle, rows: receiptRows, qrText, regId: regData.reg_id, paid: isPaymentSuccess && !paymentPending })}
                className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-full border px-3 py-2 text-[12px] font-bold"
                style={{ borderColor: "#D0D5DD", color: "#344054" }}
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 14, height: 14 }}>
                  <path d="M12 4v11m0 0l-4-4m4 4l4-4M5 20h14" />
                </svg>
                ডাউনলোড
              </button>
            )}
            {verifyUrl ? (
              <a
                href={verifyUrl}
                target="_blank"
                rel="noreferrer"
                className={`inline-flex items-center justify-center gap-1.5 rounded-full px-3 py-2 text-[12px] font-bold text-white ${regData.reg_id ? "flex-1" : "w-full"}`}
                style={{ background: "#15803D" }}
                title="এই রেজিস্ট্রেশনটি আসল কিনা যাচাই করুন"
              >
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" style={{ width: 14, height: 14 }}>
                  <path d="M12 3l7 3v6c0 4.2-3 7.7-7 9-4-1.3-7-4.8-7-9V6l7-3z" /><path d="M9 12l2 2 4-4" />
                </svg>
                যাচাই করুন
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}

function formatValue(key, value) {
  if (value === null || value === undefined || value === "") return "—";
  if (key === "reg_date") {
    const formatted = formatDateTime(value);
    if (formatted) return formatted;
  }
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function RegistrationQr({ text }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let alive = true;
    QRCode.toDataURL(text, { errorCorrectionLevel: "M", margin: 2, width: 360, color: { dark: "#0F172A", light: "#FFFFFF" } })
      .then((url) => alive && setSrc(url))
      .catch(() => QRCode.toDataURL(text.slice(0, 900), { errorCorrectionLevel: "L", margin: 2, width: 360 }).then((url) => alive && setSrc(url)).catch(() => {}));
    return () => { alive = false; };
  }, [text]);
  // a square frame exactly the QR's size (with its white quiet zone) so it scans on any phone
  return (
    <div className="flex-none rounded-lg bg-white p-1 shadow-sm ring-1 ring-slate-200">
      {src
        ? <img src={src} alt="রেজিস্ট্রেশনের QR কোড" className="block h-[104px] w-[104px] sm:h-[116px] sm:w-[116px]" />
        : <div className="h-[104px] w-[104px] animate-pulse rounded bg-slate-100 sm:h-[116px] sm:w-[116px]" />}
    </div>
  );
}

/** Saves the receipt (QR + all data) as a PNG. Canvas uses the device's own
 * fonts, so Bengali text renders correctly (unlike a default-font PDF). */
async function downloadReceipt({ title, rows, qrText, regId, paid }) {
  const scale = 2;
  const width = 560;
  const rowH = 30;
  const qrSize = 220;
  const top = 78 + qrSize + 40;
  const height = top + rows.length * rowH + 56;
  const canvas = document.createElement("canvas");
  canvas.width = width * scale;
  canvas.height = height * scale;
  const ctx = canvas.getContext("2d");
  ctx.scale(scale, scale);
  ctx.fillStyle = "#FFFFFF";
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = "#2554C7";
  ctx.fillRect(0, 0, width, 6);

  const font = "'Noto Sans Bengali', 'DM Sans', Arial, sans-serif";
  ctx.textAlign = "center";
  ctx.fillStyle = "#0F172A";
  ctx.font = `800 18px ${font}`;
  ctx.fillText(title || (paid ? "পেমেন্ট সফল হয়েছে" : "রেজিস্ট্রেশন সফল হয়েছে"), width / 2, 44);
  ctx.fillStyle = "#15803D";
  ctx.font = `700 12px ${font}`;
  ctx.fillText(paid ? "✓ পেমেন্ট সফল হয়েছে" : "✓ রেজিস্ট্রেশন সফল হয়েছে", width / 2, 64);

  const qrUrl = await QRCode.toDataURL(qrText, { errorCorrectionLevel: "M", margin: 1, width: qrSize * scale }).catch(() => "");
  if (qrUrl) {
    const img = new Image();
    await new Promise((resolve) => { img.onload = resolve; img.onerror = resolve; img.src = qrUrl; });
    ctx.drawImage(img, (width - qrSize) / 2, 78, qrSize, qrSize);
  }

  ctx.textAlign = "left";
  rows.forEach((row, i) => {
    const y = top + i * rowH;
    if (i % 2 === 0) {
      ctx.fillStyle = "#F8FAFC";
      ctx.fillRect(28, y - 19, width - 56, rowH);
    }
    ctx.fillStyle = "#64748B";
    ctx.font = `500 12px ${font}`;
    ctx.fillText(fit(ctx, row.label, 190), 40, y);
    ctx.fillStyle = "#0F172A";
    ctx.font = `700 13px ${font}`;
    ctx.textAlign = "right";
    ctx.fillText(fit(ctx, row.value, width - 280), width - 40, y);
    ctx.textAlign = "left";
  });
  ctx.fillStyle = "#94A3B8";
  ctx.font = `500 11px ${font}`;
  ctx.textAlign = "center";
  ctx.fillText("QR স্ক্যান করে কার্ডটি সঠিক কিনা যাচাই করুন · quantummethod.org.bd", width / 2, height - 20);

  const link = document.createElement("a");
  link.download = `registration-${regId || "receipt"}.png`;
  link.href = canvas.toDataURL("image/png");
  document.body.appendChild(link);
  link.click();
  link.remove();
}

function fit(ctx, text, maxWidth) {
  let value = String(text ?? "");
  if (ctx.measureText(value).width <= maxWidth) return value;
  while (value.length > 1 && ctx.measureText(`${value}…`).width > maxWidth) value = value.slice(0, -1);
  return `${value}…`;
}