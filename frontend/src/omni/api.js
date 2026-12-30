// AI এজেন্ট section (Omni Agent pages) — every call goes through THIS app's backend (/api/omni/...), with this
// app's own login. The backend forwards it to Omni Agent with the user's role (see backend/app/routers/omni_proxy.py).
import client from "../api/guest.js";

export const OMNI_PREFIX = "/api/omni";

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function query(params) {
  if (!params) return "";
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, x)); // FastAPI list param: ?state=a&state=b
    else q.append(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : "";
}

function detail(data, status) {
  const d = data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return `Server error (${status})`;
}

/** Omni path ("/api/v1/...", "/health/ready") -> this app's proxy URL. */
export const omniUrl = (path) => OMNI_PREFIX + (path.startsWith("/") ? path : `/${path}`);

export async function api(path, { method = "GET", body, params, responseType } = {}) {
  try {
    const res = await client.request({
      url: omniUrl(path) + query(params),
      method,
      data: body,
      responseType,
      timeout: 180000, // AI answers / document uploads can take a while
    });
    return res.data;
  } catch (err) {
    if (err.response) throw new ApiError(detail(err.response.data, err.response.status), err.response.status);
    throw new ApiError("সার্ভারে সংযোগ হচ্ছে না", 0);
  }
}

export const get = (p, params) => api(p, { params });
export const post = (p, body) => api(p, { method: "POST", body: body ?? {} });
export const put = (p, body) => api(p, { method: "PUT", body });
export const patch = (p, body) => api(p, { method: "PATCH", body });
export const del = (p) => api(p, { method: "DELETE" });
/** A file from Omni (CSV / JSONL export) as a Blob. */
export const getBlob = (p, params) => api(p, { params, responseType: "blob" });
