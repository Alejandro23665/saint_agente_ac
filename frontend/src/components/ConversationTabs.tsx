import { useState, type ReactNode } from "react";
import { Button } from "./Button";
import { SlidersHorizontal } from "lucide-react";
import { Modal } from "./Modal";
import { NavLink } from "react-router-dom";

/** Las dos vistas de Conversaciones: la bandeja de entrada y el historial. */
export function ConversationTabs() {
  const cls = ({ isActive }: { isActive: boolean }) => (isActive ? "tab active" : "tab");
  return (
    <nav className="conv-tabs" aria-label="Vistas de conversaciones">
      <NavLink to="/bandeja" className={cls}>
        Bandeja de entrada
      </NavLink>
      <NavLink to="/historial" className={cls}>
        Historial
      </NavLink>
    </nav>
  );
}

export function ConversationTools({ count, clear, children }: {
  count: number;
  clear: () => void;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const label = "Buscar y filtrar";
  return (
    <>
      <button type="button" className="btn-icon inbox-toggle" title={label}
        aria-label={count ? `${label} (${count})` : label}
        aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen(true)}>
        <SlidersHorizontal size={18} aria-hidden="true" />
        {count > 0 && <span className="inbox-count">{count}</span>}
      </button>
      {open && (
        <Modal title={label} onClose={() => setOpen(false)} footer={
          <>
            <Button variant="ghost" onClick={clear}>Limpiar todo</Button>
            <Button onClick={() => setOpen(false)}>Ver resultados</Button>
          </>
        }>
          <div className="conversation-options" onKeyDown={(event) => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing &&
                event.target instanceof HTMLInputElement && event.target.type === "search") {
              setOpen(false);
            }
          }}>
            {children}
          </div>
        </Modal>
      )}
    </>
  );
}
