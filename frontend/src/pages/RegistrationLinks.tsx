/**
 * Enlaces de registro (pantalla de la plataforma): /admin/enlaces.
 *
 * Nosotros generamos un enlace por cliente y se lo damos. El enlace sirve una sola vez y
 * vence a los días que digamos. Solo lo ve el personal de Saint (is_platform_admin).
 */
import { useState } from "react";

import { adminApi } from "../api/admin";
import type { NewRegistrationLink, RegistrationLink, SubscriptionStatus } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, TextField } from "../components/Field";
import { useToast } from "../components/Toast";
import { dateTime, shortDate } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";

type LinkState = { tone: "success" | "warn" | "ice"; label: string };

function linkState(link: RegistrationLink): LinkState {
  if (link.used_at) return { tone: "success", label: "Usado" };
  if (new Date(link.expires_at) <= new Date()) return { tone: "warn", label: "Vencido" };
  return { tone: "ice", label: "Disponible" };
}

export function RegistrationLinks() {
  const toast = useToast();
  const links = useResource(adminApi.links);
  const [plan, setPlan] = useState("");
  const [initialStatus, setInitialStatus] = useState<SubscriptionStatus>("active");
  const [trialDays, setTrialDays] = useState("14");
  const [days, setDays] = useState("7");
  const [busy, setBusy] = useState(false);
  const [created, setCreated] = useState<NewRegistrationLink | null>(null);
  const [toRevoke, setToRevoke] = useState<RegistrationLink | null>(null);

  async function create() {
    setBusy(true);
    try {
      const link = await adminApi.create({
        plan: plan.trim() || null,
        initial_status: initialStatus,
        trial_days: initialStatus === "demo" ? Number(trialDays) || 14 : null,
        expires_in_days: Number(days) || 7,
      });
      setCreated(link);
      setPlan("");
      toast.success("Enlace creado");
      await links.reload();
    } catch (error) {
      toast.error(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Enlace copiado");
    } catch {
      toast.error("No se pudo copiar; selecciónalo y cópialo a mano.");
    }
  }

  async function revoke(link: RegistrationLink) {
    await adminApi.revoke(link.id);
    toast.success("Enlace anulado");
    await links.reload();
  }

  return (
    <main className="page">
      <div className="page-head">
        <h1>Enlaces de registro</h1>
        <p>Da un enlace a cada cliente para que cree su negocio. Sirve una sola vez.</p>
      </div>

      <section className="card">
        <div className="card-head">
          <h2>Crear un enlace</h2>
        </div>
        <div className="grid-2" style={{ alignItems: "start" }}>
          <SelectField
            label="Nace como"
            hint="Estado inicial que tendrá el negocio al registrarse."
            value={initialStatus}
            onChange={(e) => setInitialStatus(e.target.value as SubscriptionStatus)}
          >
            <option value="active">Activo por pago</option>
            <option value="demo">Demo extendida</option>
          </SelectField>
          <TextField
            label="Plan (opcional)"
            hint="Etiqueta del plan asignado (ej. Básico, Pro)."
            placeholder="pro, básico…"
            value={plan}
            maxLength={60}
            onChange={(e) => setPlan(e.target.value)}
          />
          {initialStatus === "demo" && (
            <TextField
              label="Duración de la Demo (días)"
              hint="Días de prueba que tendrá el negocio al registrarse."
              type="number"
              min={1}
              max={365}
              value={trialDays}
              onChange={(e) => setTrialDays(e.target.value)}
            />
          )}
          <TextField
            label="Vigencia del enlace (días)"
            hint="Plazo para abrir el enlace antes de que caduque."
            type="number"
            min={1}
            max={365}
            value={days}
            onChange={(e) => setDays(e.target.value)}
          />
        </div>
        <div className="row row-end">
          <Button icon="plus" onClick={() => void create()} busy={busy}>
            Crear enlace
          </Button>
        </div>

        {created && (
          <Alert kind="info" title="Enlace creado (se muestra una sola vez)">
            <span className="mono break">{created.link}</span>
            <div className="row row-end">
              <Button small icon="copy" onClick={() => void copy(created.link)}>
                Copiar
              </Button>
            </div>
          </Alert>
        )}
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Enlaces</h2>
        </div>
        {links.error && (
          <Alert kind="error" title="No pudimos cargar los enlaces">
            {links.error}{" "}
            <button type="button" className="link-button" onClick={() => void links.reload()}>
              Reintentar
            </button>
          </Alert>
        )}
        {links.loading ? (
          <div className="center-box">
            <Spinner label="Cargando los enlaces" size={28} />
          </div>
        ) : links.data && links.data.length ? (
          <div className="table-wrap">
            <table className="matrix">
              <thead>
                <tr>
                  <th>Plan</th>
                  <th>Creado</th>
                  <th>Vence</th>
                  <th>Estado</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {links.data.map((link) => {
                  const state = linkState(link);
                  const open = !link.used_at && new Date(link.expires_at) > new Date();
                  return (
                    <tr key={link.id}>
                      <td>{link.plan ?? "—"}</td>
                      <td>{shortDate(link.created_at)}</td>
                      <td>{dateTime(link.expires_at)}</td>
                      <td>
                        <StatusPill tone={state.tone}>{state.label}</StatusPill>
                        {link.used_tenant_name && (
                          <span className="muted"> · {link.used_tenant_name}</span>
                        )}
                      </td>
                      <td>
                        {open && (
                          <Button
                            small
                            variant="ghost"
                            icon="trash"
                            onClick={() => setToRevoke(link)}
                          >
                            Anular
                          </Button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState icon="link" title="Todavía no hay enlaces">
            Crea el primero para dárselo a un cliente.
          </EmptyState>
        )}
      </section>

      {toRevoke && (
        <ConfirmDialog
          title="Anular el enlace"
          confirmLabel="Anular"
          danger
          onClose={() => setToRevoke(null)}
          onConfirm={() => revoke(toRevoke)}
        >
          El enlace dejará de servir. Los enlaces ya usados no cambian.
        </ConfirmDialog>
      )}
    </main>
  );
}
