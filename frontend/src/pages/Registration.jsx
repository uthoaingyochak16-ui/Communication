import { useEffect, useRef, useState } from "react";
import DateSelect from "../components/DateSelect.jsx";
import { createPortal } from "react-dom";
import { useMutation, useQueryClient as useQueryGuest } from "@tanstack/react-query";
import useProjectRef, { useEventShareToken, withProjectParam } from "../hooks/useProjectRef.js";

import { checkRegistration, getPublicConfig, submitRegistration } from "../api/guest.js";
import InstructionBox from "../components/InstructionBox.jsx";
import { PageTransition, useTransitionNavigate } from "../components/PageTransition.jsx";
import RegistrationProgress from "../components/RegistrationProgress.jsx";
import { useRealtimeRefresh } from "../realtime/RealtimeContext.jsx";
import { getDeviceId } from "../utils/deviceId.js";
import { EMAIL_HINT, PHONE_HINT, isValidEmail, isValidPhone, phoneKey } from "../utils/contactValidation.js";
import { formatDateTime } from "../utils/format.js";

const DEFAULT_HELPLINE = "+8801335138633";

const isPhoneField = (f) => f.type === "tel" || f.key === "mobile";
const isEmailField = (f) => f.type === "email" || f.key === "email";

// stagger helper for the entrance animation
const stagger = (i) => ({ "--i": i });

function formatError(field, value) {
  if (!String(value ?? "").trim()) return "";
  if (isPhoneField(field) && !isValidPhone(value)) return PHONE_HINT;
  if (isEmailField(field) && !isValidEmail(value)) return EMAIL_HINT;
  return "";
}

export default function Registration() {
  return (
    <PageTransition>
      <RegistrationPage />
    </PageTransition>
  );
}

