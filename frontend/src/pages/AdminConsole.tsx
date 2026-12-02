/**
 * Panel Superadmin de Saint: /admin (negocios y pagos) y /admin/usuarios.
 *
 * Solo accesible para cuentas con is_platform_admin = true. Permite administrar todos los
 * negocios de la plataforma, distinguir clientes activos por pago, en Demo o suspendidos
 * por falta de pago, y dar soporte (restablecer contraseñas).
 */
import { useMemo, useState } from "react";
import { Link, NavLink, Outlet } from "react-router-dom";

import { adminApi } from "../api/admin";
import type {
  AdminTenant,
  AdminUser,
  EffectiveSubscriptionStatus,
  ResetPasswordResult,
  SubscriptionStatus,
} from "../api/types";
import { useAuth } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { EmptyState, Spinner, StatusPill } from "../components/Feedback";
import { SelectField, Switch, TextArea, TextField } from "../components/Field";
import { Icon } from "../components/Icon";
import { Logo } from "../components/Logo";
import { Modal } from "../components/Modal";
import { useToast } from "../components/Toast";
import { dateTime, shortDate } from "../lib/format";
import { errorText, useResource } from "../lib/useResource";

type FilterKind = "all" | "active" | "demo" | "inactive" | "blocked";

const STATUS_BADGE: Record<
  EffectiveSubscriptionStatus,
  { tone: "success" | "ice" | "warn" | "danger" | "muted"; label: string }
> = {
  active: { tone: "success", label: "Activo por pago" },
  demo: { tone: "ice", label: "En Demo" },
  demo_expired: { tone: "warn", label: "Demo vencida" },
  demo_limit_reached: { tone: "warn", label: "Tope Demo alcanzado" },
  past_due: { tone: "warn", label: "Pago vencido" },
  suspended: { tone: "danger", label: "Suspendido (impago)" },
  blocked: { tone: "muted", label: "Bloqueado" },
};

function toDateInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toISOString().slice(0, 10);
}

function fromDateInput(value: string): string | null {
  if (!value.trim()) return null;
  return new Date(`${value}T23:59:59Z`).toISOString();
}

function addDaysInput(days: number): string {
  const target = new Date(Date.now() + days * 86_400_000);
  return target.toISOString().slice(0, 10);
}

function isInactiveStatus(status: EffectiveSubscriptionStatus): boolean {
  return (
    status === "demo_expired" ||
    status === "demo_limit_reached" ||
    status === "past_due" ||
    status === "suspended"
  );
}

/** Marco del Panel Superadmin. Funciona con o sin negocio propio (standalone para staff). */
export function AdminFrame({ standalone = false }: { standalone?: boolean }) {
  const { session, logout } = useAuth();
  const nav = (
    <div className="account-back subnav-bar">
      <div className="row">
        <Icon name="shield" size={18} />
        <strong>Panel Superadmin</strong>
      </div>
      <nav className="subnav-pills" aria-label="Secciones de Superadmin">
        <NavLink to="/admin" end className={({ isActive }) => (isActive ? "subnav-pill active" : "subnav-pill")}>
          <Icon name="building" size={15} />
          Negocios y pagos
        </NavLink>
        <NavLink to="/admin/usuarios" className={({ isActive }) => (isActive ? "subnav-pill active" : "subnav-pill")}>
          <Icon name="team" size={15} />
          Usuarios
        </NavLink>
        <NavLink to="/admin/enlaces" className={({ isActive }) => (isActive ? "subnav-pill active" : "subnav-pill")}>
          <Icon name="link" size={15} />
          Enlaces VIP
        </NavLink>
      </nav>
    </div>
  );

  if (!standalone) {
    return (
      <>
        {nav}
        <Outlet />
      </>
    );
  }

  return (
    <div className="setup">
      <header className="setup-top">
        <Logo width={112} />
        <div className="setup-top-right">
          {session?.tenants.length ? (
            <Link to="/" className="btn btn-secondary btn-small">
              Ir al panel
            </Link>
          ) : null}
          {session?.user.email && <span className="setup-email">{session.user.email}</span>}
          <button type="button" className="setup-exit" onClick={() => void logout()}>
            <Icon name="logout" size={18} /> Cerrar sesión
          </button>
        </div>
      </header>
      {nav}
      <Outlet />
    </div>
  );
}

