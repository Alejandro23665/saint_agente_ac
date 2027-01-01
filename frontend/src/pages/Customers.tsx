import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { crmApi, CRM_ORIGIN, SALES_STATUS } from "../api/crm";
import { initials, useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { CustomerForm } from "../components/CustomerForm";
import { CustomerProfile } from "../components/CustomerProfile";
import { CustomerSettings } from "../components/CustomerSettings";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextField } from "../components/Field";
import { Icon } from "../components/Icon";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { Modal } from "../components/Modal";
import { useDashboard } from "../layout/dashboard";
import { phone, timeAgo } from "../lib/format";
import { useResource } from "../lib/useResource";
import "./customers.css";

export function Customers() {
  const { id } = useParams();
  if (id) return (
    <main className="page crm-page">
      <Link className="crm-back" to="/clientes"><Icon name="arrowLeft" size={16} /> Volver a clientes</Link>
      <nav className="row customer-actions" aria-label="Ventas del cliente">
        <Link className="btn btn-secondary btn-small" to={"/cotizaciones?cliente=" + encodeURIComponent(id)}>Ver cotizaciones</Link>
        <Link className="btn btn-secondary btn-small" to={"/pedidos?cliente=" + encodeURIComponent(id)}>Ver pedidos</Link>
      </nav>
      <section className="card crm-profile-card"><CustomerProfile key={id} id={id} /></section>
    </main>
  );
  return <CustomerList />;
}

