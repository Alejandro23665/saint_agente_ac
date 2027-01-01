import { createContext, useContext, useState, type ReactNode } from "react";

// AppLayout remonta el proveedor al cambiar de usuario o negocio.
// No guardar mensajes de clientes en el almacenamiento del navegador.
type Draft = { text: string; sending: boolean };
const empty: Draft = { text: "", sending: false };
const Drafts = createContext<{
  items: Map<string, Draft>;
  update: (id: string, draft: Draft) => void;
} | null>(null);

export function ReplyDrafts({ children }: { children: ReactNode }) {
  const [items, setItems] = useState(new Map<string, Draft>());
  function update(id: string, draft: Draft) {
    setItems(current => {
      const next = new Map(current);
      if (draft.text || draft.sending) next.set(id, draft);
      else next.delete(id);
      return next;
    });
  }
  return <Drafts.Provider value={{ items, update }}>{children}</Drafts.Provider>;
}

export function useReplyDraft(id: string) {
  const store = useContext(Drafts);
  if (!store) throw new Error("Falta ReplyDrafts");
  return { draft: store.items.get(id) ?? empty, save: (draft: Draft) => store.update(id, draft) };
}

export function DraftStatus({ id }: { id: string }) {
  const { draft } = useReplyDraft(id);
  return draft.text ? <span className="draft-tag">{draft.sending ? "Enviando…" : "Borrador"}</span> : null;
}
