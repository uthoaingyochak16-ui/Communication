import client from "./guest.js";

// YouTube in the Social Inbox — backend/app/routers/youtube.py
// connect: social.setup · videos / comments / reply: social.comments
export const getYouTube = () => client.get("/api/social/youtube");
export const saveYouTubeClient = (clientId, clientSecret) =>
  client.put("/api/social/youtube/client", { client_id: clientId, client_secret: clientSecret });
export const startYouTubeConnect = () => client.post("/api/social/youtube/connect", { origin: window.location.origin });
// channel = one channel's id (many channels can be connected); none = every channel
export const disconnectYouTube = (channel = "") => client.delete("/api/social/youtube", { params: channel ? { channel } : {} });
export const listYouTubeVideos = (page = "") => client.get("/api/social/youtube/videos", { params: page ? { page } : {} });
export const listYouTubeComments = (video = "", page = "", channel = "") =>
  client.get("/api/social/youtube/comments", { params: { ...(video ? { video } : {}), ...(page ? { page } : {}), ...(channel ? { channel } : {}) } });
export const replyYouTubeComment = (threadId, text, channel = "") =>
  client.post(`/api/social/youtube/comments/${encodeURIComponent(threadId)}/reply`, { text, channel });
