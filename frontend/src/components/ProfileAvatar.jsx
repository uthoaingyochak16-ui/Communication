import { useState } from "react";
import { API_BASE } from "../api/guest.js";

export function profileImageSrc(imageUrl) {
  if (!imageUrl) return "";
  return imageUrl.startsWith("http") ? imageUrl : `${API_BASE}${imageUrl}`;
}

export default function ProfileAvatar({
  name = "",
  imageUrl = "",
  className = "h-8 w-8",
  fallbackClassName = "bg-blue-600",
}) {
  const [failedUrl, setFailedUrl] = useState("");
  const shared = `${className} flex-shrink-0 rounded-full object-cover`;
  // a picture that is really gone (the app's one retry failed too, see utils/uploadImageRetry.js) shows the initial,
  // never a broken-picture icon (user's screenshot, 14 Dec 2026); a new imageUrl is tried again
  if (imageUrl && failedUrl !== imageUrl) {
    return (
      <img key={imageUrl} src={profileImageSrc(imageUrl)} alt={name || "প্রোফাইল"} className={shared}
        onError={(event) => { if (event.currentTarget.dataset.qfFailed) setFailedUrl(imageUrl); }} />
    );
  }
  return (
    <div className={`${shared} flex items-center justify-center text-[11px] font-bold text-white ${fallbackClassName}`}>
      {(name || "?").charAt(0).toUpperCase()}
    </div>
  );
}
