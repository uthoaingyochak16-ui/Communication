import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";

export default function CommunicatorPicker({
  executives,
  workload,
  onSelect,
  label,
  buttonClassName = "",
  allowUnassign = false, // a "আনঅ্যাসাইন" row on top of the list: onSelect(null)
  iconOnly = false,
}) {
  const [open, setOpen] = useState(false);
  const buttonRef = useRef(null);
  const menuRef = useRef(null);
  const [menuPosition, setMenuPosition] = useState({ top: 0, left: 0, maxHeight: 320 });
  const [search, setSearch] = useState("");
  const filteredExecutives = useMemo(() => {
    const query = search.trim().toLocaleLowerCase();
    return (executives || []).filter((executive) =>
      !query || [executive.name, executive.email, executive.phone, executive.role_name]
        .some((value) => String(value || "").toLocaleLowerCase().includes(query)),
    );
  }, [executives, search]);

  useEffect(() => {
    if (!open) return undefined;

    const positionMenu = () => {
      try {
        const button = buttonRef.current;
        if (!button || typeof button.getBoundingClientRect !== "function") return;
        const rect = button.getBoundingClientRect();
        const menuWidth = 256;
        const gap = 8;
        // the WHOLE menu (search box + list) must fit on the screen — before, only the list was measured,
        // so the search box pushed the list's end below the screen
        const header = 56; // search box
        const rows = Math.max(1, filteredExecutives.length + (allowUnassign ? 1 : 0));
        const desired = Math.min(400, header + 16 + rows * 48);
        const spaceBelow = window.innerHeight - rect.bottom - gap - 8;
        const spaceAbove = rect.top - gap - 8;
        const openAbove = spaceBelow < desired && spaceAbove > spaceBelow;
        const total = Math.max(header + 96, Math.min(desired, openAbove ? spaceAbove : spaceBelow));
        const top = openAbove ? rect.top - total - gap : rect.bottom + gap;
        setMenuPosition({
          top: Math.max(8, Math.min(top, window.innerHeight - total - 8)),
          left: Math.max(8, Math.min(rect.right - menuWidth, window.innerWidth - menuWidth - 8)),
          maxHeight: total - header, // the list scrolls inside what is left
        });
      } catch (err) {
        console.error("Error positioning CommunicatorPicker:", err);
      }
    };
    const closeOutside = (event) => {
      if (!buttonRef.current?.contains(event.target) && !menuRef.current?.contains(event.target)) setOpen(false);
    };

    positionMenu();
    document.addEventListener("mousedown", closeOutside);
    window.addEventListener("resize", positionMenu);
    window.addEventListener("scroll", positionMenu, true);
    return () => {
      document.removeEventListener("mousedown", closeOutside);
      window.removeEventListener("resize", positionMenu);
      window.removeEventListener("scroll", positionMenu, true);
    };
  }, [open, filteredExecutives.length, allowUnassign]);

  const handleSelect = (executiveId) => {
    if (typeof onSelect === "function") {
      onSelect(executiveId);
    }
    setOpen(false);
  };

  return (
    <div className={`relative max-w-full ${!iconOnly && buttonClassName.includes("w-full") ? "block w-full" : "inline-block"}`}>
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen(!open)}
        aria-label={iconOnly ? label : undefined}
        title={iconOnly ? label : undefined}
        className={iconOnly
          ? `inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#2554C7] bg-[#2554C7] text-base text-white transition-colors hover:bg-[#1D45A6] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#84ADFF] ${buttonClassName}`
          : `max-w-full whitespace-normal rounded-full bg-[#2554C7] px-3 py-2 text-xs font-bold leading-tight text-white hover:bg-[#17368F] ${buttonClassName}`}
      >
        {iconOnly ? <i className="ti ti-user-plus" aria-hidden="true" /> : label}
      </button>

      {open && createPortal(
        <div ref={menuRef} className="fixed z-[100] w-64 rounded-lg border border-[#E4E7EC] bg-white shadow-xl" style={{ top: menuPosition.top, left: menuPosition.left }}>
          <div className="border-b border-[#E4E7EC] p-2">
            <input
              autoFocus
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="সদস্য খুঁজুন…"
              aria-label="সদস্য খুঁজুন"
              className="w-full rounded-md border border-[#D0D5DD] px-2.5 py-2 text-xs outline-none focus:border-[#84ADFF] focus:ring-2 focus:ring-[#EEF4FF]"
            />
          </div>
          <div className="overflow-y-auto p-2" style={{ maxHeight: menuPosition.maxHeight }}>
            {allowUnassign && (
              <button type="button" onClick={() => handleSelect(null)}
                className="mb-1 flex w-full items-center gap-2 rounded-lg border border-dashed border-[#FDA29B] px-3 py-2 text-left text-sm font-semibold text-[#B42318] hover:bg-[#FEF3F2]">
                <i className="ti ti-user-x" aria-hidden="true" /> আনঅ্যাসাইন (কাউকে নয়)
              </button>
            )}
            {filteredExecutives.length > 0 ? (
              filteredExecutives.map((exec) => {
                const stats = Array.isArray(workload)
                  ? workload.find((item) => item.user_id === exec.id) || {}
                  : workload?.[exec.id] || {};
                const pending = Number(stats.pending || 0);
                const pendingFollowups = Number(stats.pending_followups || 0);
                return (
                  <button
                    key={exec.id}
                    type="button"
                    onClick={() => handleSelect(exec.id)}
                    className="flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-[#F0F4F8]"
                  >
                    <span className="min-w-0">
                      <span className="block truncate font-medium text-[#101828]">{exec.name}</span>
                      {(exec.role_name || exec.is_admin) && (
                        <span className={`block truncate text-[10px] font-semibold leading-tight ${exec.is_admin ? "text-[#5925DC]" : "text-[#667085]"}`}>
                          {exec.role_name || "এডমিন"}
                        </span>
                      )}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <span className="rounded-full bg-[#FEF0C7] px-2 py-0.5 text-[10px] font-bold text-[#DC6803]" title="বাকি করণীয়">
                        করণীয় {pending}
                      </span>
                      <span className="rounded-full bg-[#EEF4FF] px-2 py-0.5 text-[10px] font-bold text-[#2554C7]" title="বাকি ফলোআপ">
                        ফলোআপ {pendingFollowups}
                      </span>
                    </div>
                  </button>
                );
              })
            ) : (
              <div className="px-3 py-2 text-xs text-[#667085]">
              {executives?.length ? "কোনো সদস্য মেলেনি" : "কোনো সদস্য নেই"}
              </div>
            )}
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}
