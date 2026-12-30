import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Logo } from "../components/Logo";
import "./public-catalog.css";

interface PublicCatalogItem {
  id: string;
  name: string;
  description: string | null;
  item_type: string;
  price: number | null;
  currency: string;
  category: string | null;
  in_stock: boolean;
}

interface PublicCatalogData {
  slug: string;
  business_name: string;
  business_type: string | null;
  description: string | null;
  business_phone: string | null;
  timezone: string;
  payment_methods: string[];
  delivery_methods: string[];
  categories: string[];
  items: PublicCatalogItem[];
}

function waLink(phone: string | null, businessName: string, item?: PublicCatalogItem): string | null {
  if (!phone) return null;
  const digits = phone.replace(/[^\d]/g, "");
  if (digits.length < 7) return null;
  const text = item
    ? `Hola ${businessName}, me interesa: ${item.name}${item.price !== null ? ` (${item.currency} ${item.price.toFixed(2)})` : ""}. ¿Está disponible?`
    : `Hola ${businessName}, vi su catálogo en línea y quisiera hacer una consulta.`;
  return `https://wa.me/${digits}?text=${encodeURIComponent(text)}`;
}

export function PublicCatalog() {
  const { slug = "" } = useParams();
  const [data, setData] = useState<PublicCatalogData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    fetch(`/public/catalog/${encodeURIComponent(slug)}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(res.status === 404 ? "Este catálogo no existe o no está activo." : "No pudimos cargar el catálogo.");
        return (await res.json()) as PublicCatalogData;
      })
      .then((payload) => {
        if (alive) setData(payload);
      })
      .catch((err: unknown) => {
        if (alive) setError(err instanceof Error ? err.message : "No pudimos cargar el catálogo.");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [slug]);

  const filtered = useMemo(() => {
    if (!data) return [];
    const q = search.trim().toLowerCase();
    return data.items.filter((item) => {
      if (category && item.category !== category) return false;
      if (!q) return true;
      return (
        item.name.toLowerCase().includes(q) ||
        (item.description ?? "").toLowerCase().includes(q) ||
        (item.category ?? "").toLowerCase().includes(q)
      );
    });
  }, [data, search, category]);

  const generalWa = data ? waLink(data.business_phone, data.business_name) : null;

  return (
    <div className="pubcat-root">
      <header className="pubcat-header">
        <div className="pubcat-container pubcat-header-inner">
          <div className="pubcat-brand">
            <span className="pubcat-badge-live">Catálogo oficial</span>
            <h1>{data ? data.business_name : "Catálogo"}</h1>
            {data?.business_type && <span className="pubcat-type">{data.business_type}</span>}
          </div>
          {generalWa && (
            <a href={generalWa} target="_blank" rel="noreferrer" className="pubcat-wa-btn">
              Escribir por WhatsApp
            </a>
          )}
        </div>
      </header>

      <main className="pubcat-container pubcat-main">
        {loading && <p className="pubcat-status">Cargando catálogo...</p>}
        {!loading && error && (
          <div className="pubcat-empty">
            <h2>Catálogo no disponible</h2>
            <p>{error}</p>
            <Link to="/" className="pubcat-link">
              Ir a Saint Agente IA
            </Link>
          </div>
        )}

        {!loading && data && (
          <>
            {(data.description || data.payment_methods.length > 0 || data.delivery_methods.length > 0) && (
              <section className="pubcat-info">
                {data.description && <p className="pubcat-desc">{data.description}</p>}
                <div className="pubcat-meta-pills">
                  {data.payment_methods.map((m) => (
                    <span key={`p-${m}`} className="pubcat-pill">
                      Pago: {m}
                    </span>
                  ))}
                  {data.delivery_methods.map((d) => (
                    <span key={`d-${d}`} className="pubcat-pill">
                      Entrega: {d}
                    </span>
                  ))}
                </div>
              </section>
            )}

            <section className="pubcat-controls" aria-label="Filtrar catálogo">
              <input
                type="search"
                placeholder="Buscar producto o servicio..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                aria-label="Buscar en el catálogo"
              />
              {data.categories.length > 0 && (
                <div className="pubcat-cats" role="tablist" aria-label="Categorías">
                  <button
                    type="button"
                    className={category === "" ? "pubcat-cat active" : "pubcat-cat"}
                    onClick={() => setCategory("")}
                  >
                    Todos ({data.items.length})
                  </button>
                  {data.categories.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      className={category === cat ? "pubcat-cat active" : "pubcat-cat"}
                      onClick={() => setCategory(cat)}
                    >
                      {cat}
                    </button>
                  ))}
                </div>
              )}
            </section>

            {filtered.length === 0 ? (
              <div className="pubcat-empty">
                <h2>Sin resultados</h2>
                <p>No encontramos productos o servicios con ese filtro.</p>
              </div>
            ) : (
              <section className="pubcat-grid" aria-label="Productos y servicios">
                {filtered.map((item) => {
                  const link = waLink(data.business_phone, data.business_name, item);
                  return (
                    <article key={item.id} className="pubcat-card">
                      <div className="pubcat-card-top">
                        {item.category && <span className="pubcat-card-cat">{item.category}</span>}
                        <span className={item.in_stock ? "pubcat-stock ok" : "pubcat-stock out"}>
                          {item.in_stock ? "Disponible" : "Sin stock"}
                        </span>
                      </div>
                      <h3>{item.name}</h3>
                      {item.description && <p className="pubcat-card-desc">{item.description}</p>}
                      <div className="pubcat-card-foot">
                        <strong className="pubcat-price">
                          {item.price !== null
                            ? `${item.currency} ${item.price.toLocaleString("es", {
                                minimumFractionDigits: 2,
                                maximumFractionDigits: 2,
                              })}`
                            : "Consultar precio"}
                        </strong>
                        {link && item.in_stock && (
                          <a href={link} target="_blank" rel="noreferrer" className="pubcat-ask-btn">
                            Pedir
                          </a>
                        )}
                      </div>
                    </article>
                  );
                })}
              </section>
            )}
          </>
        )}
      </main>

      <footer className="pubcat-footer">
        <div className="pubcat-container pubcat-footer-inner">
          <span>Catálogo impulsado por</span>
          <Link to="/" aria-label="Saint Agente IA">
            <Logo width={86} />
          </Link>
        </div>
      </footer>
    </div>
  );
}
