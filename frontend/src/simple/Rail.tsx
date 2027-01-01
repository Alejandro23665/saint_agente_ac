import { NavLink } from "react-router-dom";
import { House, MessagesSquare, CalendarDays, LifeBuoy, History, MessageCircle, Users, Package, FileText, ChartNoAxesColumn, ListFilter, CalendarClock, Megaphone, Bot, BookOpen, Boxes, Workflow, Settings, Store, UsersRound, Wallet, PanelLeftClose, PanelLeftOpen, type LucideIcon } from "lucide-react";
import { useRole } from "../auth/session";
import { destinations } from "./destinations";

const groups: [string, [string, LucideIcon][]][] = [
  ["", [["inicio", House], ["conversaciones", MessagesSquare], ["pedidos", Package], ["seguimientos", CalendarClock], ["analiticas", ChartNoAxesColumn]]],
  ["Atención", [["agenda", CalendarDays], ["comentarios_ig", MessageCircle], ["soporte", LifeBuoy], ["historial", History]]],
  ["Ventas", [["cotizaciones", FileText], ["clientes", Users], ["embudos", ListFilter]]],
  ["Marketing", [["campanas", Megaphone]]],
  ["Inteligencia artificial", [["agente", Bot], ["catalogo", Boxes], ["contenido", BookOpen], ["reglas", Workflow], ["calidad", ListFilter]]],
  ["Configuración", [["cuenta", Store], ["equipo", UsersRound], ["consumo", Wallet], ["ajustes", Settings]]],
];

export function Rail({ collapsed, toggle, waiting }: { collapsed: boolean; toggle: () => void; waiting: number }) {
  const { canEdit } = useRole();
  return (
    <nav className="saint-rail" aria-label="Secciones">
      <div className="rail-head">
        {!collapsed && (
          <div className="rail-brand">
            <img src="/logo-saint.png" alt="Saint" className="rail-brand-img" />
            <span className="rail-brand-tag" aria-hidden="true">Artificial Intelligence</span>
          </div>
        )}
        <button
          type="button"
          className="rail-toggle"
          onClick={toggle}
          aria-expanded={!collapsed}
          aria-label={collapsed ? "Expandir menú" : "Contraer menú"}
          title={collapsed ? "Expandir menú" : "Contraer menú"}
        >
          {collapsed ? <PanelLeftOpen size={20} /> : <PanelLeftClose size={18} />}
        </button>
        {collapsed && (
          <div className="rail-compact-brand" title="Saint · Artificial Intelligence">
            <span className="rail-compact-circle">
              <img src="/favicon.png" alt="Saint" />
            </span>
          </div>
        )}
      </div>
      {groups.map(([title, links]) => (
        <div className="rail-group" key={title || "principal"}>
          {title && <strong className="rail-section-title">{title}</strong>}
          {links.map(([id, Glyph]) => {
            if (id === "consumo" && !canEdit) return null;
            const [, label, url] = destinations.find(([key]) => key === id)!;
            const name = id === "conversaciones" ? "Chats" : label;
            return (
              <NavLink key={id} to={url} end={id === "agente"} title={name} aria-label={name}>
                <Glyph size={collapsed ? 21 : 18} strokeWidth={collapsed ? 1.95 : 1.8} />
                <span>{name}</span>
                {id === "conversaciones" && waiting > 0 && <b>{waiting}</b>}
              </NavLink>
            );
          })}
        </div>
      ))}
    </nav>
  );
}
