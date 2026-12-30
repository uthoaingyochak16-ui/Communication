import client from "./guest.js";

// Settings → সফটওয়্যার ডকুমেন্টেশন (backend/app/docs/*.md) — only the features this person can use
export const listDocs = () => client.get("/api/docs");
export const getDoc = (slug) => client.get(`/api/docs/${encodeURIComponent(slug)}`);
export const searchDocs = (q) => client.get("/api/docs/search", { params: { q } });
