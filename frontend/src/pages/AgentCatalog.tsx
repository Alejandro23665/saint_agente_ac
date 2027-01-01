import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { makeCatalogApi, type CatalogItem, type CatalogItemIn } from "../api/catalog";
import { profileLink, useProfileApi, useProfileId } from "../api/profileScope";
import { useAuth, useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { StatusPill } from "../components/Feedback";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { SalesContextPanel } from "../components/SalesContextPanel";
import { errorText, useResource } from "../lib/useResource";
import "./sales-workspace.css";

function priceLabel(item: CatalogItem) {
  if (item.price == null) return "Por consultar";
  return `${item.currency} ${item.price.toLocaleString("es", { maximumFractionDigits: 2 })}`;
}

function CatalogStatus({ item }: { item: CatalogItem }) {
  if (!item.is_active) return <StatusPill tone="muted">Inactivo</StatusPill>;
  if (item.stock === 0) return <StatusPill tone="warn">Agotado</StatusPill>;
  return <StatusPill tone="success">Disponible</StatusPill>;
}

function ItemEditor({ item, save, onClose }: {
  item: CatalogItem | null;
  save: (data: CatalogItemIn) => Promise<void>;
  onClose: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    const value = (key: string) => String(fields.get(key) ?? "").trim();
    setBusy(true);
    setError("");
    try {
      await save({
        name: value("name"),
        item_type: value("type") === "service" ? "service" : "product",
        price: value("price") ? Number(value("price")) : null,
        currency: value("currency").toUpperCase(),
        stock: value("stock") ? Number(value("stock")) : null,
        sku: value("sku") || null,
        category: value("category") || null,
        description: value("description") || null,
        is_active: fields.has("active"),
      });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Modal title={item ? "Editar producto o servicio" : "Añadir producto o servicio"} onClose={onClose} dismissable={!busy}>
      <form className="catalog-item-form" onSubmit={submit}>
        {error && <Alert kind="error" title="No se pudo guardar">{error}</Alert>}
        <label>Nombre<input name="name" required maxLength={200} defaultValue={item?.name} /></label>
        <div className="catalog-form-grid">
          <label>Tipo<select name="type" defaultValue={item?.item_type ?? "product"}>
            <option value="product">Producto</option><option value="service">Servicio</option>
          </select></label>
          <label>Categoría<input name="category" maxLength={100} defaultValue={item?.category ?? ""} /></label>
          <label>Precio<input name="price" type="number" min="0" step="0.01" defaultValue={item?.price ?? ""} /></label>
          <label>Moneda<input name="currency" required pattern="[A-Za-z]{3}" maxLength={3} defaultValue={item?.currency ?? "USD"} /></label>
          <label>Existencias<input name="stock" type="number" min="0" step="1" defaultValue={item?.stock ?? ""} /></label>
          <label>SKU<input name="sku" maxLength={100} defaultValue={item?.sku ?? ""} /></label>
        </div>
        <label>Descripción<textarea name="description" rows={3} maxLength={2000} defaultValue={item?.description ?? ""} /></label>
        <label className="catalog-checkbox"><input name="active" type="checkbox" defaultChecked={item?.is_active ?? true} /> Disponible en el catálogo</label>
        <div className="sales-actions">
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancelar</Button>
          <Button type="submit" busy={busy}>Guardar</Button>
        </div>
      </form>
    </Modal>
  );
}

export function AgentCatalog() {
  const { session } = useAuth();
  const { canEdit } = useRole();
  const profileId = useProfileId();
  const api = useProfileApi(makeCatalogApi);
  const items = useResource(api.list);
  const [editor, setEditor] = useState<CatalogItem | null | undefined>();
  const [selection, setSelection] = useState<string | null>();
  const [showSetup, setShowSetup] = useState(true);
  const selectionTrigger = useRef<HTMLButtonElement | null>(null);
  const [search, setSearch] = useState("");
  const [copied, setCopied] = useState("");
  const slug = session?.active_tenant?.slug;
  const publicPath = slug ? `/c/${slug}` : null;
  const query = search.trim().toLocaleLowerCase();
  const visible = items.data?.filter((item) =>
    [item.name, item.sku, item.category].some((value) => value?.toLocaleLowerCase().includes(query)),
  ) ?? [];
  const selected = selection === undefined
    ? visible[0]
    : items.data?.find((item) => item.id === selection);
  const isEmpty = !items.loading && !items.error && items.data?.length === 0;
  const guide = isEmpty && showSetup;

  function closeSelection() {
    setSelection(null);
    selectionTrigger.current?.focus();
  }

  async function copyLink() {
    if (!publicPath) return;
    try {
      await navigator.clipboard.writeText(new URL(publicPath, window.location.origin).href);
      setCopied("Enlace copiado");
    } catch {
      setCopied("No se pudo copiar el enlace");
    }
  }

  return (
    <main className="page sales-workspace catalog-workspace">
      <header className="sales-heading">
        <div>
          <h1>Catálogo</h1>
          <p>Gestiona los productos y servicios que consulta este agente.</p>
        </div>
        {canEdit && <Button icon="plus" onClick={() => setEditor(null)}>Añadir producto o servicio</Button>}
      </header>
      {(canEdit || publicPath) && <div className="catalog-tools">
        {canEdit && <details>
          <summary><Icon name="upload" size={17} /> Importar o conectar</summary>
          <div className="catalog-tool-content">
            <Link to={profileLink("/agente/catalogo/crear", profileId)}>Cargar varios con el asistente</Link>
            <Link to={profileLink("/agente/contenido", profileId)}>Subir un PDF como conocimiento</Link>
            <Link to={profileLink("/agente/catalogo/fuentes", profileId)}>Conectar una fuente externa</Link>
          </div>
        </details>}
        {publicPath && <details>
          <summary><Icon name="globe" size={17} /> Catálogo público</summary>
          <div className="catalog-tool-content">
            <p>Muestra los productos del último agente activado.</p>
            <div className="sales-actions">
              <a href={publicPath} target="_blank" rel="noreferrer" className="btn btn-secondary btn-small">Abrir catálogo público</a>
              <Button variant="secondary" small onClick={() => void copyLink()}>Copiar enlace</Button>
            </div>
            <small role="status">{copied}</small>
          </div>
        </details>}
      </div>}
      <div className={`sales-split${selected || guide ? " has-context" : ""}`}>
        <section className="catalog-inventory" aria-labelledby="catalog-inventory-title">
          <header className="catalog-inventory-head">
            <h2 id="catalog-inventory-title">Productos y servicios{items.data ? ` · ${items.data.length}` : ""}</h2>
            {!!items.data?.length && (
              <label className="catalog-search">
                <Icon name="search" size={16} />
                <input aria-label="Buscar productos y servicios" placeholder="Buscar por nombre, SKU o categoría"
                  value={search} onChange={(event) => setSearch(event.target.value)} />
              </label>
            )}
          </header>
          {items.loading && <p className="sales-empty" role="status">Cargando catálogo…</p>}
          {items.error && <Alert kind="error" title="No se pudo cargar el catálogo">
            {items.error} <Button small variant="secondary" onClick={() => void items.reload()}>Reintentar</Button>
          </Alert>}
          {isEmpty && (
            <div className="sales-empty">
              <span className="sales-empty-icon"><Icon name="package" size={24} /></span>
              <div><h3>Añade lo que vendes</h3><p>Los productos y servicios que agregues aparecerán aquí.</p></div>
            </div>
          )}
          {!!items.data?.length && !visible.length && (
            <div className="sales-empty">
              <p>No encontramos resultados para «{search}».</p>
              <Button variant="secondary" onClick={() => setSearch("")}>Limpiar búsqueda</Button>
            </div>
          )}
          {!!visible.length && (
            <div className="catalog-table-scroll" tabIndex={0} role="region" aria-label="Inventario del agente">
              <table className="catalog-table">
                <thead><tr><th scope="col">Producto o servicio</th><th scope="col">Precio</th><th scope="col">Existencias</th><th scope="col">Estado</th></tr></thead>
                <tbody>{visible.map((item) => (
                  <tr key={item.id} data-selected={selected?.id === item.id || undefined}>
                    <th scope="row">
                      <button type="button" className="catalog-row-select" aria-expanded={selected?.id === item.id}
                        onClick={(event) => {
                          selectionTrigger.current = event.currentTarget;
                          setSelection(item.id);
                        }}>
                        <span className="catalog-row-icon"><Icon name={item.item_type === "service" ? "briefcase" : "package"} size={17} /></span>
                        <span>
                          <strong>{item.name}</strong>
                          <small>{[item.item_type === "service" ? "Servicio" : "Producto", item.category, item.sku].filter(Boolean).join(" · ")}</small>
                        </span>
                      </button>
                    </th>
                    <td>{priceLabel(item)}</td>
                    <td>{item.stock ?? "Sin control"}</td>
                    <td><CatalogStatus item={item} /></td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </section>
        {selected && (
          <SalesContextPanel key={selected.id} title={selected.name}
            icon={selected.item_type === "service" ? "briefcase" : "package"}
            focusOnOpen={selection === selected.id} onClose={closeSelection}>
            <div className="sales-context-value"><strong>{priceLabel(selected)}</strong><CatalogStatus item={selected} /></div>
            {selected.description && <p>{selected.description}</p>}
            <dl className="sales-context-facts">
              <div><dt>Tipo</dt><dd>{selected.item_type === "service" ? "Servicio" : "Producto"}</dd></div>
              <div><dt>Existencias</dt><dd>{selected.stock ?? "Sin control"}</dd></div>
              {selected.category && <div><dt>Categoría</dt><dd>{selected.category}</dd></div>}
              {selected.sku && <div><dt>SKU</dt><dd>{selected.sku}</dd></div>}
            </dl>
            <div className="sales-context-actions">
              {canEdit && <Button icon="edit" onClick={() => setEditor(selected)}>Editar</Button>}
              {publicPath && <a href={publicPath} target="_blank" rel="noreferrer" className="btn btn-secondary">Ver catálogo público</a>}
            </div>
          </SalesContextPanel>
        )}
        {guide && (
          <SalesContextPanel title="Prepara el catálogo" icon="book" onClose={() => setShowSetup(false)}>
            <p>Empieza con un producto o servicio. Incluye el precio y la disponibilidad para que el agente pueda responder sobre él.</p>
            {canEdit && (
              <Link className="link-button" to={profileLink("/agente/catalogo/crear", profileId)}>
                Cargar varios con el asistente
              </Link>
            )}
          </SalesContextPanel>
        )}
      </div>
      {editor !== undefined && <ItemEditor item={editor} onClose={() => setEditor(undefined)} save={async (data) => {
        if (editor) await api.update(editor.id, data);
        else {
          const created = await api.create(data);
          setSelection(created.id);
        }
        setEditor(undefined);
        await items.reload();
      }} />}
    </main>
  );
}
