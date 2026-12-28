import { useEffect, useRef, useState } from "react";

import { inboxApi } from "../api/inbox";
import { Icon } from "./Icon";
import { Modal } from "./Modal";

export function MessagePhoto({ conversationId, messageId }: { conversationId: string; messageId: string }) {
  const frame = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    const node = frame.current;
    if (!node) return;
    if (typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { root: node.closest(".thread"), rootMargin: "160px" });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!visible) return;
    let active = true;
    let objectUrl: string | undefined;
    void inboxApi.image(conversationId, messageId).then(
      (blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setUrl(objectUrl);
      },
      () => { if (active) setFailed(true); },
    );
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [conversationId, messageId, visible, attempt]);

  return (
    <div className="msg-photo" ref={frame}>
      {failed ? (
        <button type="button" className="msg-photo-placeholder" onClick={() => {
          setFailed(false);
          setUrl(null);
          setAttempt((current) => current + 1);
        }}>
          <Icon name="refresh" size={18} /> Reintentar carga de foto
        </button>
      ) : url ? (
        <button type="button" className="msg-photo-button" aria-label="Ampliar foto del mensaje" onClick={() => setExpanded(true)}>
          <img src={url} alt="Foto recibida" onError={() => { setFailed(true); setExpanded(false); }} />
        </button>
      ) : (
        <span className="msg-photo-placeholder"><Icon name="fileText" size={18} /> Cargando foto…</span>
      )}
      {expanded && url && !failed && (
        <Modal title="Foto del mensaje" onClose={() => setExpanded(false)} wide>
          <img className="msg-photo-full" src={url} alt="Foto recibida ampliada" />
        </Modal>
      )}
    </div>
  );
}
