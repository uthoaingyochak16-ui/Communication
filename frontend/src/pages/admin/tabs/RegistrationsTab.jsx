import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { listRegistrations, deleteRegistration, listFields, clearRegistrationCache, verifyRegistrationPayment, downloadSheetCsv, updateRegistration } from "../../../api/guest.js";
import { arrangeDataEntries, arrangeDataKeys } from "../../../utils/dataArrangement.js";
import ListScrollArea from "../../../components/ListScrollArea.jsx";
import PeriodRangeFilter from "../../../components/PeriodRangeFilter.jsx";
import usePagedList from "../../../hooks/usePagedList.js";
import useDebounced from "../../../hooks/useDebounced.js";
import LiveSearch from "../../../components/LiveSearch.jsx";
import Pager, { formatTotal } from "../../../components/Pager.jsx";
import { useRealtimeRefresh } from "../../../realtime/RealtimeContext.jsx";
import { formatDateTime } from "../../../utils/format.js";
import DownloadButton from "../../../components/DownloadButton.jsx";
import { fetchAllRows, printPdf, saveCsv } from "../../../utils/exportList.js";
import DeviceReviewPanel from "../DeviceReviewPanel.jsx";

const REG_PAGE = 30;

function reviewRowCellBorder(pending, left = false, right = false) {
  if (!pending) return undefined;
  return {
    borderTop: "2px solid #101828",
    borderBottom: "2px solid #101828",
    ...(left ? { borderLeft: "2px solid #101828" } : {}),
    ...(right ? { borderRight: "2px solid #101828" } : {}),
  };
}