function CustomerList() {
  const { canEdit } = useRole();
  const { members } = useDashboard();
  const navigate = useNavigate();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [modal, setModal] = useState<"new" | "settings" | null>(null);
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState({ status: "", origin: "", owner: "", tag: "" });
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const after = cursors[cursors.length - 1];
  const tags = useResource(crmApi.tags);
  const list = useResource(() => crmApi.list({ ...filters, q, after }), [filters, q, after]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQ(search.trim());
      setCursors([null]);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  function filter(key: keyof typeof filters, value: string) {
    setFilters((current) => ({ ...current, [key]: value }));
    setCursors([null]);
  }

  const selected = list.data?.items.find((customer) => customer.id === selectedId);
  const selectedName = selected?.name || selected?.phone || "Cliente sin nombre";
  const hasFilters = !!q || Object.values(filters).some(Boolean);
  const isEmpty = !list.loading && !list.error && list.data?.items.length === 0;
  function clearFilters() {
    setSearch("");
    setQ("");
    setFilters({ status: "", origin: "", owner: "", tag: "" });
    setCursors([null]);
  }

  return (
    <main className="page crm-page">
      <header className="page-head crm-page-head">
        <div><h1>Clientes</h1><p>Fichas, conversaciones y seguimiento comercial.</p></div>
        <div className="crm-form-actions">
          {canEdit && <Button variant="secondary" icon="settings" onClick={() => setModal("settings")}>Etiquetas y campos</Button>}
          <Button icon="plus" onClick={() => setModal("new")}>Nuevo cliente</Button>
        </div>
      </header>
      <ContextSplit context={selected ? (
        <SalesContextPanel key={selected.id} title={selectedName} icon="user" onClose={() => setSelectedId(null)} focusOnOpen>
          <div className="sales-context-value"><StatusPill tone={selected.status === "customer" ? "success" : "muted"}>{SALES_STATUS[selected.status]}</StatusPill></div>
          <dl className="sales-context-facts">
            <div><dt>Origen</dt><dd>{CRM_ORIGIN[selected.origin]}</dd></div>
            {selected.company && <div><dt>Empresa</dt><dd>{selected.company}</dd></div>}
            {selected.phone && <div><dt>Teléfono</dt><dd>{phone(selected.phone)}</dd></div>}
            {selected.email && <div><dt>Correo</dt><dd>{selected.email}</dd></div>}
          </dl>
          <div className="sales-context-actions">
            <Link className="btn btn-primary" to={`/clientes/${selected.id}`}>Abrir ficha</Link>
            <Link className="btn btn-secondary" to={`/pedidos?cliente=${encodeURIComponent(selected.id)}`}>Ver pedidos</Link>
          </div>
        </SalesContextPanel>
      ) : isEmpty && !hasFilters && (
        <SalesContextPanel title="Tu primer cliente" icon="team">
          <p>Crea una ficha para reunir sus datos, conversaciones y ventas.</p>
          <Button variant="secondary" onClick={() => setModal("new")}>Nuevo cliente</Button>
        </SalesContextPanel>
      )}>
      <section className="card crm-list-card">
        <div className="crm-filters">
          <TextField label="Buscar clientes" type="search" value={search} maxLength={100}
            placeholder="Nombre, teléfono, correo o empresa" onChange={(event) => setSearch(event.target.value)} />
          <SelectField label="Estado comercial" value={filters.status} onChange={(e) => filter("status", e.target.value)}>
            <option value="">Todos</option>
            {Object.entries(SALES_STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </SelectField>
          <SelectField label="Origen" value={filters.origin} onChange={(e) => filter("origin", e.target.value)}>
            <option value="">Todos</option>
            {Object.entries(CRM_ORIGIN).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </SelectField>
          <SelectField label="Responsable" value={filters.owner} onChange={(e) => filter("owner", e.target.value)}>
            <option value="">Todos</option>
            {(members ?? []).map((member) => <option key={member.user_id} value={member.user_id}>{member.full_name}</option>)}
          </SelectField>
          <SelectField label="Etiqueta" value={filters.tag} onChange={(e) => filter("tag", e.target.value)}>
            <option value="">Todas</option>
            {tags.data?.map((tag) => <option key={tag.id} value={tag.id}>{tag.name}</option>)}
          </SelectField>
        </div>
        {list.loading && <Spinner label="Cargando clientes" />}
        {list.error && <Alert kind="error" title="No pudimos cargar los clientes">{list.error}</Alert>}
        {isEmpty && <EmptyState icon="team" title={hasFilters ? "No hay coincidencias" : "Todavía no hay clientes"}
          action={hasFilters ? <Button variant="secondary" onClick={clearFilters}>Limpiar filtros</Button> : undefined} />}
        {!!list.data?.items.length && <ul className="crm-list" aria-label="Clientes">
          {list.data.items.map((customer) => {
            const name = customer.name || customer.phone || "Cliente sin nombre";
            const owner = members?.find((member) => member.user_id === customer.owner_user_id);
            return (
              <li key={customer.id}>
                <button type="button" aria-expanded={selected?.id === customer.id} onClick={() => setSelectedId(customer.id)} className="crm-client-row">
                  <span className="avatar" aria-hidden="true">{initials(name)}</span>
                  <span className="crm-client-main">
                    <strong>{name}</strong>
                    <small>{[customer.company, phone(customer.phone), customer.email].filter(Boolean).join(" · ") || "Sin datos de contacto"}</small>
                  </span>
                  <span className="crm-client-origin">{CRM_ORIGIN[customer.origin]}<small>{owner?.full_name ?? "Sin responsable"}</small></span>
                  <StatusPill tone={customer.status === "customer" ? "success" : "muted"}>{SALES_STATUS[customer.status]}</StatusPill>
                  <small className="crm-client-time">{timeAgo(customer.last_seen_at) || "Sin contacto"}</small>
                  <Icon name="chevronRight" size={16} />
                </button>
              </li>
            );
          })}
        </ul>}
        {(cursors.length > 1 || list.data?.after) && <div className="crm-form-actions">
          <Button small variant="secondary" disabled={cursors.length <= 1} onClick={() => setCursors((current) => current.slice(0, -1))}>Anterior</Button>
          <Button small variant="secondary" disabled={list.loading || !list.data?.after} onClick={() => {
            const cursor = list.data?.after;
            if (cursor) setCursors((current) => [...current, cursor]);
          }}>Siguiente</Button>
        </div>}
      </section>
      </ContextSplit>
      {modal === "new" && (
        <Modal title="Nuevo cliente" wide onClose={() => setModal(null)}>
          <CustomerForm cancel={() => setModal(null)} saved={(customer) => navigate(`/clientes/${customer.id}`)} />
        </Modal>
      )}
      {modal === "settings" && (
        <Modal title="Etiquetas y campos" wide onClose={() => setModal(null)}>
          <CustomerSettings onChange={() => void tags.reload()} />
        </Modal>
      )}
    </main>
  );
}
