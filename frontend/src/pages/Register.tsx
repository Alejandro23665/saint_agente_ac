/**
 * Crear la cuenta: /registro.
 *
 * Registro público estándar: pide nombre, correo, contraseña y confirmación. Al crear la
 * cuenta, la persona entra y sigue con los pasos para crear su negocio (ver Setup.tsx).
 */
import { useLayoutEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { ApiError } from "../api/client";
import type { AccountIn } from "../api/types";
import { LIMITS } from "../api/types";
import { useAuth } from "../auth/session";
import { Alert } from "../components/Alert";
import { Icon } from "../components/Icon";
import { AccessLayout } from "../auth/AccessLayout";
import { measure, useTrial } from "../landing/conversion";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const termsUrl = import.meta.env.VITE_TERMS_URL;
const privacyUrl = import.meta.env.VITE_PRIVACY_URL;

type Problem = { kind: "error" | "warn"; title: string; text: string; login?: boolean } | null;

const FIELD_LABELS: Record<string, string> = {
  fullName: "Tu nombre",
  email: "Correo electrónico",
  password: "Contraseña",
  repeat: "Confirma la contraseña",
  terms: "Términos y privacidad",
};

const API_FIELD_MAP: Record<string, string> = {
  full_name: "fullName",
  email: "email",
  password: "password",
};

function mapServerErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError)) return {};
  const mapped: Record<string, string> = {};
  for (const [key, msg] of Object.entries(error.fields)) {
    const local = API_FIELD_MAP[key];
    if (local) mapped[local] = msg;
  }
  if (error.status === 409) {
    mapped.email = "Este correo ya está registrado.";
  } else if (error.status === 422 && Object.keys(mapped).length === 0) {
    const lower = error.message.toLowerCase();
    if (lower.includes("correo") || lower.includes("email")) mapped.email = error.message;
    else if (lower.includes("contraseña") || lower.includes("clave") || lower.includes("password")) mapped.password = error.message;
    else if (lower.includes("nombre")) mapped.fullName = error.message;
  }
  return mapped;
}

function problemFor(error: unknown, fieldErrors: Record<string, string>): Problem {
  if (error instanceof ApiError && error.status === 0) {
    return {
      kind: "error",
      title: "Sin conexión con el servidor",
      text: error.message,
    };
  }
  if (error instanceof ApiError && error.status === 409) {
    return {
      kind: "error",
      title: "Ya tienes una cuenta",
      text: "Ese correo ya está registrado en Saint. Inicia sesión con tu contraseña.",
      login: true,
    };
  }
  if (error instanceof ApiError && error.status === 429) {
    return { kind: "warn", title: "Espera unos minutos", text: "Hubo muchos intentos seguidos. Intenta de nuevo en unos minutos." };
  }
  if (error instanceof ApiError && error.status === 422) {
    const names = Object.keys(fieldErrors)
      .map((k) => FIELD_LABELS[k])
      .filter(Boolean);
    return {
      kind: "error",
      title: "Revisa los datos del formulario",
      text: names.length > 0 ? `Corrige los campos marcados (${names.join(", ")}). ${error.message}` : error.message,
    };
  }
  return {
    kind: "error",
    title: "No pudimos crear tu cuenta",
    text:
      error instanceof ApiError
        ? error.message
        : error instanceof Error && error.message
          ? error.message
          : "Ocurrió un error inesperado al comunicarnos con el servidor. Intenta de nuevo.",
  };
}

