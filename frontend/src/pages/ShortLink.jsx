import { useEffect, useState } from "react";
import { Navigate, useParams } from "react-router-dom";
import { resolveShortLink } from "../api/guest.js";

/** /s/<code>: a short registration link → the program's registration page
 *  (with the same share attribution as the long link). */
export default function ShortLink() {
  const { code } = useParams();
  const [target, setTarget] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    resolveShortLink(code)
      .then((res) => {
        const { project_id: projectId, share_token: token } = res.data || {};
        setTarget(`/?q=${encodeURIComponent(projectId)}${token ? `&via=${encodeURIComponent(token)}` : ""}`);
      })
      .catch(() => setError("লিংকটি পাওয়া যায়নি বা মেয়াদ শেষ হয়েছে।"));
  }, [code]);
  if (target) return <Navigate to={target} replace />;
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 text-center text-sm text-slate-600">
      {error || "লোড হচ্ছে…"}
    </div>
  );
}
