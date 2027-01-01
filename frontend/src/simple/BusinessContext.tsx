import { useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";

import { profileLink, useProfileId } from "../api/profileScope";
import { useRole } from "../auth/session";
import type { IconName } from "../components/Icon";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { useDashboard } from "../layout/dashboard";
import "../pages/sales-workspace.css";
import "./business-context.css";

type FactKind = "channels" | "agent";
type Context = {
  title: string;
  icon: IconName;
  fact?: FactKind;
  note?: string;
  links: { to: string; label: string; manager?: boolean; profile?: boolean }[];
};

const CONTEXT: Record<string, Context> = {
  "/cuenta": { title: "Canales y atención", icon: "settings", fact: "channels", links: [
    { to: "/cuenta/horario", label: "Revisar horario de atención" },
  ] },
  "/cuenta/negocio": { title: "Dónde se usan estos datos", icon: "building",
    note: "El agente consulta la información del negocio al responder a tus clientes.", links: [
      { to: "/agente", label: "Ver agentes del negocio" },
    ] },
  "/cuenta/horario": { title: "Atención y reservas", icon: "clock",
    note: "El horario de atención controla cuándo responde el agente. La disponibilidad para reservas se configura en Agenda.", links: [
      { to: "/agenda", label: "Abrir Agenda" },
    ] },
  "/cuenta/telefono": { title: "WhatsApp y conversaciones", icon: "phone", fact: "channels", links: [
    { to: "/bandeja", label: "Abrir conversaciones" },
  ] },
  "/cuenta/instagram": { title: "Instagram y conversaciones", icon: "instagram", fact: "channels", links: [
    { to: "/instagram/comentarios", label: "Revisar comentarios" },
    { to: "/bandeja", label: "Abrir conversaciones" },
  ] },
  "/numeros": { title: "WhatsApp del negocio", icon: "phone", fact: "channels", links: [
    { to: "/bandeja", label: "Abrir conversaciones" },
  ] },
  "/agente": { title: "Atención automática", icon: "sparkles", fact: "agent", links: [
    { to: "/cuenta/horario", label: "Revisar horario" },
    { to: "/cuenta", label: "Revisar canales" },
  ] },
  "/agente/intenciones": { title: "Intenciones en uso", icon: "chat",
    note: "Las categorías ayudan al agente a clasificar los motivos de contacto.", links: [
      { to: "/agente/personalidad?prueba=1", label: "Abrir el simulador del perfil", profile: true },
    ] },
  "/agente/personalidad": { title: "Configuración del perfil", icon: "sliders", links: [
    { to: "/agente/contenido", label: "Revisar conocimiento", profile: true },
    { to: "/agente/catalogo", label: "Consultar catálogo", profile: true },
    { to: "/agente/intenciones", label: "Revisar intenciones", profile: true },
  ] },
  "/agente/catalogo/crear": { title: "Inventario de este agente", icon: "package",
    note: "Los productos que guardes en el asistente se añadirán al perfil abierto.", links: [
      { to: "/agente/catalogo", label: "Ver inventario", profile: true },
    ] },
  "/agente/catalogo/fuentes": { title: "Fuentes de este agente", icon: "database",
    note: "Revisa los productos importados en el catálogo del mismo perfil.", links: [
      { to: "/agente/catalogo", label: "Abrir este catálogo", profile: true },
    ] },
  "/calidad": { title: "Agente en evaluación", icon: "sparkles", fact: "agent", links: [
    { to: "/agente", label: "Abrir perfiles de agentes" },
    { to: "/reglas", label: "Revisar automatizaciones" },
  ] },
  "/analiticas": { title: "Explorar los resultados", icon: "chart", links: [
    { to: "/embudos", label: "Ver oportunidades" },
    { to: "/pedidos", label: "Ver pedidos" },
    { to: "/consumo", label: "Consultar consumo", manager: true },
  ] },
  "/equipo": { title: "Acceso y seguridad", icon: "shield",
    note: "Los permisos se aplican al negocio que tienes abierto.", links: [
      { to: "/ajustes", label: "Abrir ajustes de cuenta" },
    ] },
  "/ajustes": { title: "Datos operativos", icon: "settings", links: [
    { to: "/cuenta/horario", label: "Horario y atención" },
    { to: "/cuenta", label: "Canales del negocio" },
    { to: "/equipo", label: "Equipo y permisos", manager: true },
  ] },
  "/consumo": { title: "Qué incluye el consumo", icon: "chart",
    note: "Los mensajes y las respuestas de IA se contabilizan para el negocio y el periodo que estás consultando.", links: [
      { to: "/analiticas", label: "Abrir analíticas", manager: true },
    ] },
};

function BusinessContextPanel({ context, onClose }: { context: Context; onClose: () => void }) {
  const { canEdit } = useRole();
  const profileId = useProfileId();
  const { agent, numbers, instagram } = useDashboard();
  const links = context.links.filter((link) => !link.manager || canEdit);
  const channelCount = (rows: { status: string }[] | null) =>
    rows ? rows.filter((row) => row.status === "open").length : "—";

  return (
    <SalesContextPanel title={context.title} icon={context.icon} onClose={onClose}>
      {context.note && <p>{context.note}</p>}
      {context.fact === "agent" && agent && (
        <dl className="sales-context-facts">
          <div><dt>Agente</dt><dd>{agent.name}</dd></div>
          <div><dt>Estado</dt><dd>{agent.is_active === false ? "Pausado" : "En uso"}</dd></div>
        </dl>
      )}
      {context.fact === "channels" && (
        <dl className="sales-context-facts">
          <div><dt>WhatsApp</dt><dd>{channelCount(numbers)} conectados</dd></div>
          <div><dt>Instagram</dt><dd>{channelCount(instagram)} conectados</dd></div>
        </dl>
      )}
      <div className="business-context-links">
        {links.map((link) => (
          <Link key={link.to} to={link.profile ? profileLink(link.to, profileId) : link.to}>{link.label}</Link>
        ))}
      </div>
    </SalesContextPanel>
  );
}

export function BusinessContext({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const [dismissed, setDismissed] = useState<string | null>(null);
  const { canEdit } = useRole();
  const path = pathname.replace(/\/$/, "");
  const context = path === "/consumo" && !canEdit ? undefined : CONTEXT[path];
  if (!context) return <>{children}</>;

  return (
    <ContextSplit className="business-context-shell" context={dismissed === path ? undefined :
      <BusinessContextPanel context={context} onClose={() => setDismissed(path)} />}>
      {dismissed === path && (
        <button type="button" className="link-button business-context-toggle" onClick={() => setDismissed(null)}>
          Mostrar contexto
        </button>
      )}
      {children}
    </ContextSplit>
  );
}