function RegistrationPage() {
  const projectRef = useProjectRef();
  const shareToken = useEventShareToken();
  const go = useTransitionNavigate();

  const [config, setConfig] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [values, setValues] = useState({});
  const [formError, setFormError] = useState("");
  // after a submit attempt every field shows its phone / e-mail hint, not only the visited ones
  const [submitTried, setSubmitTried] = useState(false);
  // instant duplicate check: the notice of an existing registration, if any
  const [duplicate, setDuplicate] = useState(null);
  const [alertOpen, setAlertOpen] = useState(false);
  // this device already registered the maximum (3) for this program: the form is not shown
  const [deviceLimit, setDeviceLimit] = useState(null);
  const [reviewPending, setReviewPending] = useState(null);

  const queryGuest = useQueryGuest();

  const mutation = useMutation({
    mutationFn: () => submitRegistration(projectRef, values, getDeviceId(), shareToken),
    onSuccess: (res) => {
      queryGuest.invalidateQueries({ queryKey: ["registrations"] });

      if (res.data.device_review_pending) {
        setReviewPending({
          message: "আপনার ৪র্থ রেজিস্ট্রেশনটি অনুমতির জন্য জমা হয়েছে। অনুমতি না হওয়া পর্যন্ত এই ডিভাইস থেকে এই প্রোগ্রামে আর জমা দেওয়া যাবে না।",
          helpline: config?.helpline_number || DEFAULT_HELPLINE,
        });
        return;
      }

      // Paid event: go to the SSLCommerz hosted checkout. The gateway sends the
      // visitor back to /register/success?payment=success&tran_id=… afterwards.
      if (res.data.requires_payment && res.data.payment_url) {
        try {
          localStorage.setItem(
            "pending_payment_event",
            JSON.stringify({
              projectRef,
              regData: { ...res.data.data, reg_id: res.data.reg_id, reg_date: res.data.created_at, verify_sig: res.data.verify_sig || "" },
              labelMap: Object.fromEntries((config?.form_fields || []).map((f) => [f.key, f.label])),
            }),
          );
        } catch { /* storage blocked: the success page still loads the payment status */ }
        window.location.href = res.data.payment_url;
        return;
      }

      sessionStorage.setItem(
        `qf_last_registration_${projectRef}`,
        JSON.stringify({
          ...res.data.data,
          reg_id: res.data.reg_id,
          reg_date: res.data.created_at,
          verify_sig: res.data.verify_sig || "",
          email_sent: Boolean(res.data.email_sent),
          email_status: res.data.email_status || "not_requested",
        })
      );

      go(withProjectParam("/register/success", projectRef, shareToken));
    },
    onError: (err) => {
      const detail = err.response?.data?.detail;
      if (err.response?.status === 409 && detail?.code === "duplicate_registration") {
        setDuplicate(detail); // already registered — pause here, no second entry
        setAlertOpen(true);
        return;
      }
      if (err.response?.status === 409 && detail?.code === "device_limit") {
        setDeviceLimit(detail);
        return;
      }
      if (err.response?.status === 409 && detail?.code === "device_review_pending") {
        setDeviceLimit(detail);
        return;
      }
      try { sessionStorage.setItem(`qf_retry_values_${projectRef}`, JSON.stringify(values)); } catch { /* ignore */ }
      sessionStorage.setItem(
        `qf_last_registration_${projectRef}`,
        JSON.stringify({ ...values, reg_id: "" })
      );
      sessionStorage.setItem(
        `qf_error_message_${projectRef}`,
        err.response?.data?.detail || "সার্ভারের সাথে সংযোগ করা যায়নি। আবার চেষ্টা করুন।"
      );
      go(withProjectParam("/register/error", projectRef, shareToken));
    },
  });

  const submitting = mutation.isPending;
  const inFlight = useRef(false);

  const loadConfig = (preserveValues = false) => {
    if (!projectRef) return;
    getPublicConfig(projectRef)
      .then((res) => {
        setConfig(res.data);
        setValues((current) => {
          // "Try Again" after an error / failed payment: the form comes back
          // filled in; the server then updates the same registration.
          let retry = {};
          if (!preserveValues) {
            try {
              retry = JSON.parse(sessionStorage.getItem(`qf_retry_values_${projectRef}`) || "{}") || {};
              sessionStorage.removeItem(`qf_retry_values_${projectRef}`);
            } catch { retry = {}; }
          }
          const initial = {};
          res.data.form_fields.forEach((f) => {
            const prev = preserveValues ? current[f.key] : retry[f.key];
            initial[f.key] = prev ?? "";
          });
          return initial;
        });
      })
      .catch(() => setLoadError("এই প্রোগ্রামের তথ্য খুঁজে পাওয়া যায়নি।"));
  };

  useEffect(() => loadConfig(false), [projectRef]); // eslint-disable-line react-hooks/exhaustive-deps
  useRealtimeRefresh(
    ["projects", "registrations", "form_fields"],
    () => loadConfig(true),
  );

  function setField(key, val) {
    setValues((v) => ({ ...v, [key]: val }));
  }

  // Check phone / e-mail against this event's registrations as soon as they
  // are valid — short debounce, stale requests aborted, so it keeps up with typing.
  const mobileValue = String(values.mobile ?? "");
  const emailValue = String(values.email ?? "");
  const mobileForCheck = isValidPhone(mobileValue) ? phoneKey(mobileValue) : "";
  const emailForCheck = isValidEmail(emailValue) ? emailValue.trim().toLowerCase() : "";
  // as soon as the form opens: has this device already used up its registrations for this program?
  useEffect(() => {
    if (!projectRef || !config?.published) return undefined;
    const controller = new AbortController();
    checkRegistration(projectRef, { deviceId: getDeviceId() }, controller.signal)
      .then((res) => setDeviceLimit(res.data?.device_limit ? res.data.device_notice || {} : null))
      .catch(() => { /* offline / aborted: the server checks again on submit */ });
    return () => controller.abort();
  }, [projectRef, config?.published]);

  useEffect(() => {
    if (!projectRef || !config?.published || (!mobileForCheck && !emailForCheck)) {
      setDuplicate(null);
      return undefined;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      checkRegistration(projectRef, { mobile: mobileForCheck, email: emailForCheck, deviceId: getDeviceId() }, controller.signal)
        .then((res) => {
          if (res.data?.device_limit) setDeviceLimit(res.data.device_notice || {});
          if (res.data?.duplicate) {
            setDuplicate((current) => {
              if (!current) setAlertOpen(true); // newly found → show the notice once
              return res.data;
            });
          } else {
            setDuplicate(null);
          }
        })
        .catch(() => { /* offline / aborted: the server checks again on submit */ });
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [projectRef, config?.published, mobileForCheck, emailForCheck]);

  function handleSubmit(e) {
    e.preventDefault();
    setFormError("");
    setSubmitTried(true);

    for (const f of config.form_fields) {
      if ((f.required || f.type === "tel") && !String(values[f.key] || "").trim()) {
        setFormError(`"${f.label}" ফিল্ডটি আবশ্যক।`);
        return;
      }
      const invalid = formatError(f, values[f.key]);
      if (invalid) {
        setFormError(`"${f.label}" — ${invalid}`);
        return;
      }
    }
    if (duplicate) {
      setAlertOpen(true);
      return;
    }

    // a double tap fires two submit events before React re-renders
    if (inFlight.current) return;
    inFlight.current = true;
    mutation.mutate(undefined, { onSettled: () => { inFlight.current = false; } });
  }

  if (!projectRef || loadError) {
    return <Shell><Center text={loadError || "কোনো প্রোগ্রাম নির্বাচন করা হয়নি।"} /><HelplineNote number={DEFAULT_HELPLINE} /></Shell>;
  }
  if (!config) {
    return <Shell><Center text="লোড হচ্ছে…" /></Shell>;
  }
  if (!config.published) {
    return <Shell><Center text="রেজিস্ট্রেশন এখনো খোলা হয়নি।" /></Shell>;
  }
  const payAmount = config.enable_payment ? Number(config.payment_amount || 0) : 0;
  const submitLabel = payAmount > 0
    ? `${payAmount} টাকা পেমেন্ট করতে এগিয়ে যান`
    : "রেজিস্ট্রেশন সম্পন্ন করুন";
  const helpline = config.helpline_number || DEFAULT_HELPLINE;
  const seatsFull = Boolean(config.max_registrations) && config.registrations_count >= config.max_registrations;
  if (seatsFull) {
    return <Shell><Center text="🎟️ দুঃখিত, রেজিস্ট্রেশনের নির্ধারিত আসন সংখ্যা পূর্ণ হয়ে গেছে।" /><HelplineNote number={helpline} /></Shell>;
  }
  if (reviewPending) {
    return <Shell><Center text={reviewPending.message} /><HelplineNote number={reviewPending.helpline} /></Shell>;
  }
  if (deviceLimit) {
    return (
      <Shell>
        <Center text={deviceLimit.message || "এই ডিভাইস থেকে এই প্রোগ্রামে সর্বোচ্চ ৩ বার রেজিস্ট্রেশন করা যায় — সীমা পূর্ণ হয়ে গেছে। অন্য প্রোগ্রামে রেজিস্ট্রেশন করতে পারবেন।"} />
        <HelplineNote number={deviceLimit.helpline || helpline} />
      </Shell>
    );
  }

  return (
    <Shell>
      {/* header: just the program title and its instructions */}
      <div className="border-b border-border bg-bg2 px-6 py-5 text-center">
        <h1 style={stagger(0)} className="pt-item font-display text-lg font-black text-ink">
          {config.title_part1} <span className="italic text-accent">{config.title_part2}</span>
        </h1>
        <div style={stagger(1)} className="pt-item">
          <InstructionBox html={config.registration_instruction} className="mt-3" />
        </div>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4 px-6 py-6">
        {config.form_fields.map((f, i) => (
          <Field
            key={f.key}
            index={Math.min(i + 2, 14)}
            field={f}
            value={values[f.key] || ""}
            error={formatError(f, values[f.key])}
            checked={(isPhoneField(f) || isEmailField(f)) && Boolean(String(values[f.key] ?? "").trim()) && !formatError(f, values[f.key])}
            revealed={submitTried}
            onChange={(v) => setField(f.key, v)}
          />
        ))}

        {duplicate && !alertOpen && (
          <button
            type="button"
            onClick={() => setAlertOpen(true)}
            className="rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-left text-xs font-semibold text-warning"
          >
            এই নম্বর / ইমেইল দিয়ে এই প্রোগ্রামে ইতিমধ্যে রেজিস্ট্রেশন করা আছে। বিস্তারিত দেখুন →
          </button>
        )}

        {formError && (
          <div className="rounded-lg border border-danger/20 bg-danger-soft px-3 py-2 text-xs font-medium text-danger">
            {formError}
            <div className="mt-1 font-normal">
              সাহায্যের জন্য হেল্পলাইন: <a href={telHref(helpline)} className="font-bold underline">{helpline}</a>
            </div>
          </div>
        )}

        <button
          type="submit"
          disabled={submitting || Boolean(duplicate)}
          style={stagger(Math.min(config.form_fields.length + 2, 15))}
          className="pt-item mt-2 w-full rounded-full bg-accent px-6 py-3.5 text-sm font-bold text-white shadow-sm transition hover:bg-accent-hover disabled:opacity-60"
        >
          {duplicate
            ? "ইতিমধ্যে রেজিস্ট্রেশন করা আছে"
            : submitting ? (payAmount > 0 ? "পেমেন্ট পেজ খুলছে…" : "জমা হচ্ছে…") : submitLabel}
        </button>
      </form>

      {alertOpen && duplicate && (
        <DuplicateAlert notice={duplicate} helpline={duplicate.helpline || helpline} onClose={() => setAlertOpen(false)} />
      )}
    </Shell>
  );
}

function Field({ field, value, onChange, index = 2, error: liveError = "", checked: liveChecked = false, revealed = false }) {
  // the phone / e-mail check shows once the guest leaves the field (or tries to submit);
  // after that it follows every keystroke, so the hint goes away as soon as it is fixed
  const [touched, setTouched] = useState(false);
  const error = touched || revealed ? liveError : "";
  const checked = (touched || revealed) && liveChecked;
  const base = `w-full rounded-lg border px-3.5 py-2.5 text-sm text-ink outline-none transition focus:ring-2 ${
    error
      ? "border-danger focus:border-danger focus:ring-danger-soft"
      : checked
      ? "border-emerald-500 focus:border-emerald-500 focus:ring-emerald-100"
      : "border-border focus:border-accent focus:ring-accent-soft"
  }`;

  const isDropdown = field.type === "select" || field.type === "dropdown";
  const isRequired = field.required || field.type === "tel";
  const normalizedFieldName = `${field.key || ""} ${field.label || ""}`.toLowerCase();
  const placeholder = /remarks?|comment|মন্তব্য/.test(normalizedFieldName)
    ? "আপনার কোনো সমস্যা অথবা কোয়ান্টাম সম্পর্কে কোনো মন্তব্য থাকলে এখানে লিখুন।"
    : field.placeholder;

  return (
    <label style={stagger(index)} className="pt-item flex flex-col gap-1.5">
      <span className="text-xs font-bold text-ink-soft">
        {field.label} {isRequired && <span className="text-danger">*</span>}
      </span>
      {field.type === "textarea" ? (
        <textarea
          className={base}
          rows={3}
          placeholder={placeholder}
          value={value}
          required={isRequired}
          onChange={(e) => onChange(e.target.value)}
        />
      ) : isDropdown ? (
        <select required={isRequired} className={base} value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">নির্বাচন করুন</option>
          {(field.options || []).map((opt) => (
            <option key={opt} value={opt}>
              {opt}
            </option>
          ))}
        </select>
      ) : field.type === "date" ? (
        // our own দিন · মাস · বছর lists: the browser calendar differs per browser and is slow for a birth date
        <DateSelect
          className={base}
          value={value}
          required={isRequired}
          birth={/জন্ম|birth|dob/.test(normalizedFieldName)}
          invalid={Boolean(error)}
          onChange={(v) => { setTouched(true); onChange(v); }}
        />
      ) : field.type === "checkbox" ? (
        <div className="flex items-center gap-2 py-1">
          <input
            type="checkbox"
            className="h-4 w-4 rounded border-border text-accent focus:ring-accent-soft cursor-pointer"
            checked={Boolean(value)}
            onChange={(e) => onChange(e.target.checked)}
          />
          <span className="text-sm text-ink">{placeholder || field.label}</span>
        </div>
      ) : (
        <input
          className={base}
          type={
            field.type === "tel"
              ? "tel"
              : field.type === "email"
              ? "text" // the e-mail rule is ours (formatError), not the browser's different one
              : field.type === "date"
              ? "date"
              : field.type === "number"
              ? "number"
              : "text"
          }
          placeholder={placeholder}
          value={value}
          required={isRequired}
          inputMode={field.type === "tel" ? "tel" : field.type === "email" ? "email" : undefined}
          aria-invalid={Boolean(error)}
          onBlur={() => setTouched(true)}
          onChange={(e) => onChange(e.target.value)}
        />
      )}
      {error && <span className="text-[11px] font-medium text-danger">{error}</span>}
      {!error && checked && <span className="text-[11px] font-medium text-emerald-600">✓ সঠিক</span>}
    </label>
  );
}

function telHref(number) {
  return `tel:${String(number || "").replace(/[^\d+]/g, "")}`;
}

function HelplineNote({ number }) {
  return (
    <div className="px-6 pb-8 text-center text-xs text-muted">
      সাহায্যের জন্য হেল্পলাইন: <a href={telHref(number)} className="font-bold text-accent underline">{number}</a>
    </div>
  );
}

function DuplicateAlert({ notice, helpline, onClose }) {
  const entries = notice.registrations || [];
  // rendered in <body> so the card's own animation/overflow can never clip or offset it
  return createPortal(
    <div
      className="pt-modal-bg fixed inset-0 z-50 flex items-center justify-center bg-black/45 px-4"
      role="alertdialog"
      aria-modal="true"
      onMouseDown={onClose}
    >
      <div className="pt-modal w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl" onMouseDown={(e) => e.stopPropagation()}>
        <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-warning-soft text-xl text-warning">!</div>
        <h2 className="text-center text-base font-black text-ink">আপনি ইতিমধ্যে রেজিস্ট্রেশন করেছেন</h2>
        <p className="mt-2 text-center text-xs leading-relaxed text-muted">{notice.message}</p>

        {entries.length > 0 && (
          <div className="mt-4 space-y-2">
            <div className="text-[10px] font-bold uppercase tracking-wide text-muted">আপনার আগের রেজিস্ট্রেশন</div>
            {entries.map((r) => (
              <div key={r.reg_id} className="rounded-lg border border-border bg-bg px-3 py-2 text-xs">
                <div className="font-bold text-accent">{r.reg_id}</div>
                {r.full_name && <div className="text-ink">{r.full_name}</div>}
                <div className="text-muted">{[r.mobile, r.email].filter(Boolean).join(" · ")}</div>
                {r.registered_at && <div className="text-muted">{formatDateTime(r.registered_at)}</div>}
              </div>
            ))}
          </div>
        )}

        <div className="mt-5 flex flex-col gap-2">
          <a href={telHref(helpline)} className="rounded-full bg-accent px-4 py-3 text-center text-sm font-bold text-white hover:bg-accent-hover">
            হেল্পলাইন: {helpline}
          </a>
          <button type="button" onClick={onClose} className="rounded-full border border-border px-4 py-2.5 text-sm font-bold text-ink-soft">
            ঠিক আছে
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

/* Page background (colour + dots) is painted by <PageTransition>, shared with the landing page. */
function Shell({ children }) {
  return (
    <div className="flex min-h-[100dvh] items-start justify-center px-4 py-6 sm:items-center">
      <RegistrationProgress step={2} />
      <div className="pt-card w-full max-w-md overflow-hidden rounded-2xl border border-border bg-white shadow-xl">
        {children}
      </div>
    </div>
  );
}

function Center({ text }) {
  return <div className="px-6 py-14 text-center text-sm text-muted">{text}</div>;
}