function ManageTenantModal({
  tenant,
  onClose,
  onSaved,
}: {
  tenant: AdminTenant;
  onClose: () => void;
  onSaved: (updated: AdminTenant) => void;
}) {
  const toast = useToast();
  const [status, setStatus] = useState<SubscriptionStatus>(tenant.subscription_status);
  const [plan, setPlan] = useState(tenant.plan ?? "");
  const [trialEnd, setTrialEnd] = useState(toDateInput(tenant.trial_ends_at));
  const [paidUntil, setPaidUntil] = useState(toDateInput(tenant.paid_until));
  const [demoLimit, setDemoLimit] = useState(String(tenant.demo_ai_limit));
  const [isActive, setIsActive] = useState(tenant.is_active);
  const [notes, setNotes] = useState(tenant.admin_notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function quickPaid() {
    setStatus("active");
    setIsActive(true);
    if (!plan.trim()) setPlan("Pro");
    setPaidUntil(addDaysInput(30));
  }

  function quickDemo(days: number) {
    setStatus("demo");
    setIsActive(true);
    setTrialEnd(addDaysInput(days));
  }

  function quickSuspend() {
    setStatus("suspended");
    setIsActive(true);
  }

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const updated = await adminApi.updateTenant(tenant.id, {
        subscription_status: status,
        plan: plan.trim() || null,
        trial_ends_at: fromDateInput(trialEnd),
        paid_until: fromDateInput(paidUntil),
        demo_ai_limit: Math.max(0, Number(demoLimit) || 0),
        is_active: isActive,
        admin_notes: notes.trim() || null,
      });
      toast.success(`Actualizado ${updated.name}`);
      onSaved(updated);
      onClose();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      title={`Gestionar: ${tenant.name}`}
      wide
      dismissable={!busy}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancelar
          </Button>
          <Button onClick={() => void save()} busy={busy}>
            Guardar cambios
          </Button>
        </>
      }
    >
      <div className="stack">
        {error && (
          <Alert kind="error" title="No se pudo guardar">
            {error}
          </Alert>
        )}

        <div className="row">
          <Button small variant="secondary" icon="check" onClick={quickPaid} disabled={busy}>
            Activar pago (+30 días)
          </Button>
          <Button small variant="secondary" icon="clock" onClick={() => quickDemo(7)} disabled={busy}>
            Extender Demo (+7 días)
          </Button>
          <Button small variant="ghost" className="danger-text" onClick={quickSuspend} disabled={busy}>
            Suspender por impago
          </Button>
        </div>

        <div className="grid-2">
          <SelectField
            label="Estado comercial"
            value={status}
            onChange={(e) => setStatus(e.target.value as SubscriptionStatus)}
          >
            <option value="active">Activo por pago</option>
            <option value="demo">En Demo (prueba gratis)</option>
            <option value="suspended">Suspendido (falta de pago)</option>
          </SelectField>

          <TextField
            label="Plan"
            placeholder="Básico, Pro, Empresa…"
            value={plan}
            maxLength={60}
            onChange={(e) => setPlan(e.target.value)}
          />
        </div>

        <div className="grid-2">
          <TextField
            label="Fin de la Demo"
            type="date"
            value={trialEnd}
            hint="Si está en Demo, al llegar esta fecha el agente IA se pausa."
            onChange={(e) => setTrialEnd(e.target.value)}
          />
          <TextField
            label="Pagado hasta (opcional)"
            type="date"
            value={paidUntil}
            hint="Vacío = sin vencimiento automático."
            onChange={(e) => setPaidUntil(e.target.value)}
          />
        </div>

        <TextField
          label="Tope de respuestas IA en Demo"
          type="number"
          min={0}
          max={100000}
          value={demoLimit}
          hint={`Respuestas IA consumidas hasta hoy: ${tenant.ai_replies_total.toLocaleString("es")}.`}
          onChange={(e) => setDemoLimit(e.target.value)}
        />

        <TextArea
          label="Notas internas (solo Superadmin)"
          placeholder="Ej. Pagó por Zelle ref #4521, vence el 1 de cada mes…"
          rows={3}
          maxLength={1000}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />

        <Switch
          label="Permitir acceso al panel"
          hint="Si lo apagas, bloqueas por completo el acceso al negocio (incluso lectura). Para falta de pago normal usa 'Suspendido'."
          checked={isActive}
          onChange={setIsActive}
        />
      </div>
    </Modal>
  );
}

