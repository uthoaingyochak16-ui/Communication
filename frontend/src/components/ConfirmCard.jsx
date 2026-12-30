import { useState } from "react";
import { createPortal } from "react-dom";
import { PopCard } from "../pages/admin/social/leadParts.jsx";
import { Btn, ErrorLine, errorText } from "../pages/admin/ui.jsx";

/** "Are you sure?" as a card in the page (never window.confirm). `onConfirm` may be async; when it fails the card stays
 * open and says why. */
export default function ConfirmCard({ title, subtitle, confirmLabel = "হ্যাঁ, মুছুন", icon = "ti-trash", onConfirm, onClose, children }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await onConfirm();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }
  return createPortal(
    <PopCard title={title} subtitle={subtitle} icon={icon} iconClass="bg-[#D92D20]" onClose={onClose} busy={busy} width="max-w-md"
      footer={(
        <>
          <Btn variant="outline" autoFocus onClick={onClose} disabled={busy}>বাতিল</Btn>
          <button type="button" onClick={confirm} disabled={busy}
            className="rounded-lg bg-[#D92D20] px-4 py-2 text-xs font-bold text-white hover:bg-[#B42318] disabled:cursor-not-allowed disabled:opacity-40">
            {busy ? "অপেক্ষা করুন…" : confirmLabel}
          </button>
        </>
      )}>
      <div className="space-y-2 text-sm leading-6 text-[#344054]">{children}</div>
      <ErrorLine>{error}</ErrorLine>
    </PopCard>,
    document.body,
  );
}
