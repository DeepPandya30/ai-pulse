/** API calls used by components (mutations). Reads go through SWR with lib/api fetcher. */
import { api } from "@/lib/api";
import type { AskResponse, Collection, Followed, Preferences, User } from "@/types";

export const authApi = {
  login: (email: string, password: string) => api<{ user: User }>("/auth/login", { method: "POST", json: { email, password } }),
  register: (name: string, email: string, password: string) =>
    api<{ user: User }>("/auth/register", { method: "POST", json: { name, email, password } }),
  logout: () => api("/auth/logout", { method: "POST" }),
  forgot: (email: string) => api<{ message: string }>("/auth/forgot-password", { method: "POST", json: { email } }),
  reset: (token: string, password: string) => api<{ message: string }>("/auth/reset-password", { method: "POST", json: { token, password } }),
  verify: (token: string) => api<{ message: string }>("/auth/verify-email", { method: "POST", json: { token } }),
  resendVerification: () => api<{ message: string }>("/auth/resend-verification", { method: "POST" }),
};

export const userApi = {
  bookmark: (article_id: number, collection_id?: number) => api("/bookmarks", { method: "POST", json: { article_id, collection_id } }),
  unbookmark: (article_id: number) => api(`/bookmarks/${article_id}`, { method: "DELETE" }),
  markRead: (article_id: number, reading_duration = 0) => api("/history", { method: "POST", json: { article_id, reading_duration } }),
  markUnread: (article_id: number) => api(`/history/${article_id}`, { method: "DELETE" }),
  clearHistory: () => api("/history", { method: "DELETE" }),
  createCollection: (name: string) => api<Collection>("/collections", { method: "POST", json: { name } }),
  deleteCollection: (id: number) => api(`/collections/${id}`, { method: "DELETE" }),
  follow: (entity_type: string, entity_name: string) => api<Followed>("/entities/follow", { method: "POST", json: { entity_type, entity_name } }),
  unfollow: (id: number) => api(`/entities/follow/${id}`, { method: "DELETE" }),
  updatePreferences: (body: Partial<Preferences> & { reset?: boolean }) => api<Preferences>("/users/preferences", { method: "PATCH", json: body }),
  updateProfile: (body: { name?: string; profile_image?: string }) => api<User>("/users/profile", { method: "PATCH", json: body }),
};

export const aiApi = {
  ask: (question: string, category?: string) => api<AskResponse>("/ai/ask", { method: "POST", json: { question, category } }),
};
