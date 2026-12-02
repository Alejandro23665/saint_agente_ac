import { useState } from "react";

import { refreshSession } from "../api/client";
import { teamApi } from "../api/team";
import type { DeliveryMethod, PaymentMethod, TenantDetail, TenantUpdateIn } from "../api/types";
import { LIMITS } from "../api/types";
import { useDashboardRefresh } from "../layout/dashboard";
import { countryOptions, zoneOptions } from "../lib/regions";
import { errorText } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { DeliveryMethodsEditor } from "./DeliveryMethodsEditor";
import { SelectField, TextArea, TextField } from "./Field";
import { PaymentMethodsEditor } from "./PaymentMethodsEditor";
import { useToast } from "./Toast";

/**
 * Nombre, ubicación, condiciones comerciales, país y zona horaria del negocio.
 * El identificador (slug) no cambia: lo usan los scripts.
 */
export function BusinessSettings({ tenant, onSaved }: { tenant: TenantDetail; onSaved: (tenant: TenantDetail) => void }) {
  const toast = useToast();
  const refreshDashboard = useDashboardRefresh();
  const readOnly = !tenant.can_edit;
  const initialPayments = tenant.payment_methods ?? [];
  const initialDeliveries = tenant.delivery_methods ?? [];

  const [name, setName] = useState(tenant.name);
  const [country, setCountry] = useState(tenant.country_code);
  const [zone, setZone] = useState(tenant.timezone);
  const [sector, setSector] = useState(tenant.business_type ?? "");
  const [description, setDescription] = useState(tenant.description ?? "");
  const [address, setAddress] = useState(tenant.address ?? "");
  const [city, setCity] = useState(tenant.city ?? "");
  const [stateName, setStateName] = useState(tenant.state ?? "");
  const [paymentMethods, setPaymentMethods] = useState<PaymentMethod[]>(initialPayments);
  const [deliveryMethods, setDeliveryMethods] = useState<DeliveryMethod[]>(initialDeliveries);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const changes: TenantUpdateIn = {};
  if (name.trim() !== tenant.name) changes.name = name.trim();
  if (country !== tenant.country_code) changes.country_code = country;
  if (zone !== tenant.timezone) changes.timezone = zone;
  if (sector.trim() !== (tenant.business_type ?? "")) changes.business_type = sector.trim();
  if (description.trim() !== (tenant.description ?? "")) changes.description = description.trim();
  if (address.trim() !== (tenant.address ?? "")) changes.address = address.trim();
  if (city.trim() !== (tenant.city ?? "")) changes.city = city.trim();
  if (stateName.trim() !== (tenant.state ?? "")) changes.state = stateName.trim();
  if (JSON.stringify(paymentMethods) !== JSON.stringify(initialPayments)) {
    changes.payment_methods = paymentMethods;
  }
  if (JSON.stringify(deliveryMethods) !== JSON.stringify(initialDeliveries)) {
    changes.delivery_methods = deliveryMethods;
  }
  const dirty = Object.keys(changes).length > 0;
  const nameProblem = !name.trim() ? "El negocio necesita un nombre." : null;

  const zones = zoneOptions(tenant.timezone);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const saved = await teamApi.updateTenant(changes);
      toast.success("Ajustes guardados");
      onSaved(saved);
      // El nombre se ve en el menú y la zona horaria cambia si el negocio está abierto ahora.
      refreshDashboard(["hours", "tenant"]);
      if (changes.name) await refreshSession(tenant.id).catch(() => null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <section className="card" aria-labelledby="negocio-titulo">
        <h2 id="negocio-titulo">Negocio</h2>
        {readOnly && (
          <Alert kind="info" title="Solo lectura">
            Los datos del negocio los cambia el dueño o un administrador.
          </Alert>
        )}
        {error && (
          <Alert kind="error" title="No se pudo guardar">
            {error}
          </Alert>
        )}

        <TextField
          label="Nombre del negocio"
          value={name}
          maxLength={LIMITS.tenantName}
          readOnly={readOnly}
          onChange={(e) => setName(e.target.value)}
          error={dirty ? nameProblem : null}
        />
        <TextField
          label="Sector"
          placeholder="Restaurantes y gastronomía"
          value={sector}
          maxLength={80}
          readOnly={readOnly}
          onChange={(e) => setSector(e.target.value)}
        />
        <TextArea
          label="Descripción del negocio"
          hint="Qué ofreces y qué te hace diferente. Tu agente usa esta descripción."
          rows={4}
          maxLength={500}
          readOnly={readOnly}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
        <TextField
          label="Dirección"
          placeholder="Av. Principal, local 4"
          value={address}
          maxLength={200}
          readOnly={readOnly}
          onChange={(e) => setAddress(e.target.value)}
        />
        <div className="grid-2">
          <TextField
            label="Ciudad"
            placeholder="Caracas"
            value={city}
            maxLength={100}
            readOnly={readOnly}
            onChange={(e) => setCity(e.target.value)}
          />
          <TextField
            label="Estado o provincia"
            placeholder="Distrito Capital"
            value={stateName}
            maxLength={100}
            readOnly={readOnly}
            onChange={(e) => setStateName(e.target.value)}
          />
        </div>
        <div className="grid-2">
          <SelectField label="País" value={country} disabled={readOnly} onChange={(e) => setCountry(e.target.value)}>
            {countryOptions(tenant.country_code).map((c) => (
              <option key={c.code} value={c.code}>
                {c.name}
              </option>
            ))}
          </SelectField>
          <SelectField
            label="Zona horaria"
            value={zone}
            disabled={readOnly}
            onChange={(e) => setZone(e.target.value)}
            hint="Con esta zona se calcula tu horario de atención."
          >
            <optgroup label="Más usadas">
              {zones.common.map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </optgroup>
            <optgroup label="Todas">
              {zones.rest.map((z) => (
                <option key={z} value={z}>
                  {z}
                </option>
              ))}
            </optgroup>
          </SelectField>
        </div>
        <p className="muted">
          Identificador del negocio: <strong>{tenant.slug}</strong> (no cambia).
        </p>
      </section>

      <section className="card" aria-labelledby="pagos-titulo">
        <h2 id="pagos-titulo">Métodos de pago</h2>
        <p className="muted card-sub">Tu agente IA usa estos datos cuando un cliente pregunta cómo pagar.</p>
        <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0 }}>
          <PaymentMethodsEditor value={paymentMethods} onChange={setPaymentMethods} />
        </fieldset>
      </section>

      <section className="card" aria-labelledby="entregas-titulo">
        <h2 id="entregas-titulo">Formas de entrega</h2>
        <p className="muted card-sub">Delivery, retiro en tienda u otras opciones que ofrece tu negocio.</p>
        <fieldset disabled={readOnly} style={{ border: 0, padding: 0, margin: 0 }}>
          <DeliveryMethodsEditor value={deliveryMethods} onChange={setDeliveryMethods} />
        </fieldset>
      </section>

      {!readOnly && (
        <div className="row row-end">
          <Button
            variant="secondary"
            disabled={!dirty || busy}
            onClick={() => {
              setName(tenant.name);
              setCountry(tenant.country_code);
              setZone(tenant.timezone);
              setSector(tenant.business_type ?? "");
              setDescription(tenant.description ?? "");
              setAddress(tenant.address ?? "");
              setCity(tenant.city ?? "");
              setStateName(tenant.state ?? "");
              setPaymentMethods(initialPayments);
              setDeliveryMethods(initialDeliveries);
              setError(null);
            }}
          >
            Descartar cambios
          </Button>
          <Button onClick={() => void save()} busy={busy} disabled={!dirty || Boolean(nameProblem)}>
            Guardar
          </Button>
        </div>
      )}
    </div>
  );
}
