import { useEffect, useState } from "react";
import { parseDhakaDate } from "../utils/format.js";

function pad(n) {
  return String(Math.max(0, n)).padStart(2, "0");
}

function diffParts(eventDate) {
  const target = parseDhakaDate(eventDate);
  if (!target) return null;
  const diff = target.getTime() - Date.now();
  if (diff <= 0) return null;
  return {
    days: Math.floor(diff / 86400000),
    hours: Math.floor((diff % 86400000) / 3600000),
    mins: Math.floor((diff % 3600000) / 60000),
    secs: Math.floor((diff % 60000) / 1000),
  };
}

const BOX = {
  lg: ["min-w-[46px] px-2 py-1.5", "text-lg", "text-[9px]"],
  // a little smaller: the PC card when instructions are shown
  md: ["min-w-[42px] px-2 py-1", "text-base leading-tight", "text-[8.5px] leading-tight"],
};

function Box({ value, label, active, size }) {
  const [box, num, cap] = BOX[size] || BOX.lg;
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-lg border transition-colors ${box} ${
        active ? "border-accent/30 bg-accent-soft" : "border-border bg-white"
      }`}
    >
      <span className={`font-display font-bold text-ink tabular-nums ${num}`}>{pad(value)}</span>
      <span className={`font-semibold uppercase tracking-wide text-faint ${cap}`}>{label}</span>
    </div>
  );
}

export default function Countdown({ eventDate, onExpire, size = "lg" }) {
  const [parts, setParts] = useState(eventDate ? diffParts(eventDate) : null);

  useEffect(() => {
    if (!eventDate) return;
    const id = setInterval(() => {
      const next = diffParts(eventDate);
      setParts(next);
      if (!next && onExpire) onExpire();
    }, 1000);
    return () => clearInterval(id);
  }, [eventDate, onExpire]);

  if (!eventDate) return null;

  if (!parts) {
    return (
      <div className="rounded-lg bg-success-soft px-4 py-2 text-center text-sm font-semibold text-success">
        🎉 প্রোগ্রাম শুরু হয়েছে! স্বাগতম।
      </div>
    );
  }

  return (
    <div className={`flex items-center justify-center ${size === "md" ? "gap-1.5" : "gap-2"}`}>
      <Box size={size} value={parts.days} label="দিন" active={parts.days > 0} />
      <Box size={size} value={parts.hours} label="ঘণ্টা" active={parts.hours > 0 || parts.days > 0} />
      <Box size={size} value={parts.mins} label="মিনিট" active={parts.mins > 0 || parts.hours > 0 || parts.days > 0} />
      <Box size={size} value={parts.secs} label="সেকেন্ড" active />
    </div>
  );
}
