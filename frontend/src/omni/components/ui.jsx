// Design system — Quantum Foundation main app er component (pages/admin/ui.jsx) er hubohu class.
import { useEffect } from "react";

export const Icon = ({ name, size = 16, className = "", style }) => (
  <i className={`ti ti-${name} ${className}`} style={{ fontSize: size, ...style }} aria-hidden="true" />
);

export const INPUT =
  "w-full rounded-lg border border-line-input bg-white px-3 py-2 text-sm text-ink outline-none transition placeholder:text-ink-faint focus:border-brand focus:ring-2 focus:ring-brand-soft disabled:bg-surface-subtle";

const BTN_BASE =
  "inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-2 text-xs font-bold transition disabled:cursor-not-allowed disabled:opacity-50";
const BTN = {
  primary: "bg-brand text-white hover:bg-brand-dark",
  teal: "bg-teal text-white hover:bg-teal-dark",
  outline: "border border-line-input bg-white text-ink-body hover:border-brand-focus hover:bg-brand-soft",
  danger: "border border-bad-line bg-bad-soft text-bad hover:bg-[#FEE4E2]",
  ghost: "text-brand hover:bg-brand-soft",
};

export function Btn({ variant = "primary", icon, busy, children, className = "", ...props }) {
  return (
    <button type="button" {...props} disabled={props.disabled || busy} className={`${BTN_BASE} ${BTN[variant]} ${className}`}>
      {busy ? <Spinner small light={variant === "primary" || variant === "teal"} /> : icon && <Icon name={icon} size={15} />}
      {children}
    </button>
  );
}

const TONES = {
  blue: "bg-brand-soft text-brand-dark",
  teal: "bg-teal-soft text-teal-text",
  gray: "bg-surface-chip text-ink-sub",
  amber: "bg-warn-soft text-warn",
  red: "bg-bad-soft text-bad-text",
  green: "bg-ok-soft text-ok",
  violet: "bg-[#F4F3FF] text-[#5925DC]",
  pink: "bg-[#FDF2FA] text-[#C11574]",
};

