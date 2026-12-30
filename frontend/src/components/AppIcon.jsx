// The app's own section icons, with colour artwork for cards and black artwork as a tintable mask.
// Usage: <AppIcon name="task" size={24} color="#2456C8" /> or variant="color".
// Names: ai-agent calls chat complete followup group guest-profile home notice overview pending
//        performance permission program report settings sheet social-inbox task user-profile
const blackFiles = import.meta.glob("../assets/app-icons/black/*.png", { eager: true, import: "default" });
const colorFiles = import.meta.glob("../assets/app-icons/color/*.png", { eager: true, import: "default" });
const iconUrls = (files) => Object.fromEntries(
  Object.entries(files).map(([path, url]) => [path.split("/").pop().replace(".png", ""), url]),
);
const BLACK_URLS = iconUrls(blackFiles);
const COLOR_URLS = iconUrls(colorFiles);

export const hasAppIcon = (name) => Boolean(BLACK_URLS[name]);

export default function AppIcon({ name, size = 24, color, className = "", style, variant = "black" }) {
  const url = variant === "color" ? COLOR_URLS[name] : BLACK_URLS[name];
  if (!url) return null;
  if (variant === "color") {
    return (
      <img
        aria-hidden="true"
        alt=""
        className={`inline-block flex-shrink-0 object-contain ${className}`}
        draggable="false"
        src={url}
        style={{ width: size, height: size, ...style }}
      />
    );
  }
  const mask = `url("${url}")`;
  return (
    <span
      aria-hidden="true"
      className={`inline-block flex-shrink-0 ${className}`}
      style={{
        width: size,
        height: size,
        backgroundColor: color || "currentColor",
        WebkitMaskImage: mask,
        maskImage: mask,
        WebkitMaskRepeat: "no-repeat",
        maskRepeat: "no-repeat",
        WebkitMaskPosition: "center",
        maskPosition: "center",
        WebkitMaskSize: "contain",
        maskSize: "contain",
        ...style,
      }}
    />
  );
}
