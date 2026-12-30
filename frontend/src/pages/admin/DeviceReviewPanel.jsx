import { useEffect, useState } from "react";
import { confirmDeviceRegistration, denyDeviceRegistration } from "../../api/guest.js";

export default function DeviceReviewPanel({ projectId, reviews = [], canConfirm = false }) {
  const [dismissed, setDismissed] = useState(() => new Set());
  const [busyId, setBusyId] = useState(null);
  const [error, setError] = useState("");
  const visible = reviews.filter((row) => row.device_review_pending && !dismissed.has(row.id));

  useEffect(() => setDismissed(new Set()), [projectId]);

  async function confirm(row) {
    setBusyId(row.id);
    setError("");
    try {
      await confirmDeviceRegistration(projectId, row.id);
      setDismissed((current) => new Set(current).add(row.id));
      window.dispatchEvent(new CustomEvent("qf:device-review-resolved", { detail: { projectId } }));
    } catch (err) {
      setError(err.response?.data?.detail || "অনুমতি নিশ্চিত করা যায়নি।");
    } finally {
      setBusyId(null);
    }
  }

  async function deny(row) {
    const data = row.data || {};
    const name = data.full_name || data.name || data.mobile || row.reg_id;
    if (!window.confirm(`"${name}"-এর pending রেজিস্ট্রেশন অস্বীকার করে শিট থেকে মুছে দেবেন?`)) return;
    setBusyId(row.id);
    setError("");
    try {
      await denyDeviceRegistration(projectId, row.id);
      setDismissed((current) => new Set(current).add(row.id));
      window.dispatchEvent(new CustomEvent("qf:device-review-resolved", { detail: { projectId } }));
    } catch (err) {
      setError(err.response?.data?.detail || "রেজিস্ট্রেশন অস্বীকার করা যায়নি।");
    } finally {
      setBusyId(null);
    }
  }

  if (!visible.length) return null;

  return (
    <section className="mb-3 space-y-2" aria-label="ডিভাইস রেজিস্ট্রেশন অনুমতি">
      {visible.map((row) => {
        const data = row.data || {};
        const name = data.full_name || data.name || data.mobile || row.reg_id;
        const deviceSerials = row.device_group_serials?.length ? row.device_group_serials : [row.reg_id];
        return (
          <div key={row.id} className="rounded-xl border border-[#FEC84B] bg-[#FFFAEB] p-3 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-[#F79009] px-2 py-0.5 text-[10px] font-black text-white">অতিরিক্ত জমা · অনুমতি বাকি</span>
                  <span className="font-mono text-[10px] text-[#667085]">{row.reg_id}</span>
                </div>
                <p className="mt-1 text-xs font-bold text-[#7A2E0E]">{name}</p>
                <p className="mt-1 text-[11px] font-semibold text-[#7A2E0E]">
                  একই ডিভাইসের রেজিস্ট্রেশন নম্বর: <span className="font-mono">{deviceSerials.join(" · ")}</span>
                </p>
                <p className="mt-0.5 text-[11px] leading-5 text-[#93370D]">
                  একই ডিভাইসের নির্ধারিত সীমা পূর্ণ হয়েছে। নিশ্চিত করলে শুধু এই প্রোগ্রামে এই ডিভাইসের পরের জমাগুলো অনুমোদিত হবে।
                </p>
              </div>
              <div className="flex shrink-0 gap-2">
                <button
                  type="button"
                  onClick={() => setDismissed((current) => new Set(current).add(row.id))}
                  className="rounded-lg border border-[#D0D5DD] bg-white px-3 py-1.5 text-[11px] font-bold text-[#344054]"
                >
                  বাতিল
                </button>
                {canConfirm && (
                  <>
                    <button
                      type="button"
                      onClick={() => deny(row)}
                      disabled={busyId === row.id}
                      className="rounded-lg border border-[#FDA29B] bg-white px-3 py-1.5 text-[11px] font-bold text-[#B42318] disabled:opacity-50"
                    >
                      {busyId === row.id ? "সংরক্ষণ…" : "অস্বীকার"}
                    </button>
                    <button
                      type="button"
                      onClick={() => confirm(row)}
                      disabled={busyId === row.id}
                      className="rounded-lg bg-[#2554C7] px-3 py-1.5 text-[11px] font-bold text-white disabled:opacity-50"
                    >
                      {busyId === row.id ? "সংরক্ষণ…" : "নিশ্চিত করুন"}
                    </button>
                  </>
                )}
              </div>
            </div>
            {!canConfirm && <p className="mt-2 text-[10px] font-semibold text-[#B54708]">অনুমোদনের জন্য রেজিস্ট্রেশন সম্পাদনার অনুমতি থাকা ব্যবহারকারীর সাথে যোগাযোগ করুন।</p>}
            {error && <p className="mt-2 text-[11px] font-semibold text-[#B42318]" role="alert">{error}</p>}
          </div>
        );
      })}
    </section>
  );
}
