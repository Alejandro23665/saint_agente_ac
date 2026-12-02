// Instagram: /instagram (ver backend/app/api/instagram.py).
import { api, query } from "./client";
import type { InstagramAccount, InstagramPageChoice } from "./types";

export const instagramApi = {
  list: () => api<InstagramAccount[]>("/instagram"),
  // Qué métodos de conexión configuró Saint (si falta uno, el panel oculta su botón).
  methods: () => api<{ instagram: boolean; facebook: boolean }>("/instagram/methods"),
  // La dirección de Meta a la que hay que mandar al negocio para autorizar.
  connectUrl: () => api<{ url: string }>("/instagram/connect"),
  facebookConnectUrl: () => api<{ url: string }>("/instagram/facebook/connect"),
  // Si el negocio tiene varias Páginas, el panel le pide elegir.
  facebookPages: (state: string) =>
    api<InstagramPageChoice[]>(`/instagram/facebook/pages${query({ state })}`),
  facebookFinish: (state: string, pageId: string) =>
    api<InstagramAccount>("/instagram/facebook/connect", {
      method: "POST",
      body: { state, page_id: pageId },
    }),
  disconnect: (id: string) => api<void>(`/instagram/${id}`, { method: "DELETE" }),
};