export function AdminTenants() {
  const tenants = useResource(adminApi.tenants);
  const [filter, setFilter] = useState<FilterKind>("all");
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<AdminTenant | null>(null);

  const stats = useMemo(() => {
    const list = tenants.data ?? [];
    return {
      total: list.length,
      active: list.filter((t) => t.effective_status === "active").length,
      demo: list.filter((t) => t.effective_status === "demo").length,
      inactive: list.filter((t) => isInactiveStatus(t.effective_status)).length,
      blocked: list.filter((t) => t.effective_status === "blocked").length,
    };
  }, [tenants.data]);

  const filtered = useMemo(() => {
    const list = tenants.data ?? [];
    const q = search.trim().toLowerCase();
    return list.filter((t) => {
      if (filter === "active" && t.effective_status !== "active") return false;
      if (filter === "demo" && t.effective_status !== "demo") return false;
      if (filter === "inactive" && !isInactiveStatus(t.effective_status)) return false;
      if (filter === "blocked" && t.effective_status !== "blocked") return false;
      if (!q) return true;
      return (
        t.name.toLowerCase().includes(q) ||
        t.slug.toLowerCase().includes(q) ||
        (t.owner_email ?? "").toLowerCase().includes(q) ||
        (t.owner_name ?? "").toLowerCase().includes(q)
      );
    });
  }, [tenants.data, filter, search]);

  return (
    <main className="page">
      <div className="page-head page-head-row">
        <div>
          <h1>Negocios y suscripciones</h1>
          <p>Controla qué clientes están activos por pago, en prueba Demo o pausados por falta de pago.</p>
        </div>
        <Button variant="secondary" icon="refresh" onClick={() => void tenants.reload()} disabled={tenants.loading}>
          Actualizar
        </Button>
      </div>

      <section className="stats" aria-label="Resumen de clientes">
        <div className="stat">
          <span className="stat-label">Negocios totales</span>
          <strong>{stats.total}</strong>
        </div>
        <div className="stat stat-highlight">
          <span className="stat-label">Activos por pago</span>
          <strong>{stats.active}</strong>
        </div>
        <div className="stat">
          <span className="stat-label">En Demo vigente</span>
          <strong>{stats.demo}</strong>
        </div>
        <div className="stat">
          <span className="stat-label">Sin pago / Demo vencida</span>
          <strong>{stats.inactive + stats.blocked}</strong>
        </div>
      </section>

      <section className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="segmented" role="group" aria-label="Filtrar negocios por estado">
            <button type="button" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>
              Todos ({stats.total})
            </button>
            <button type="button" aria-pressed={filter === "active"} onClick={() => setFilter("active")}>
              Pagados ({stats.active})
            </button>
            <button type="button" aria-pressed={filter === "demo"} onClick={() => setFilter("demo")}>
              Demo ({stats.demo})
            </button>
            <button type="button" aria-pressed={filter === "inactive"} onClick={() => setFilter("inactive")}>
              Impago / Vencidos ({stats.inactive})
            </button>
          </div>
          <div className="search" style={{ minWidth: 240 }}>
            <Icon name="search" size={16} />
            <input
              type="search"
              className="input"
              placeholder="Buscar negocio o correo…"
              aria-label="Buscar negocio o correo"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
        </div>

        {tenants.error && (
          <Alert kind="error" title="No pudimos cargar los negocios">
            {tenants.error}
          </Alert>
        )}

        {tenants.loading ? (
          <div className="center-box">
            <Spinner label="Cargando negocios" size={28} />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState icon="building" title="No hay negocios en esta vista">
            Cuando se registre un cliente o cambies los filtros aparecerá aquí.
          </EmptyState>
        ) : (
          <div className="table-wrap">
            <table className="matrix">
              <thead>
                <tr>
                  <th>Negocio</th>
                  <th>Dueño</th>
                  <th>Estado</th>
                  <th>Vigencia / Plan</th>
                  <th>Canales y uso IA</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {filtered.map((t) => {
                  const badge = STATUS_BADGE[t.effective_status];
                  const until = t.subscription_status === "demo" ? t.trial_ends_at : t.paid_until;
                  return (
                    <tr key={t.id}>
                      <td>
                        <strong>{t.name}</strong>
                        <div className="muted" style={{ fontSize: 12 }}>
                          {t.business_type || t.slug} · {shortDate(t.created_at)}
                        </div>
                      </td>
                      <td>
                        <div>{t.owner_name ?? "—"}</div>
                        <div className="muted" style={{ fontSize: 12 }}>
                          {t.owner_email ?? "Sin correo"}
                        </div>
                      </td>
                      <td>
                        <StatusPill tone={badge.tone} dot>
                          {badge.label}
                        </StatusPill>
                        {t.effective_status === "demo" && t.days_left !== null && (
                          <div className="muted" style={{ fontSize: 12 }}>
                            Quedan {t.days_left} {t.days_left === 1 ? "día" : "días"}
                          </div>
                        )}
                      </td>
                      <td>
                        <div>{t.plan ?? (t.subscription_status === "demo" ? "Prueba gratis" : "—")}</div>
                        {until && (
                          <div className="muted" style={{ fontSize: 12 }}>
                            Hasta {shortDate(until)}
                          </div>
                        )}
                      </td>
                      <td>
                        <div>
                          WA: {t.whatsapp_connected} · IG: {t.instagram_connected}
                        </div>
                        <div className="muted" style={{ fontSize: 12 }}>
                          {t.subscription_status === "demo"
                            ? `${t.ai_replies_total} / ${t.demo_ai_limit} resp. IA`
                            : `${t.ai_replies_total} resp. IA`}
                        </div>
                      </td>
                      <td>
                        <Button small variant="secondary" onClick={() => setEditing(t)}>
                          Gestionar
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {editing && (
        <ManageTenantModal
          tenant={editing}
          onClose={() => setEditing(null)}
          onSaved={(updated) => {
            tenants.setData((prev) => prev?.map((item) => (item.id === updated.id ? updated : item)) ?? prev);
          }}
        />
      )}
    </main>
  );
}

export function AdminUsers() {
  const { session } = useAuth();
  const toast = useToast();
  const [search, setSearch] = useState("");
  const users = useResource(() => adminApi.users(search), [search]);
  const [addOpen, setAddOpen] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState<AdminUser | null>(null);
  const [togglingAdmin, setTogglingAdmin] = useState<AdminUser | null>(null);
  const [resetResult, setResetResult] = useState<ResetPasswordResult | null>(null);

  function closeAddModal() {
    setAddOpen(false);
    setFullName("");
    setEmail("");
    setAddError(null);
  }

  async function addAdmin() {
    setAddError(null);
    if (!fullName.trim() || !email.trim()) {
      setAddError("Escribe el nombre y el correo del nuevo Superadmin.");
      return;
    }
    setAdding(true);
    try {
      const res = await adminApi.addSuperadmin({
        full_name: fullName.trim(),
        email: email.trim(),
      });
      closeAddModal();
      if (res.created && res.temporary_password) {
        setResetResult({ email: res.email, temporary_password: res.temporary_password });
        toast.success(`Superadmin ${res.full_name} creado`);
      } else {
        toast.success(`${res.full_name} ahora es Superadmin`);
      }
      await users.reload();
    } catch (e) {
      setAddError(errorText(e));
    } finally {
      setAdding(false);
    }
  }

  async function doToggleAdmin(user: AdminUser) {
    const next = !user.is_platform_admin;
    await adminApi.setPlatformAdmin(user.id, next);
    toast.success(next ? `${user.full_name} ahora es Superadmin` : `Se quitó el permiso a ${user.full_name}`);
    await users.reload();
  }

  async function doReset(user: AdminUser) {
    const res = await adminApi.resetPassword(user.id);
    setResetResult(res);
    toast.success(`Contraseña restablecida para ${res.email}`);
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      toast.success("Copiado al portapapeles");
    } catch {
      toast.error("No se pudo copiar; selecciónala a mano.");
    }
  }

  return (
    <main className="page">
      <div className="page-head page-head-row">
        <div>
          <h1>Usuarios y Superadmins</h1>
          <p>Revisa cuentas registradas, gestiona permisos de Superadmin y restablece contraseñas olvidadas.</p>
        </div>
        <Button icon="plus" onClick={() => setAddOpen(true)}>
          Agregar Superadmin
        </Button>
      </div>

      {resetResult && (
        <Alert kind="info" title={`Contraseña temporal para ${resetResult.email} (se muestra una sola vez)`}>
          <div className="row" style={{ justifyContent: "space-between", marginTop: 6 }}>
            <span className="mono">{resetResult.temporary_password}</span>
            <Button small icon="copy" onClick={() => void copy(resetResult.temporary_password)}>
              Copiar clave
            </Button>
          </div>
        </Alert>
      )}

      <section className="card">
        <div className="search" style={{ maxWidth: 360 }}>
          <Icon name="search" size={16} />
          <input
            type="search"
            className="input"
            placeholder="Buscar por nombre o correo…"
            aria-label="Buscar usuario por nombre o correo"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        {users.error && (
          <Alert kind="error" title="No pudimos cargar los usuarios">
            {users.error}
          </Alert>
        )}

        {users.loading ? (
          <div className="center-box">
            <Spinner label="Cargando usuarios" size={28} />
          </div>
        ) : users.data && users.data.length > 0 ? (
          <div className="table-wrap">
            <table className="matrix">
              <thead>
                <tr>
                  <th>Usuario</th>
                  <th>Negocios</th>
                  <th>Último acceso</th>
                  <th>Tipo</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {users.data.map((u) => {
                  const isMe = u.id === session?.user.id;
                  return (
                    <tr key={u.id}>
                      <td>
                        <strong>{u.full_name}</strong>
                        <div className="muted" style={{ fontSize: 12 }}>
                          {u.email}
                        </div>
                      </td>
                      <td>{u.tenant_names || <span className="muted">Sin negocios</span>}</td>
                      <td>{u.last_login_at ? dateTime(u.last_login_at) : "Nunca"}</td>
                      <td>
                        {u.is_platform_admin ? (
                          <StatusPill tone="ice">Superadmin</StatusPill>
                        ) : (
                          <StatusPill tone="muted">Cliente</StatusPill>
                        )}
                      </td>
                      <td>
                        <div className="row row-end">
                          {!isMe && (
                            <Button
                              small
                              variant="ghost"
                              className={u.is_platform_admin ? "danger-text" : undefined}
                              onClick={() => setTogglingAdmin(u)}
                            >
                              {u.is_platform_admin ? "Quitar Superadmin" : "Hacer Superadmin"}
                            </Button>
                          )}
                          <Button small variant="secondary" icon="lock" onClick={() => setConfirming(u)}>
                            Restablecer clave
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState icon="team" title="No se encontraron usuarios">
            Prueba con otro correo o nombre.
          </EmptyState>
        )}
      </section>

      {addOpen && (
        <Modal
          title="Agregar Superadmin"
          dismissable={!adding}
          onClose={closeAddModal}
          footer={
            <>
              <Button variant="secondary" onClick={closeAddModal} disabled={adding}>
                Cancelar
              </Button>
              <Button icon="shield" onClick={() => void addAdmin()} busy={adding}>
                Agregar Superadmin
              </Button>
            </>
          }
        >
          <div className="stack">
            {addError && (
              <Alert kind="error" title="No se pudo agregar">
                {addError}
              </Alert>
            )}
            <TextField
              label="Nombre completo"
              hint="Nombre con el que aparecerá en la plataforma."
              placeholder="María Gómez"
              value={fullName}
              maxLength={120}
              onChange={(e) => setFullName(e.target.value)}
              data-autofocus
            />
            <TextField
              label="Correo electrónico"
              hint="Si ya tiene cuenta se promueve; si es nuevo se genera una clave temporal."
              type="email"
              placeholder="maria@saint.ai"
              value={email}
              maxLength={254}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
        </Modal>
      )}

      {confirming && (
        <ConfirmDialog
          title="Restablecer contraseña"
          confirmLabel="Generar contraseña temporal"
          onClose={() => setConfirming(null)}
          onConfirm={() => doReset(confirming)}
        >
          Se generará una contraseña temporal nueva para <strong>{confirming.email}</strong> y se cerrarán todas sus
          sesiones abiertas.
        </ConfirmDialog>
      )}

      {togglingAdmin && (
        <ConfirmDialog
          title={togglingAdmin.is_platform_admin ? "Quitar permiso de Superadmin" : "Dar permiso de Superadmin"}
          confirmLabel={togglingAdmin.is_platform_admin ? "Quitar Superadmin" : "Hacer Superadmin"}
          danger={togglingAdmin.is_platform_admin}
          onClose={() => setTogglingAdmin(null)}
          onConfirm={() => doToggleAdmin(togglingAdmin)}
        >
          {togglingAdmin.is_platform_admin ? (
            <>
              <strong>{togglingAdmin.full_name}</strong> ({togglingAdmin.email}) dejará de ver el Panel Superadmin.
            </>
          ) : (
            <>
              <strong>{togglingAdmin.full_name}</strong> ({togglingAdmin.email}) podrá administrar todos los negocios,
              suscripciones, enlaces y usuarios de la plataforma.
            </>
          )}
        </ConfirmDialog>
      )}
    </main>
  );
}
