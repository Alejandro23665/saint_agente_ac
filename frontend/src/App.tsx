import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";

import { useAuth } from "./auth/session";
import { inSetup } from "./auth/setupProgress";
import { Logo } from "./components/Logo";
import { LandingPage } from "./landing/LandingPage";
import { AppLayout } from "./layout/AppLayout";
import { AcceptInvitation } from "./pages/AcceptInvitation";
import { AccountBusiness, AccountFrame, AccountHours, AccountHub, AccountInstagram, AccountPhones } from "./pages/AccountHub";
import { AdminFrame, AdminTenants, AdminUsers } from "./pages/AdminConsole";
import { AgentCatalog, AgentFrame, AgentHub } from "./pages/AgentHub";
import { AgentIntents } from "./pages/AgentIntents";
import { ChooseBusiness } from "./pages/ChooseBusiness";
import { DataSources } from "./pages/DataSources";
import { Knowledge } from "./pages/Knowledge";
import { Login } from "./pages/Login";
import { Numbers } from "./pages/Numbers";
import { Register } from "./pages/Register";
import { Settings } from "./pages/Settings";
import { Team } from "./pages/Team";
import { Usage } from "./pages/Usage";
import { SaintOnboarding } from "./saint/SaintOnboarding";
import { SimpleHome } from "./simple/SimpleHome";

const History = lazy(() => import("./pages/History").then((module) => ({ default: module.History })));
const Inbox = lazy(() => import("./pages/Inbox").then((module) => ({ default: module.Inbox })));
const AgentPage = lazy(() => import("./pages/Agent").then((module) => ({ default: module.AgentPage })));
const CatalogChatBuilder = lazy(() => import("./saint/CatalogChatBuilder").then((module) => ({ default: module.CatalogChatBuilder })));
const Customers = lazy(() => import("./pages/Customers").then((module) => ({ default: module.Customers })));
const Rules = lazy(() => import("./pages/Rules").then((module) => ({ default: module.Rules })));
const Quality = lazy(() => import("./pages/Quality").then((module) => ({ default: module.Quality })));
const Agenda = lazy(() => import("./pages/Agenda").then((m) => ({ default: m.Agenda })));
const Support = lazy(() => import("./pages/Support").then((m) => ({ default: m.Support })));
const Pipelines = lazy(() => import("./pages/Pipelines").then((module) => ({ default: module.Pipelines })));
const Followups = lazy(() => import("./pages/Followups").then((module) => ({ default: module.Followups })));
const Campaigns = lazy(() => import("./pages/Campaigns").then((module) => ({ default: module.Campaigns })));
const QuotesOrders = lazy(() => import("./pages/QuotesOrders").then((module) => ({ default: module.QuotesOrders })));
const InstagramComments = lazy(() => import("./pages/InstagramComments").then((module) => ({ default: module.InstagramComments })));
const Analytics = lazy(() => import("./pages/Analytics").then((module) => ({ default: module.Analytics })));
const PublicCatalog = lazy(() => import("./pages/PublicCatalog").then((module) => ({ default: module.PublicCatalog })));

function Splash() {
  return (
    <div className="splash" role="status" aria-label="Cargando el panel">
      <Logo width={150} />
    </div>
  );
}