export function Badge({ tone = "gray", icon, children, className = "" }) {
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold ${TONES[tone]} ${className}`}>
      {icon && <Icon name={icon} size={12} />}
      {children}
    </span>
  );
}

// status -> tone (shob page e ekoi rong)
const STATUS_TONE = {
  ok: "green", online: "green", ready: "green", active: "green", sent: "green", delivered: "green", read: "green",
  succeeded: "green", verified: "green", approved: "green", resolved: "teal", closed: "gray",
  open: "blue", ai: "violet", human: "teal", pending: "amber", queued: "amber", awaiting_approval: "amber",
  escalated: "amber", running: "blue", high: "amber", urgent: "red", critical: "red", normal: "gray", low: "gray",
  error: "red", failed: "red", offline: "red", rejected: "red", disabled: "gray", unknown: "gray",
};
export const toneOf = (s) => STATUS_TONE[String(s || "").toLowerCase()] || "gray";
export const StatusBadge = ({ status, label, icon }) => (
  <Badge tone={toneOf(status)} icon={icon}>{label ?? String(status || "—").replaceAll("_", " ")}</Badge>
);

/** Omni pages use the same header as the rest of AI এজেন্ট: section › group, the menu's name for the page,
 *  one line on what it does. `title` is only a fallback for pages that are not in the menu. */
export function PageHeader({ actions }) {
  // the page's name is already in the menu: no title row, only the page's own buttons (if any)
  if (!actions) return null;
  return <div className="mb-3 flex flex-wrap items-center justify-end gap-2">{actions}</div>;
}

export function Card({ className = "", children, ...props }) {
  return <div {...props} className={`rounded-xl border border-line bg-white ${className}`}>{children}</div>;
}

export function CardHeader({ title, subtitle, icon, actions }) {
  return (
    <div className="flex items-start justify-between gap-3 border-b border-line-row px-4 py-3">
      <div className="flex min-w-0 items-start gap-2.5">
        {icon && (
          <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-brand-soft text-brand">
            <Icon name={icon} size={16} />
          </span>
        )}
        <div className="min-w-0">
          <h2 className="text-sm font-bold text-ink">{title}</h2>
          {subtitle && <p className="text-[11.5px] text-ink-muted">{subtitle}</p>}
        </div>
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Kpi({ label, value, hint, icon, tone = "blue" }) {
  const ring = { blue: "bg-brand-soft text-brand", teal: "bg-teal-soft text-teal", amber: "bg-warn-soft text-warn", violet: "bg-[#F4F3FF] text-ai", red: "bg-bad-soft text-bad" }[tone];
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-2">
        <div className="text-[11px] font-bold uppercase tracking-wide text-ink-muted">{label}</div>
        {icon && <span className={`flex h-8 w-8 items-center justify-center rounded-lg ${ring}`}><Icon name={icon} size={17} /></span>}
      </div>
      <div className="mt-1 text-2xl font-black tracking-tight text-ink">{value ?? "—"}</div>
      {hint && <div className="mt-0.5 truncate text-[11.5px] text-ink-muted" title={hint}>{hint}</div>}
    </Card>
  );
}

/** Main app er segmented tab: dhushor track, active shada + brand text. items: [{value, label, count, icon}] */
export function Tabs({ items, value, onChange, className = "" }) {
  return (
    <div className={`inline-flex flex-wrap gap-1 rounded-xl bg-surface-chip p-1 ${className}`} role="tablist">
      {items.map((it) => {
        const active = it.value === value;
        return (
          <button key={it.value} type="button" role="tab" aria-selected={active} onClick={() => onChange(it.value)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-bold transition ${active ? "bg-white text-brand shadow-sm" : "text-ink-sub hover:text-ink"}`}>
            {it.icon && <Icon name={it.icon} size={14} />}
            {it.label}
            {it.count > 0 && <span className="min-w-[18px] rounded-full bg-bad px-1.5 text-[10px] leading-4 text-white">{it.count}</span>}
          </button>
        );
      })}
    </div>
  );
}

