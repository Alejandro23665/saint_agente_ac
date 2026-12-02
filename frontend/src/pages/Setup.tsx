/**
 * Crear el primer negocio: /configurar (después de crear la cuenta).
 *
 * Barra superior, los pasos a la izquierda y la tarjeta del paso a la derecha. Los pasos
 * son: Tu negocio (crea el negocio), Ubicación y Horarios de atención. Al terminar, la persona entra al panel de su negocio.
 */
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import { endSetup, saveSetupStep, setupStep } from "../auth/setupProgress";

import { registrationApi } from "../api/register";
import type { BusinessIn } from "../api/types";
import { LIMITS } from "../api/types";
import { useAuth } from "../auth/session";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { SelectField, TextArea, TextField } from "../components/Field";
import { HoursField } from "../components/HoursField";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { LocationPicker } from "../components/LocationPicker";
import { Logo } from "../components/Logo";
import { errorText } from "../lib/useResource";
import { allClosed, fromDraft, weekdayDraft } from "../lib/hours";
import type { Draft } from "../lib/hours";

const STEPS = [
  { key: "negocio", label: "Tu negocio", sub: "Identidad y sector" },
  { key: "ubicacion", label: "Ubicación", sub: "Dirección y zona horaria" },
  { key: "comercial", label: "Horarios de atención", sub: "Días y franjas" },
];

const TITLES: Record<string, string> = {
  negocio: "Tu negocio",
  ubicacion: "Ubicación",
  comercial: "Horarios de atención",
};

const LEADS: Record<string, string> = {
  negocio: "Cuéntanos sobre tu negocio. Con esto adaptamos todo lo demás.",
  ubicacion: "Dónde atiendes y en qué zona horaria.",
  comercial: "Los días y horas en que atiendes.",
};

const SECTORS: { label: string; icon: IconName }[] = [
  { label: "Restaurantes y gastronomía", icon: "utensils" },
  { label: "Tiendas y comercios", icon: "store" },
  { label: "Servicios profesionales", icon: "briefcase" },
  { label: "Belleza y estética", icon: "scissors" },
  { label: "Salud y bienestar", icon: "heartPulse" },
  { label: "Empresas y otros negocios", icon: "building" },
];


const TIMEZONES = [
  "America/Caracas",
  "America/Bogota",
  "America/Mexico_City",
  "America/Argentina/Buenos_Aires",
  "America/Santiago",
  "America/Lima",
  "America/Guayaquil",
  "America/New_York",
  "Europe/Madrid",
  "America/Panama",
  "America/Santo_Domingo",
  "America/Guatemala",
  "America/Costa_Rica",
  "America/Montevideo",
  "America/Asuncion",
  "America/La_Paz",
  "America/Tegucigalpa",
  "America/El_Salvador",
  "America/Managua",
  "America/Havana",
  "America/Sao_Paulo",
];

const TIMEZONE_BY_COUNTRY: Record<string, string> = {
  VE: "America/Caracas",
  CO: "America/Bogota",
  MX: "America/Mexico_City",
  AR: "America/Argentina/Buenos_Aires",
  CL: "America/Santiago",
  PE: "America/Lima",
  EC: "America/Guayaquil",
  US: "America/New_York",
  ES: "Europe/Madrid",
  PA: "America/Panama",
  DO: "America/Santo_Domingo",
  GT: "America/Guatemala",
  CR: "America/Costa_Rica",
  UY: "America/Montevideo",
  PY: "America/Asuncion",
  BO: "America/La_Paz",
  HN: "America/Tegucigalpa",
  SV: "America/El_Salvador",
  NI: "America/Managua",
  CU: "America/Havana",
  BR: "America/Sao_Paulo",
};