export function App() {
  const { status, session } = useAuth();
  const location = useLocation();

  if (status === "loading") return <Splash />;

  // El enlace de invitación se abre con o sin sesión (y no debe perder el #token).
  if (location.pathname === "/invitacion") return <AcceptInvitation />;

  // Catálogo web público compartible por slug (accesible con o sin sesión).
  if (location.pathname.startsWith("/c/")) {
    return (
      <Routes>
        <Route path="/c/:slug" element={<Suspense fallback={<Splash />}><PublicCatalog /></Suspense>} />
      </Routes>
    );
  }

  // Registro público de cuenta nueva (accesible con o sin sesión).
  if (location.pathname === "/registro") return <Register />;

  if (status === "anonymous") {
    if (location.pathname === "/" || location.pathname === "/landing") return <LandingPage />;
    return location.pathname === "/iniciar-sesion" ? (
      <Login />
    ) : (
      <Navigate to="/iniciar-sesion" replace state={{ from: location.pathname }} />
    );
  }

  if (!session || !session.active_tenant) {
    // Personal de Saint sin negocio propio: puede entrar directo al Panel Superadmin.
    if (session?.user.is_platform_admin && session.tenants.length === 0) {
      return (
        <Routes>
          <Route path="/admin" element={<AdminFrame standalone />}>
            <Route index element={<AdminTenants />} />
            <Route path="usuarios" element={<AdminUsers />} />
          </Route>
          <Route path="/configurar" element={<SaintOnboarding />} />
          <Route path="/configurar/saint" element={<SaintOnboarding />} />
          <Route path="*" element={<Navigate to="/admin" replace />} />
        </Routes>
      );
    }
    // Sin negocios todavía: configurar el primero conversando con Saint.
    if (!session || session.tenants.length === 0) {
      if (location.pathname === "/configurar" || location.pathname === "/configurar/saint") {
        return <SaintOnboarding />;
      }
      return <Navigate to="/configurar" replace />;
    }
    return location.pathname === "/elegir-negocio" ? <ChooseBusiness /> : <Navigate to="/elegir-negocio" replace />;
  }

  // A mitad del asistente (ya con negocio creado): seguir ahí hasta terminar.
  if (session.active_tenant && inSetup(session.user.id)) {
    return <SaintOnboarding />;
  }

  const back = (location.state as { from?: string } | null)?.from;
  return (
    <Routes>
      <Route path="/landing" element={<LandingPage />} />
      <Route path="/configurar" element={<SaintOnboarding />} />
      <Route path="/configurar/saint" element={<SaintOnboarding />} />
      <Route path="/iniciar-sesion" element={<Navigate to={back && back !== "/iniciar-sesion" ? back : "/"} replace />} />
      <Route path="/elegir-negocio" element={session.tenants.length > 1 ? <ChooseBusiness /> : <Navigate to="/" replace />} />
      <Route element={<AppLayout />}>
        <Route index element={<SimpleHome />} />
        <Route path="cuenta" element={<AccountFrame />}>
          <Route index element={<AccountHub />} />
          <Route path="negocio" element={<AccountBusiness />} />
          <Route path="horario" element={<AccountHours />} />
          <Route path="telefono" element={<AccountPhones />} />
          <Route path="instagram" element={<AccountInstagram />} />
        </Route>
        <Route path="numeros" element={<Numbers />} />
        <Route path="bandeja/:id?" element={<Suspense fallback={<Splash />}><Inbox /></Suspense>} />
        <Route path="clientes/:id?" element={<Suspense fallback={<Splash />}><Customers /></Suspense>} />
        <Route path="reglas" element={<Suspense fallback={<Splash />}><Rules /></Suspense>} />
        <Route path="calidad" element={<Suspense fallback={<Splash />}><Quality /></Suspense>} />
        <Route path="agenda" element={<Suspense fallback={<Splash />}><Agenda /></Suspense>} />
        <Route path="soporte/:id?" element={<Suspense fallback={<Splash />}><Support /></Suspense>} />
        <Route path="embudos" element={<Suspense fallback={<Splash />}><Pipelines /></Suspense>} />
        <Route path="seguimientos" element={<Suspense fallback={<Splash />}><Followups /></Suspense>} />
        <Route path="campanas" element={<Suspense fallback={<Splash />}><Campaigns /></Suspense>} />
        <Route path="cotizaciones" element={<Suspense fallback={<Splash />}><QuotesOrders initialTab="quotes" /></Suspense>} />
        <Route path="pedidos" element={<Suspense fallback={<Splash />}><QuotesOrders initialTab="orders" /></Suspense>} />
        <Route path="instagram/comentarios" element={<Suspense fallback={<Splash />}><InstagramComments /></Suspense>} />
        <Route path="analiticas" element={<Suspense fallback={<Splash />}><Analytics /></Suspense>} />
        <Route path="historial/:id?" element={<Suspense fallback={<Splash />}><History /></Suspense>} />
        <Route path="agente" element={<AgentFrame />}>
          <Route index element={<AgentHub />} />
          <Route path="personalidad" element={<Suspense fallback={<Splash />}><AgentPage /></Suspense>} />
          <Route path="contenido" element={<Knowledge />} />
          <Route path="catalogo" element={<AgentCatalog />} />
          <Route path="catalogo/crear" element={<Suspense fallback={<Splash />}><CatalogChatBuilder /></Suspense>} />
          <Route path="catalogo/fuentes" element={<DataSources />} />
          <Route path="intenciones" element={<AgentIntents />} />
        </Route>
        <Route path="conocimiento" element={<Navigate to="/agente/contenido" replace />} />
        <Route path="equipo" element={<Team />} />
        <Route path="ajustes" element={<Settings />} />
        <Route path="consumo" element={<Usage />} />
        <Route
          path="admin"
          element={session.user.is_platform_admin ? <AdminFrame /> : <Navigate to="/" replace />}
        >
          <Route index element={<AdminTenants />} />
          <Route path="usuarios" element={<AdminUsers />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