export default function RegistrationsTab({ projectId, canEdit = false, canExport = true }) {
  const [selectedRow, setSelectedRow] = useState(null);
  const [editingRow, setEditingRow] = useState(null);
  const [dateRange, setDateRange] = useState({ dateFrom: "", dateTo: "" });
  const [verifying, setVerifying] = useState(null);

  const [search, setSearch] = useState("");
  const q = useDebounced(search.trim(), 150);
  const { data: fields = [] } = useQuery({
    queryKey: ["registration-fields", projectId],
    staleTime: 1000 * 60 * 5,
    queryFn: async () => (await listFields(projectId)).data,
  });
  // Part-by-part: 30 registrations per page from the server (cursor paging).
  const list = usePagedList(
    (cursor) => listRegistrations(projectId, {
      q: q || undefined, date_from: dateRange.dateFrom || undefined, date_to: dateRange.dateTo || undefined, limit: REG_PAGE, cursor,
    }),
    [projectId, q, dateRange.dateFrom, dateRange.dateTo],
    { persistKey: `registrations:${projectId}:${q}:${dateRange.dateFrom}:${dateRange.dateTo}` },
  );
  const reviewList = useQuery({
    queryKey: ["device-registration-reviews", projectId],
    queryFn: async () => (await listRegistrations(projectId, { device_review_pending: true, limit: 100 })).data,
    enabled: Boolean(projectId),
  });
  const reloadRegistrations = list.reload;
  const refetchDeviceReviews = reviewList.refetch;
  // a new registration / payment / form change shows up without reloading the page
  useRealtimeRefresh(["registrations", "payments", "form_fields"], () => {
    list.reload();
    reviewList.refetch();
  });
  useEffect(() => {
    const refreshDeviceReviews = (event) => {
      if (event.detail?.projectId !== projectId) return;
      reloadRegistrations();
      refetchDeviceReviews();
    };
    window.addEventListener("qf:device-review-resolved", refreshDeviceReviews);
    return () => window.removeEventListener("qf:device-review-resolved", refreshDeviceReviews);
  }, [projectId, reloadRegistrations, refetchDeviceReviews]);
  const rows = list.rows;
  const visibleRows = rows;
  const isLoading = list.loading;
  const isFetching = list.refreshing;

  const columns = arrangeDataKeys(fields.length ? fields.map((f) => f.key) : rows[0] ? Object.keys(rows[0].data) : []);
  const labelFor = (key) => fields.find((f) => f.key === key)?.label || key;
  const hasPayments = rows.some((r) => r.payment);

  async function handleVerify(row) {
    setVerifying(row.id);
    try {
      const res = await verifyRegistrationPayment(projectId, row.id);
      clearRegistrationCache(projectId);
      await list.reload();
      if (res.data.status !== "success") alert(`SSLCommerz: পেমেন্ট এখনো ${res.data.status}`);
    } catch (err) {
      alert(err.response?.data?.detail || "পেমেন্ট যাচাই করা যায়নি।");
    } finally {
      setVerifying(null);
    }
  }

  async function handleDelete(regId) {
    if (!confirm("এই রেজিস্ট্রেশন মুছে ফেলবেন?")) return;
    try {
      await deleteRegistration(projectId, regId);
    } catch (err) {
      alert(err.response?.data?.detail || "রেজিস্ট্রেশন মোছা যায়নি।");
      return;
    }
    clearRegistrationCache(projectId);
    list.updateRows((rs) => rs.filter((r) => r.id !== regId));
  }

  // download = every registration matching the search / date, all pages
  const isFiltered = Boolean(q || dateRange.dateFrom || dateRange.dateTo);
  const exportHeaders = () => ["রেজিস্ট্রেশন আইডি", ...columns.map(labelFor), ...(hasPayments ? ["পেমেন্ট", "পরিমাণ", "ট্রানজেকশন আইডি", "মাধ্যম"] : []), "জমার সময়"];
  async function exportRows(onProgress) {
    const all = await fetchAllRows((cursor, limit) => listRegistrations(projectId, {
      q: q || undefined, date_from: dateRange.dateFrom || undefined, date_to: dateRange.dateTo || undefined, limit, cursor,
    }), { pageSize: 1000, onProgress });
    return all.map((r) => [
      r.reg_id,
      ...columns.map((c) => r.data?.[c] ?? ""),
      ...(hasPayments ? [r.payment?.status || "", r.payment?.amount ?? "", r.payment?.tran_id || "", r.payment?.card_type || ""] : []),
      formatDateTime(r.created_at),
    ]);
  }

  async function exportCsv({ onProgress }) {
    try {
      // streamed by the server — any size
      await downloadSheetCsv(projectId, { q: q || undefined, date_from: dateRange.dateFrom || undefined, date_to: dateRange.dateTo || undefined }, "registrations.csv");
    } catch {
      saveCsv("registrations.csv", exportHeaders(), await exportRows(onProgress)); // no sheets.export → built here
    }
  }

  async function exportPdf({ onProgress }) {
    const body = await exportRows(onProgress);
    await printPdf({ title: "প্রোগ্রামের রেজিস্ট্রেশন", subtitle: `${body.length} টি · ${formatDateTime(new Date())}`, headers: exportHeaders(), rows: body, filename: `event-${projectId}-registrations` });
  }

  if (isLoading) return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-5">
      <div className="animate-pulse space-y-3">
        {[...Array(5)].map((_, i) => (
          <div key={i} className="h-10 bg-[#F1F2F4] rounded-lg" />
        ))}
      </div>
    </div>
  );

  return (
    <div className="rounded-xl border border-[#E4E7EC] bg-white p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-sm font-bold text-[#101828]">
            রেজিস্ট্রেশন ({list.total != null ? formatTotal(list) : "…"})
            {isFetching && <span className="ml-2 text-xs font-normal text-[#98A2B3]">আপডেট হচ্ছে…</span>}
          </div>
          {canEdit && <div className="mt-1 text-[11px] font-semibold text-[#2554C7]">একটি সারিতে ক্লিক করুন, তারপর “সম্পাদনা করুন” দিয়ে তথ্য পরিবর্তন করুন।</div>}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
        <LiveSearch
          className="w-56"
          inputClassName="!rounded-full !py-1.5 text-xs"
          value={search}
          onChange={setSearch}
          placeholder="আইডি, নাম বা মোবাইল দিয়ে খুঁজুন…"
        />
        <PeriodRangeFilter onChange={setDateRange} />
        {canExport && <DownloadButton onCsv={exportCsv} onPdf={exportPdf} filtered={isFiltered} total={list} label="ডাউনলোড" />}
        </div>
      </div>

      <Pager list={list} pageSize={REG_PAGE} className="mb-2" />
      <DeviceReviewPanel
        projectId={projectId}
        reviews={reviewList.data || []}
        canConfirm={canEdit}
      />
      {visibleRows.some((r) => r.device_group_color) && (
        <div className="mb-2 rounded-lg border border-[#D0D5DD] bg-white px-3 py-2 text-[11px] font-medium text-[#475467]">
          একই রঙ = একই ডিভাইসের রেজিস্ট্রেশন (অনুমতি বাকি থাকলেও); কালো বর্ডার = ৪র্থ জমা, অনুমতির অপেক্ষায়।
        </div>
      )}
      {visibleRows.some((r) => r.complete === false && !r.device_review_pending) && (
        <div className="mb-2 flex items-center gap-2 rounded-lg bg-[#FEF3F2] px-3 py-2 text-[11px] font-medium text-[#B42318]">
          <span className="inline-block h-3 w-3 shrink-0 rounded-sm border-l-4 border-l-[#D92D20] bg-[#FEE4E2]" />
          লাল সারি = অসম্পূর্ণ (পেমেন্ট সম্পন্ন হয়নি) — এখনো লিড হয়নি। পরে যোগাযোগ করে সম্পন্ন করতে সাহায্য করুন; অতিথি আবার জমা দিয়ে পেমেন্ট করলে এই সারিটিই সম্পূর্ণ হয়ে লিড যাচাইয়ে যাবে।
        </div>
      )}
      {visibleRows.length === 0 ? (
        <div className="py-14 text-center text-xs text-[#98A2B3]">এখনো কোনো রেজিস্ট্রেশন আসেনি।</div>
      ) : (
        <ListScrollArea className="single-row-list max-h-[calc(100vh-285px)] overflow-auto">
          <table
            className="w-full table-auto border-collapse text-left text-xs"
            style={{ minWidth: `${Math.max(720, (columns.length + 3) * 140)}px` }}
          >
            <thead className="sticky top-0 z-20">
              <tr className="border-b border-[#E4E7EC] bg-[#F9FAFB] text-[#667085]">
                <th className="whitespace-nowrap px-3 py-2.5 font-semibold">ক্রম</th>
                {columns.map((c) => (
                  <th key={c} className="whitespace-nowrap px-3 py-2.5 font-semibold">{labelFor(c)}</th>
                ))}
                {hasPayments && <th className="whitespace-nowrap px-3 py-2.5 font-semibold">পেমেন্ট</th>}
                <th className="whitespace-nowrap px-3 py-2.5 font-semibold" title="যে ইউজারের পাঠানো লিংকে অতিথি ফর্ম জমা দিয়েছেন">লিংক পাঠিয়েছেন</th>
                <th className="whitespace-nowrap px-3 py-2.5 font-semibold">জমার সময়</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {visibleRows.map((r, i) => (
                <tr
                  key={r.id}
                  role="button"
                  tabIndex={0}
                  onMouseDown={(event) => {
                    // ListScrollArea captures pointer events for horizontal dragging.
                    // Opening on press keeps ordinary row clicks reliable.
                    if (event.button === 0) setSelectedRow(r);
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      setSelectedRow(r);
                    }
                  }}
                  title={r.device_review_pending ? "ডিভাইস অনুমতির অপেক্ষায় থাকা অতিরিক্ত জমা" : r.complete === false ? "অসম্পূর্ণ — পেমেন্ট হয়নি, তাই এখনো লিড হয়নি। যোগাযোগ করে সম্পন্ন করতে সাহায্য করুন।" : undefined}
                  style={r.device_group_color ? { backgroundColor: r.device_group_color } : undefined}
                  className={`relative cursor-pointer border-b border-[#F1F2F4] transition-all duration-150 hover:z-10 hover:scale-[1.006] hover:border-[#2554C7] hover:shadow-md ${
                    r.device_review_pending
                      ? "border-l-4 border-l-[#F79009] bg-[#FFFAEB] hover:bg-[#FEF0C7]"
                      : r.complete === false
                      ? "border-l-4 border-l-[#D92D20] bg-[#FEE4E2] hover:bg-[#FECDCA]"
                      : `hover:bg-[#EEF4FF]/40 ${i % 2 === 0 ? "bg-[#EAF2FF]" : "bg-white"}`
                  }`}>
                  <td style={reviewRowCellBorder(r.device_review_pending, true)} className="whitespace-nowrap border-r border-[#F1F2F4] px-3 py-2.5 font-mono text-[11px] font-bold text-[#2554C7]">{list.pageIndex * REG_PAGE + i + 1}</td>
                  {columns.map((c) => (
                    <td key={c} style={reviewRowCellBorder(r.device_review_pending)} title={String(r.data[c] || "")} className="max-w-[180px] truncate border-r border-[#F1F2F4] px-3 py-2.5 text-[#344054]">{r.data[c] || "—"}</td>
                  ))}
                  {hasPayments && (
                    <td style={reviewRowCellBorder(r.device_review_pending)} className="whitespace-nowrap border-r border-[#F1F2F4] px-3 py-2.5">
                      <PaymentCell payment={r.payment} busy={verifying === r.id} onVerify={(event) => { event.stopPropagation(); handleVerify(r); }} />
                    </td>
                  )}
                  <td style={reviewRowCellBorder(r.device_review_pending)} className="max-w-[160px] truncate border-r border-[#F1F2F4] px-3 py-2.5 text-[#344054]" title={r.entered_by_name || ""}>
                    {r.entered_by_name || "—"}
                  </td>
                  <td style={reviewRowCellBorder(r.device_review_pending)} className="whitespace-nowrap px-3 py-2.5 text-[#98A2B3]">
                    {formatDateTime(r.created_at)}
                  </td>
                  <td style={reviewRowCellBorder(r.device_review_pending, false, true)} className="whitespace-nowrap px-3 py-2.5 text-right">
                    {r.device_review_pending && <span className="mr-2 rounded-full bg-[#F79009] px-2 py-0.5 text-[10px] font-bold text-white">অনুমতি বাকি</span>}
                    {canEdit && (
                      <button onMouseDown={(event) => event.stopPropagation()} onClick={(event) => { event.stopPropagation(); handleDelete(r.id); }} className="text-[#D92D20] hover:underline">
                        মুছুন
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </ListScrollArea>
      )}
      <Pager list={list} pageSize={REG_PAGE} className="mt-3" />
      {editingRow && (
        <EditRegistrationModal
          row={editingRow}
          columns={columns}
          fields={fields}
          labelFor={labelFor}
          onClose={() => setEditingRow(null)}
          onSave={async (changes) => {
            const res = await updateRegistration(projectId, editingRow.id, changes);
            list.updateRows((rs) => rs.map((r) => (r.id === editingRow.id ? { ...r, data: res.data.data } : r)));
            setEditingRow(null);
          }}
        />
      )}
      {selectedRow && (
        <CompactDataModal
          title={selectedRow.reg_id}
          canEdit={canEdit}
          onEdit={() => {
            setEditingRow(selectedRow);
            setSelectedRow(null);
          }}
          data={{
            ...selectedRow.data,
            ...(selectedRow.payment ? {
              payment_status: selectedRow.payment.status,
              payment_amount: `৳${selectedRow.payment.amount}`,
              transaction_id: selectedRow.payment.tran_id,
              payment_method: selectedRow.payment.card_type || "—",
              bank_transaction_id: selectedRow.payment.bank_tran_id || "—",
            } : {}),
          }}
          onClose={() => setSelectedRow(null)}
        />
      )}
    </div>
  );
}

const PAY_STYLE = {
  success: ["পরিশোধিত", "bg-[#ECFDF3] text-[#067647]"],
  pending: ["বাকি", "bg-[#FFFAEB] text-[#B54708]"],
  failed: ["ব্যর্থ", "bg-[#FEF3F2] text-[#B42318]"],
  cancelled: ["বাতিল", "bg-[#F2F4F7] text-[#475467]"],
};

function PaymentCell({ payment, busy, onVerify }) {
  if (!payment) return <span className="text-[#98A2B3]">—</span>;
  const [label, cls] = PAY_STYLE[payment.status] || [payment.status, "bg-[#F2F4F7] text-[#475467]"];
  return (
    <div className="flex items-center gap-1.5" title={payment.tran_id}>
      <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${cls}`}>{label}</span>
      <span className="text-[11px] font-semibold text-[#344054]">৳{payment.amount}</span>
      {payment.card_type && <span className="text-[10px] uppercase text-[#667085]">{payment.card_type}</span>}
      {payment.status !== "success" && (
        <button type="button" onClick={onVerify} disabled={busy} className="rounded-full border border-[#D0D5DD] px-2 py-0.5 text-[10px] font-semibold text-[#2554C7] hover:bg-[#EEF4FF] disabled:opacity-50">
          {busy ? "…" : "আবার যাচাই"}
        </button>
      )}
    </div>
  );
}

function CompactDataModal({ title, data, onClose, canEdit = false, onEdit }) {
  const arranged = arrangeDataEntries(data || {});
  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/45 p-4" onMouseDown={onClose}>
      <div className="max-h-[90vh] w-full max-w-4xl overflow-y-auto rounded-2xl bg-white p-4 shadow-2xl" onMouseDown={(event) => event.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between gap-2">
          <h3 className="text-base font-black text-slate-900">{title}</h3>
          <div className="flex items-center gap-2">
            {canEdit && <button type="button" onClick={onEdit} className="rounded-full bg-[#2554C7] px-3 py-1 text-xs font-bold text-white hover:bg-[#17368F]">সম্পাদনা করুন</button>}
            <button onClick={onClose} className="rounded-full border px-3 py-1 text-xs font-bold">বন্ধ</button>
          </div>
        </div>
        <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
          {[...arranged.personal, ...arranged.followup, ...arranged.other].map(([key, value]) => <div key={key} className="rounded-lg bg-slate-50 px-2.5 py-1.5"><div className="text-[8px] font-bold uppercase text-slate-400">{key.replace(/_/g, " ")}</div><div className="break-words text-[11px] font-semibold text-slate-700">{typeof value === "object" ? JSON.stringify(value) : String(value)}</div></div>)}
        </div>
      </div>
    </div>
  );
}

/** Edit one registration's answers (only the changed fields are sent). */
function EditRegistrationModal({ row, columns, fields, labelFor, onClose, onSave }) {
  const [values, setValues] = useState(() => Object.fromEntries(columns.map((c) => [c, String(row.data?.[c] ?? "")])));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const typeOf = (key) => fields.find((f) => f.key === key)?.type || "text";
  const optionsOf = (key) => fields.find((f) => f.key === key)?.options || [];

  async function submit(event) {
    event.preventDefault();
    const changes = Object.fromEntries(Object.entries(values).filter(([k, v]) => v !== String(row.data?.[k] ?? "")));
    if (!Object.keys(changes).length) return onClose();
    setSaving(true);
    setError("");
    try {
      await onSave(changes);
    } catch (err) {
      setError(err.response?.data?.detail || "সংরক্ষণ করা যায়নি।");
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-slate-950/45 p-4" onMouseDown={onClose}>
      <form onSubmit={submit} onMouseDown={(event) => event.stopPropagation()}
        className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-5 shadow-2xl">
        <div className="mb-3 flex items-center justify-between gap-2">
          <div>
            <h3 className="text-base font-black text-slate-900">রেজিস্ট্রেশন সম্পাদনা</h3>
            <p className="font-mono text-[11px] text-slate-500">{row.reg_id}</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-full border px-3 py-1 text-xs font-bold">বন্ধ</button>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {columns.map((key) => {
            const type = typeOf(key);
            const common = {
              value: values[key] ?? "",
              onChange: (event) => setValues((current) => ({ ...current, [key]: event.target.value })),
              className: "w-full rounded-lg border border-slate-200 px-3 py-2 text-sm outline-none focus:border-[#2554C7] focus:ring-2 focus:ring-[#EEF4FF]",
            };
            return (
              <label key={key} className={type === "textarea" ? "sm:col-span-2" : ""}>
                <span className="mb-1 block text-[11px] font-bold text-slate-600">{labelFor(key)}</span>
                {type === "textarea" ? <textarea rows={3} {...common} />
                  : type === "select" && optionsOf(key).length ? (
                    <select {...common}>
                      <option value="">—</option>
                      {optionsOf(key).map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  ) : <input type={type === "email" ? "email" : type === "tel" ? "tel" : type === "date" ? "date" : "text"} {...common} />}
              </label>
            );
          })}
        </div>
        {error && <div className="mt-3 rounded-lg bg-rose-50 px-3 py-2 text-xs font-semibold text-rose-700">{error}</div>}
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" onClick={onClose} className="rounded-full border border-slate-300 px-4 py-2 text-xs font-bold text-slate-600">বাতিল</button>
          <button type="submit" disabled={saving} className="rounded-full bg-[#2554C7] px-5 py-2 text-xs font-bold text-white hover:bg-[#17368F] disabled:opacity-50">
            {saving ? "সংরক্ষণ হচ্ছে…" : "সংরক্ষণ করুন"}
          </button>
        </div>
      </form>
    </div>
  );
}
