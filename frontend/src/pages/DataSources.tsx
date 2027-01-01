import { useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";

import { makeDataSourcesApi } from "../api/dataSources";
import { profileLink, useProfileApi, useProfileId } from "../api/profileScope";
import type { ConnectionStatus, DataSourceEngine, ExternalDataSource } from "../api/dataSources";
import { useRole } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import type { Tone } from "../components/Feedback";
import { TextField } from "../components/Field";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { timeAgo } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";

const ENGINE_LABEL: Record<DataSourceEngine, string> = {
  google_sheets: "Google Sheets",
  rest_api: "API REST",
  postgres: "PostgreSQL",
  mysql: "MySQL",
  sqlserver: "SQL Server",
};

const STATUS_META: Record<ConnectionStatus, { tone: Tone; label: string }> = {
  ok: { tone: "success", label: "Conectada" },
  error: { tone: "danger", label: "Con error" },
  pending: { tone: "muted", label: "Sin sincronizar" },
};

const SUPPORT_WA_URL =
  "https://wa.me/584124053593?text=" +
  encodeURIComponent("Hola, necesito ayuda para conectar una base de datos SQL (PostgreSQL/MySQL/SQL Server) a Sainti.");

export function DataSources() {
  const profileId = useProfileId();
  const dataSourcesApi = useProfileApi(makeDataSourcesApi);
  const { canEdit } = useRole();
  const toast = useToast();
  const list = useResource(dataSourcesApi.list);

  const [modalOpen, setModalOpen] = useState(false);
  const [engine, setEngine] = useState<"google_sheets" | "rest_api">("google_sheets");
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [authHeader, setAuthHeader] = useState("");
  const [authValue, setAuthValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [syncingId, setSyncingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const sources = list.data ?? [];
  const canSubmit = name.trim().length > 0 && url.trim().length > 0 && !saving;

  function resetForm() {
    setEngine("google_sheets");
    setName("");
    setUrl("");
    setAuthHeader("");
    setAuthValue("");
    setFormError(null);
  }

  function openModal() {
    resetForm();
    setModalOpen(true);
  }

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    setSaving(true);
    setFormError(null);
    try {
      await dataSourcesApi.create({
        name: name.trim(),
        engine,
        url: url.trim(),
        ...(engine === "rest_api" && authHeader.trim() ? { auth_header: authHeader.trim() } : {}),
        ...(engine === "rest_api" && authValue.trim() ? { auth_value: authValue.trim() } : {}),
      });
      toast.success("Fuente conectada. Pulsa «Sincronizar ahora» para importar tus productos.");
      setModalOpen(false);
      resetForm();
      void list.reload();
    } catch (e) {
      setFormError(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  async function handleSync(source: ExternalDataSource) {
    setSyncingId(source.id);
    try {
      const res = await dataSourcesApi.sync(source.id);
      if (res.status === "error") {
        toast.error(res.last_error ?? "No se pudo sincronizar la fuente.");
      } else {
        toast.success(
          `Sincronización lista: ${res.synced_count} productos (${res.created_count} nuevos, ${res.updated_count} actualizados)`,
        );
      }
      void list.reload();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setSyncingId(null);
    }
  }

  async function handleDelete(source: ExternalDataSource) {
    setDeletingId(source.id);
    try {
      await dataSourcesApi.remove(source.id);
      toast.success("Fuente eliminada");
      void list.reload();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <main className="page">
      <div style={{ marginBottom: 12 }}>
        <Link to={profileLink("/agente/catalogo", profileId)} className="link-button back-link">
          ← Catálogo
        </Link>
      </div>

      <div className="page-head page-head-row">
        <div>
          <h1>Base de datos del cliente</h1>
          <p>
            Conecta un Google Sheets o una API REST para sincronizar tus productos y precios directamente al catálogo
            del agente.
          </p>
        </div>
        {canEdit && (
          <Button icon="plus" onClick={openModal} disabled={list.loading}>
            Conectar fuente
          </Button>
        )}
      </div>

      <Alert kind="info" title="Columnas recomendadas">
        Tu hoja de Google Sheets o respuesta JSON debe incluir al menos la columna <strong>nombre</strong> (o{" "}
        <strong>producto</strong>), y opcionalmente <strong>precio</strong>, <strong>moneda</strong>,{" "}
        <strong>categoria</strong>, <strong>descripcion</strong>, <strong>stock</strong>, <strong>sku</strong> y{" "}
        <strong>disponible</strong>.
      </Alert>

      {!canEdit && !list.loading && (
        <Alert kind="info" title="Solo lectura">
          Conectar, sincronizar y eliminar fuentes de datos lo hace el dueño o un administrador.
        </Alert>
      )}

      {list.error && (
        <Alert kind="error" title="No pudimos cargar tus fuentes de datos">
          {list.error}{" "}
          <button type="button" className="link-button" onClick={() => void list.reload()}>
            Reintentar
          </button>
        </Alert>
      )}

      {list.loading ? (
        <div className="center-box">
          <Spinner label="Cargando fuentes de datos" size={28} />
        </div>
      ) : sources.length === 0 && !list.error ? (
        <section className="card">
          <EmptyState
            icon="database"
            title="Todavía no conectas una fuente"
            action={
              canEdit ? (
                <Button icon="plus" onClick={openModal}>
                  Conectar fuente
                </Button>
              ) : undefined
            }
          >
            Conecta una hoja pública de Google Sheets o un endpoint JSON de tu sistema para mantener el catálogo
            actualizado con un clic.
          </EmptyState>
        </section>
      ) : (
        sources.length > 0 && (
          <section className="card" aria-label="Fuentes conectadas">
            <div className="card-head">
              <h2>Fuentes conectadas ({sources.length})</h2>
            </div>
            <ul className="docs">
              {sources.map((source) => {
                const status = STATUS_META[source.status] ?? STATUS_META.pending;
                const isSelfServe = source.engine === "google_sheets" || source.engine === "rest_api";
                return (
                  <li key={source.id} className="doc">
                    <div className="doc-main">
                      <div className="doc-title">
                        <strong>{source.name}</strong>
                        <span className="pill pill-ice">{ENGINE_LABEL[source.engine] ?? source.engine}</span>
                        <StatusPill tone={status.tone} dot>
                          {status.label}
                        </StatusPill>
                      </div>
                      <small style={{ wordBreak: "break-all" }}>
                        {source.url || "URL protegida"}
                        {source.last_checked_at ? ` · Última sincronización: ${timeAgo(source.last_checked_at)}` : ""}
                      </small>
                      {source.last_error && (
                        <Alert kind="error" title="Error en la última sincronización">
                          {source.last_error}
                        </Alert>
                      )}
                    </div>
                    {canEdit && (
                      <div className="doc-actions">
                        {isSelfServe && (
                          <Button
                            small
                            icon="refresh"
                            onClick={() => void handleSync(source)}
                            busy={syncingId === source.id}
                            disabled={deletingId === source.id}
                          >
                            Sincronizar ahora
                          </Button>
                        )}
                        <Button
                          small
                          variant="danger"
                          icon="trash"
                          onClick={() => void handleDelete(source)}
                          busy={deletingId === source.id}
                          disabled={syncingId === source.id}
                        >
                          Eliminar
                        </Button>
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        )
      )}

      <p className="muted" style={{ fontSize: "0.86rem", marginTop: 12 }}>
        <Icon name="database" size={14} /> ¿Usas <strong>PostgreSQL, MySQL o SQL Server</strong>?{" "}
        <a href={SUPPORT_WA_URL} target="_blank" rel="noreferrer" className="link-button">
          Solicita conexión directa asistida por WhatsApp
        </a>
        .
      </p>

      {modalOpen && (
        <Modal
          title="Conectar base de datos"
          wide
          dismissable={!saving}
          onClose={() => {
            if (!saving) setModalOpen(false);
          }}
          footer={
            <>
              <Button variant="secondary" onClick={() => setModalOpen(false)} disabled={saving}>
                Cancelar
              </Button>
              <Button type="submit" form="conectar-fuente" busy={saving} disabled={!canSubmit}>
                Conectar
              </Button>
            </>
          }
        >
          <form id="conectar-fuente" className="stack" onSubmit={(e) => void handleCreate(e)}>
            {formError && (
              <Alert kind="error" title="No pudimos guardar la fuente">
                {formError}
              </Alert>
            )}

            <div className="row" role="group" aria-label="Tipo de fuente">
              <Button
                small
                variant={engine === "google_sheets" ? "primary" : "secondary"}
                onClick={() => setEngine("google_sheets")}
              >
                Google Sheets
              </Button>
              <Button
                small
                variant={engine === "rest_api" ? "primary" : "secondary"}
                onClick={() => setEngine("rest_api")}
              >
                API REST
              </Button>
            </div>

            <TextField
              label="Nombre de la fuente"
              placeholder="Ej: Inventario principal"
              value={name}
              onChange={(e) => setName(e.target.value)}
              data-autofocus
            />

            <TextField
              label={engine === "google_sheets" ? "Enlace de Google Sheets" : "URL de la API REST"}
              type="url"
              placeholder={
                engine === "google_sheets"
                  ? "https://docs.google.com/spreadsheets/d/..."
                  : "https://api.tunegocio.com/productos"
              }
              hint={
                engine === "google_sheets"
                  ? "Asegúrate de que la hoja tenga acceso de lectura con el enlace (Cualquier persona con el enlace)."
                  : "Debe devolver un arreglo JSON o un objeto con clave items, products, productos, data o results."
              }
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />

            {engine === "rest_api" && (
              <>
                <TextField
                  label="Cabecera de autenticación (opcional)"
                  placeholder="Authorization"
                  value={authHeader}
                  onChange={(e) => setAuthHeader(e.target.value)}
                />
                <TextField
                  label="Token / API Key (opcional)"
                  type="password"
                  placeholder="Bearer ..."
                  value={authValue}
                  onChange={(e) => setAuthValue(e.target.value)}
                />
              </>
            )}
          </form>
        </Modal>
      )}
    </main>
  );
}
