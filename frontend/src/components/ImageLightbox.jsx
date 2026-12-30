import { useEffect } from "react";

/** Full-screen image viewer. Click the backdrop, ✕ or press Esc to close. */
export default function ImageLightbox({ src, alt = "", onClose }) {
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [onClose]);

  if (!src) return null;
  return (
    <div
      className="fixed inset-0 z-[90] flex items-center justify-center bg-black/85 p-3 sm:p-8"
      role="dialog"
      aria-modal="true"
      aria-label={alt || "ছবি"}
      onClick={onClose}
    >
      <button
        type="button"
        onClick={onClose}
        aria-label="বন্ধ"
        className="absolute right-3 top-3 flex h-9 w-9 items-center justify-center rounded-full bg-white/15 text-lg text-white hover:bg-white/25"
      >
        ✕
      </button>
      <img
        src={src}
        alt={alt}
        onClick={(e) => e.stopPropagation()}
        className="max-h-full max-w-full rounded-xl object-contain shadow-2xl"
      />
    </div>
  );
}
