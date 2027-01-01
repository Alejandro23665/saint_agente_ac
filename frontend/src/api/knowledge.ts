// Conocimiento: /knowledge (ver backend/app/api/knowledge.py).
import { profileApi } from "./profileScope";
import type { KnowledgeSource, KnowledgeSourceDetail, KnowledgeUpload } from "./types";

export function makeKnowledgeApi(agentId?: string) {
  const api = profileApi(agentId);
  return {
    list: () => api<KnowledgeSource[]>("/knowledge"),
    get: (id: string) => api<KnowledgeSourceDetail>(`/knowledge/${id}`),
    // 202: queda "processing"; llega knowledge.changed por /events al terminar.
    upload: (title: string, text: string) =>
      api<KnowledgeUpload>("/knowledge", { method: "POST", body: { title, text } }),
    // PDF, Word, Excel, CSV, JSON, texto o imagen: se convierte en texto en el servidor y sigue el mismo camino.
    uploadFile: (file: File, title?: string) => {
      const form = new FormData();
      form.append("file", file);
      if (title) form.append("title", title);
      return api<KnowledgeUpload>("/knowledge/files", { method: "POST", body: form });
    },
    uploadUrl: (url: string, title?: string) =>
      api<KnowledgeUpload>("/knowledge/url", {
        method: "POST",
        body: { url, ...(title ? { title } : {}) },
      }),
    retry: (id: string) => api<KnowledgeSource>(`/knowledge/${id}/retry`, { method: "POST" }),
    remove: (id: string) => api<void>(`/knowledge/${id}`, { method: "DELETE" }),
  };
}

export const knowledgeApi = makeKnowledgeApi();