/** Choto filter chip (main app er inbox filter er moto) */
export function Chip({ active, onClick, children, count }) {
  return (
    <button type="button" onClick={onClick}
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11.5px] font-semibold transition ${active ? "bg-brand text-white" : "bg-surface-chip text-ink-sub hover:bg-[#EAECF0]"}`}>
      {children}
      {count !== undefined && <span className={active ? "text-white/80" : "text-ink-faint"}>{count}</span>}
    </button>
  );
}

export function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="mb-1 block text-[11px] font-bold uppercase tracking-wide text-ink-muted">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-[11px] text-ink-muted">{hint}</span>}
    </label>
  );
}

export function Empty({ icon = "inbox", title, children }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-line-input bg-white px-4 py-10 text-center">
      <span className="mb-2 flex h-10 w-10 items-center justify-center rounded-full bg-surface-chip text-ink-muted"><Icon name={icon} size={20} /></span>
      {title && <div className="text-sm font-bold text-ink">{title}</div>}
      {children && <div className="mt-0.5 max-w-sm text-xs text-ink-muted">{children}</div>}
    </div>
  );
}

export function ErrorLine({ children }) {
  if (!children) return null;
  return (
    <div className="flex items-start gap-2 rounded-lg bg-bad-soft px-3 py-2 text-xs font-medium text-bad">
      <Icon name="alert-circle" size={15} className="mt-px" />
      <span>{String(children)}</span>
    </div>
  );
}

export function Spinner({ small, light }) {
  const size = small ? "h-3.5 w-3.5 border-[1.5px]" : "h-7 w-7 border-2";
  const color = light ? "border-white/40 border-t-white" : "border-[#C7D7FE] border-t-brand";
  return <span className={`inline-block animate-spin rounded-full ${size} ${color}`} aria-label="Loading" />;
}

export const Loading = () => (
  <div className="flex min-h-[30vh] items-center justify-center" aria-busy="true"><Spinner /></div>
);

export function Modal({ title, onClose, children, width = "max-w-lg" }) {
  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/40 p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`max-h-[90vh] w-full ${width} overflow-y-auto rounded-2xl bg-white p-5 shadow-xl qf-scroll`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 className="text-base font-black text-ink">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Bondho" className="rounded-lg p-1 text-ink-muted hover:bg-surface-chip">
            <Icon name="x" size={18} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

const AVATAR_COLORS = ["#2554C7", "#0E9384", "#7A5AF8", "#C11574", "#B54708", "#175CD3"];
export function Avatar({ name, size = 36, dot }) {
  const initials = (name || "?").trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("") || "?";
  const color = AVATAR_COLORS[[...(name || "?")].reduce((a, c) => a + c.charCodeAt(0), 0) % AVATAR_COLORS.length];
  return (
    <span className="relative inline-flex shrink-0">
      <span className="inline-flex items-center justify-center rounded-full font-bold text-white" style={{ width: size, height: size, background: color, fontSize: size * 0.36 }}>
        {initials}
      </span>
      {dot && <span className="absolute -bottom-0.5 -right-0.5 h-3.5 w-3.5 rounded-full ring-2 ring-white" style={{ background: dot }} />}
    </span>
  );
}

/**
 * Table — shob list er ekoi chehara. columns: [{ key, label, render?(row), align?: "right"|"center", className? }]
 * onRowClick(row) dile row clickable; selected = row key ta highlight.
 */
export function DataTable({ columns, rows, rowKey = "id", onRowClick, selected, empty = "Kono data nei", dense }) {
  if (!rows?.length) return <div className="p-4"><Empty icon="table-off" title={empty} /></div>;
  const pad = dense ? "px-3 py-2" : "px-4 py-2.5";
  return (
    <div className="qf-scroll overflow-x-auto">
      <table className="qf-table w-full text-left text-sm">
        <thead>
          <tr className="border-b border-[#E2E8F0] bg-surface-app">
            {columns.map((c) => (
              <th key={c.key} className={`${pad} whitespace-nowrap text-[11px] font-bold uppercase tracking-wide text-ink-body ${c.align === "right" ? "text-right" : c.align === "center" ? "text-center" : ""}`}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const k = r[rowKey] ?? i;
            return (
              <tr key={k} onClick={onRowClick ? () => onRowClick(r) : undefined}
                className={`border-b border-line-row last:border-0 ${onRowClick ? "cursor-pointer" : ""} ${selected === k ? "bg-brand-soft" : "hover:bg-surface-subtle"}`}>
                {columns.map((c) => (
                  <td key={c.key} className={`${pad} align-middle text-ink-body ${c.align === "right" ? "text-right" : c.align === "center" ? "text-center" : ""} ${c.className || ""}`}>
                    {c.render ? c.render(r) : r[c.key] ?? "—"}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Bipodjonok kaj (delete, rollback, reject) er confirmation */
export function Confirm({ title, children, confirmLabel = "Haa, korun", onConfirm, onClose, busy, error, tone = "danger" }) {
  return (
    <Modal title={title} onClose={onClose}>
      <div className="text-sm text-ink-body">{children}</div>
      <div className="mt-3"><ErrorLine>{error}</ErrorLine></div>
      <div className="mt-4 flex justify-end gap-2">
        <Btn variant="outline" onClick={onClose}>Na</Btn>
        <Btn variant={tone} busy={busy} onClick={onConfirm}>{confirmLabel}</Btn>
      </div>
    </Modal>
  );
}

/** Card er nicher action sari (dane aligned) */
export const CardFooter = ({ children }) => (
  <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line-row bg-surface-subtle px-4 py-2.5">{children}</div>
);

export function Switch({ checked, onChange, label }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className="inline-flex items-center gap-2 text-xs font-semibold text-ink-body">
      <span className={`relative h-5 w-9 rounded-full transition ${checked ? "bg-brand" : "bg-line-input"}`}>
        <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition ${checked ? "left-[18px]" : "left-0.5"}`} />
      </span>
      {label}
    </button>
  );
}
