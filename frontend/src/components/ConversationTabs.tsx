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