export function Setup() {
  const navigate = useNavigate();
  const { session, createBusiness, logout } = useAuth();
  const [step, setStep] = useState(() =>
    session?.active_tenant ? Math.min(Math.max(setupStep(session.user.id) ?? 0, 1), STEPS.length - 1) : 0,
  );
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Tu negocio
  const [businessName, setBusinessName] = useState("");
  const [businessType, setBusinessType] = useState("");
  const [description, setDescription] = useState("");
  // Ubicación
  const [address, setAddress] = useState("");
  const [city, setCity] = useState("");
  const [stateName, setStateName] = useState("");
  const [country, setCountry] = useState("VE");
  const [timezone, setTimezone] = useState("America/Caracas");
  const [lat, setLat] = useState<number | null>(null);
  const [lng, setLng] = useState<number | null>(null);
  const [placeId, setPlaceId] = useState<string | null>(null);
  // Comercial
  const [draft, setDraft] = useState<Draft>(() => weekdayDraft());
  const [errors, setErrors] = useState<Record<string, string>>({});

  async function goNext() {
    setProblem(null);
    const found: Record<string, string> = {};
    if (step === 0 && !businessName.trim()) found.businessName = "Escribe el nombre comercial.";
    if (step === 1 && (lat == null || lng == null)) found.location = "Busca la dirección o marca el punto en el mapa.";
    if (step === 2 && allClosed(draft)) found.hours = "Marca al menos un día con su horario.";
    setErrors(found);
    if (Object.keys(found).length) return;

    setBusy(true);
    try {
      if (step === 0) {
        const body: BusinessIn = {
          business_name: businessName.trim(),
          business_type: businessType.trim() || null,
          description: description.trim() || null,
        };
        await createBusiness(body);
      } else if (step === 1) {
        await registrationApi.saveLocation({
          location: {
            address: address.trim() || null,
            city: city.trim() || null,
            state: stateName.trim() || null,
            country_code: country,
            timezone,
            lat,
            lng,
            place_id: placeId,
          },
        });
      } else if (step === 2) {
        await registrationApi.saveCommercial({
          business_hours: { days: fromDraft(draft), after_hours_message: null },
        });
      }
      if (step === STEPS.length - 1) {
        finish();
        return;
      }
      const next = step + 1;
      if (session) saveSetupStep(session.user.id, next);
      setStep(next);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  function finish() {
    endSetup();
    navigate("/", { replace: true });
  }

  function back() {
    setProblem(null);
    const previous = Math.max(step - 1, session?.active_tenant ? 1 : 0);
    if (session) saveSetupStep(session.user.id, previous);
    setStep(previous);
  }

  const last = step === STEPS.length - 1;

  return (
    <div className="setup">
      <header className="setup-top">
        <Logo width={112} />
        <div className="setup-top-right">
          {session?.user.email && <span className="setup-email">{session.user.email}</span>}
          <button type="button" className="setup-exit" onClick={() => void logout()}>
            <Icon name="logout" size={18} /> Cerrar sesión
          </button>
        </div>
      </header>

      <div className="setup-body">
        <aside className="setup-side">
          <p className="setup-side-title">Configura tu negocio</p>
          <ol className="setup-steps">
            <li className="setup-step setup-step-done">
              <span className="setup-step-dot" aria-hidden="true">
                <Icon name="check" size={16} />
              </span>
              <span>Crear cuenta</span>
            </li>
            {STEPS.map((s, index) => {
              const state = index < step ? "done" : index === step ? "current" : "todo";
              return (
                <li key={s.key} className={`setup-step setup-step-${state}`} aria-current={index === step ? "step" : undefined}>
                  <span className="setup-step-dot" aria-hidden="true">
                    {index < step ? <Icon name="check" size={14} /> : index + 1}
                  </span>
                  <span className="setup-step-copy">
                    <strong>{s.label}</strong>
                    <small>{s.sub}</small>
                  </span>
                </li>
              );
            })}
          </ol>
          <p className="setup-note">Tu avance se guarda en cada paso. Puedes salir y continuar después.</p>
        </aside>

        <main className="setup-main">
          <form
            className="setup-card"
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void goNext();
            }}
            noValidate
          >
            <div className="setup-progress-head">
              <p className="setup-step-label">
                Paso {step + 1} de {STEPS.length}
              </p>
              <div className="progress-track" aria-hidden="true">
                <div className="progress-fill" style={{ width: `${Math.round(((step + 1) / STEPS.length) * 100)}%` }} />
              </div>
            </div>
            <h1>{TITLES[STEPS[step].key]}</h1>
            <p className="setup-lead">{LEADS[STEPS[step].key]}</p>

            {problem && (
              <Alert kind="error" title="No se pudo guardar">
                {problem}
              </Alert>
            )}

            {step === 0 && (
              <>
                <TextField
                  label="Nombre comercial"
                  hint="Así verán tu negocio tus clientes."
                  placeholder="Sabor de Casa"
                  value={businessName}
                  maxLength={LIMITS.tenantName}
                  error={errors.businessName}
                  onChange={(e) => setBusinessName(e.target.value)}
                  data-autofocus
                />
                <div className="field">
                  <label>Sector</label>
                  <p className="field-hint">Adaptaremos la configuración a tu tipo de negocio.</p>
                  <div className="sector-grid">
                    {SECTORS.map((sector) => (
                      <button
                        key={sector.label}
                        type="button"
                        className={businessType === sector.label ? "sector-card on" : "sector-card"}
                        aria-pressed={businessType === sector.label}
                        onClick={() => setBusinessType(businessType === sector.label ? "" : sector.label)}
                      >
                        <span className="sector-card-icon" aria-hidden="true">
                          <Icon name={sector.icon} size={18} />
                        </span>
                        <span>{sector.label}</span>
                      </button>
                    ))}
                  </div>
                </div>
                <TextArea
                  label="Descripción del negocio (opcional)"
                  hint="Qué ofreces y qué te hace diferente. Tu agente usará esta descripción."
                  placeholder="Comida casera venezolana para llevar en Chacao, con delivery en toda la zona."
                  rows={4}
                  maxLength={500}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                />
              </>
            )}

            {step === 1 && (
              <>
                <LocationPicker
                  value={{ lat, lng }}
                  onPick={(p) => {
                    setAddress(p.address);
                    setCity(p.city);
                    setStateName(p.state);
                    setLat(p.lat);
                    setLng(p.lng);
                    setPlaceId(p.place_id);
                    if (p.country_code.length === 2) {
                      setCountry(p.country_code);
                      if (TIMEZONE_BY_COUNTRY[p.country_code]) setTimezone(TIMEZONE_BY_COUNTRY[p.country_code]);
                    }
                  }}
                />
                {errors.location && (
                  <span className="field-error" role="alert">
                    {errors.location}
                  </span>
                )}
                {address && (
                  <p className="map-picked">
                    <Icon name="check" size={16} /> {address}
                  </p>
                )}
                  <SelectField
                    label="Zona horaria"
                    hint="Con ella se calcula el horario de atención."
                    value={timezone}
                    onChange={(e) => setTimezone(e.target.value)}
                  >
                    {TIMEZONES.map((tz) => (
                      <option key={tz} value={tz}>
                        {tz}
                      </option>
                    ))}
                  </SelectField>
              </>
            )}

            {step === 2 && (
              <>
                <p className="muted">Marca los días que abres. Es obligatorio.</p>
                <HoursField value={draft} onChange={setDraft} />
                {errors.hours && (
                  <span className="field-error" role="alert">
                    {errors.hours}
                  </span>
                )}

              </>
            )}

            <div className="setup-actions">
              {step > 0 && (
                <Button type="button" variant="secondary" onClick={back} disabled={busy}>
                  Atrás
                </Button>
              )}
              <Button type="submit" busy={busy} disabled={busy}>
                {last ? "Terminar" : "Guardar y continuar"}
              </Button>
            </div>
          </form>
        </main>
      </div>

    </div>
  );
}