export function Register() {
  const trial = useTrial();
  const navigate = useNavigate();
  const { createAccount } = useAuth();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [terms, setTerms] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [showRepeat, setShowRepeat] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<Problem>(null);
  const [busy, setBusy] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  useLayoutEffect(() => {
    if (problem) form.current?.querySelector<HTMLInputElement>('[aria-invalid="true"]')?.focus();
  }, [problem]);

  function clearFieldError(field: string) {
    setProblem(null);
    setErrors((current) => {
      if (!current[field]) return current;
      const next = { ...current };
      delete next[field];
      return next;
    });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const found: Record<string, string> = {};
    if (!fullName.trim()) found.fullName = "Escribe tu nombre.";
    if (!EMAIL.test(email.trim())) found.email = "Escribe un correo completo.";
    if (password.length < LIMITS.password) found.password = `Usa al menos ${LIMITS.password} caracteres.`;
    else if (password !== repeat) found.repeat = "Las dos contraseñas no coinciden.";
    if (!terms) found.terms = "Acepta los términos para continuar.";
    setErrors(found);
    if (Object.keys(found).length) {
      const names = Object.keys(found)
        .map((k) => FIELD_LABELS[k])
        .filter(Boolean);
      setProblem({
        kind: "error",
        title: "Revisa los campos marcados",
        text: `Hay datos pendientes o incorrectos en: ${names.join(", ")}.`,
      });
      return;
    }

    setProblem(null);
    setBusy(true);
    const body: AccountIn = {
      email: email.trim(),
      password,
      full_name: fullName.trim(),
      remember: true,
    };
    try {
      await createAccount(body);
      measure("signup_success");
      navigate("/configurar", { replace: true });
    } catch (error) {
      const serverFields = mapServerErrors(error);
      if (Object.keys(serverFields).length) setErrors(serverFields);
      setProblem(problemFor(error, serverFields));
      setBusy(false);
    }
  }

  return (
    <AccessLayout register>
      <div>
        <h1>Crea tu cuenta</h1>
        <div className="access-info">
          <strong>{trial ? `Prueba gratis · ${trial}` : "Prueba gratuita de Saint"}</strong>
          <p>Primero crea tu cuenta. La prueba comienza al configurar tu negocio. Al terminar, las respuestas automáticas se pausan hasta que actives un plan.</p>
        </div>
      </div>

      {problem && (
        <Alert kind={problem.kind} title={problem.title}>
          {problem.text} {problem.login && <Link to="/iniciar-sesion">Iniciar sesión</Link>}
        </Alert>
      )}

      <form className="login-form" ref={form} onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="reg-nombre">Tu nombre</label>
          <input
            id="reg-nombre"
            className="input"
            autoComplete="name"
            placeholder="María Pérez"
            value={fullName}
            maxLength={LIMITS.personName}
            onChange={(e) => {
              setFullName(e.target.value);
              clearFieldError("fullName");
            }}
            required
            aria-describedby={errors.fullName ? "reg-fullName-info" : undefined}
            aria-invalid={errors.fullName ? "true" : undefined}
          />
          {errors.fullName && <span id="reg-fullName-info" className="field-error">{errors.fullName}</span>}
        </div>

        <div className="field">
          <label htmlFor="reg-correo">Correo electrónico</label>
          <input
            id="reg-correo"
            className="input"
            type="email"
            autoComplete="email"
            placeholder="tu@negocio.com"
            value={email}
            maxLength={254}
            onChange={(e) => {
              setEmail(e.target.value);
              clearFieldError("email");
            }}
            required
            aria-describedby={errors.email ? "reg-email-info" : undefined}
            aria-invalid={errors.email ? "true" : undefined}
          />
          {errors.email && <span id="reg-email-info" className="field-error">{errors.email}</span>}
        </div>

        <div className="field">
          <label htmlFor="reg-clave">Contraseña</label>
          <div className="password">
            <input
              id="reg-clave"
              className="input"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                clearFieldError("password");
              }}
              required
              aria-describedby="reg-password-info"
              aria-invalid={errors.password ? "true" : undefined}
            />
            <button
              type="button"
              className="btn-icon"
              aria-label={showPassword ? "Ocultar contraseña" : "Mostrar contraseña"}
              onClick={() => setShowPassword((v) => !v)}
            >
              <Icon name={showPassword ? "eyeOff" : "eye"} />
            </button>
          </div>
          <span id="reg-password-info" className={errors.password ? "field-error" : "field-hint"}>
            {errors.password ?? `Mínimo ${LIMITS.password} caracteres.`}
          </span>
        </div>

        <div className="field">
          <label htmlFor="reg-clave2">Confirma la contraseña</label>
          <div className="password">
            <input
              id="reg-clave2"
              className="input"
              type={showRepeat ? "text" : "password"}
              autoComplete="new-password"
              value={repeat}
              onChange={(e) => {
                setRepeat(e.target.value);
                clearFieldError("repeat");
              }}
              required
              aria-describedby={errors.repeat ? "reg-repeat-info" : undefined}
              aria-invalid={errors.repeat ? "true" : undefined}
            />
            <button
              type="button"
              className="btn-icon"
              aria-label={showRepeat ? "Ocultar confirmación" : "Mostrar confirmación"}
              onClick={() => setShowRepeat((v) => !v)}
            >
              <Icon name={showRepeat ? "eyeOff" : "eye"} />
            </button>
          </div>
          {errors.repeat && <span id="reg-repeat-info" className="field-error">{errors.repeat}</span>}
        </div>

        <label className="check-terms" htmlFor="reg-terminos">
          <input
            id="reg-terminos"
            type="checkbox"
            required
            aria-invalid={errors.terms ? "true" : undefined}
            aria-describedby={errors.terms ? "reg-terms-info" : undefined}
            checked={terms}
            onChange={(e) => {
              setTerms(e.target.checked);
              clearFieldError("terms");
            }}
          />
          <span>
            Acepto los {termsUrl ? <a href={termsUrl} target="_blank" rel="noreferrer">términos del servicio</a> : "términos del servicio"}
            {" "}y la {privacyUrl ? <a href={privacyUrl} target="_blank" rel="noreferrer">política de privacidad</a> : "política de privacidad"}.
          </span>
        </label>
        {errors.terms && <span id="reg-terms-info" className="field-error">{errors.terms}</span>}


        <button type="submit" className="btn btn-primary btn-big" disabled={busy} aria-busy={busy}>
          {busy && <Icon name="spinner" size={18} className="spin" />}
          {busy ? "Creando…" : "Crear cuenta"}
        </button>
      </form>

      <p className="login-help">
        ¿Ya tienes cuenta? <Link to="/iniciar-sesion">Inicia sesión</Link>
      </p>
    </AccessLayout>
  );
}
