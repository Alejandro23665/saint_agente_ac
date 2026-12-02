/**
 * Crear la cuenta: /registro (o /registro#<token> con un enlace de un solo uso).
 *
 * Solo pide nombre, correo, contraseña y la confirmación. Al crear la cuenta, la persona
 * entra y sigue con los pasos para crear su negocio (ver Setup.tsx).
 */
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";

import { ApiError } from "../api/client";
import { registrationApi } from "../api/register";
import type { AccountIn } from "../api/types";
import { LIMITS } from "../api/types";
import { useAuth } from "../auth/session";
import { Alert } from "../components/Alert";
import { Icon } from "../components/Icon";
import { Logo } from "../components/Logo";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const MIN_TOKEN = 20;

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
  if (error instanceof ApiError && error.status === 404) {
    return { kind: "error", title: "El enlace ya no sirve", text: "El enlace de registro venció o ya fue usado. Pide uno nuevo." };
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
  const location = useLocation();
  const navigate = useNavigate();
  const { createAccount } = useAuth();
  const [token] = useState(() => decodeURIComponent(location.hash.replace(/^#/, "")).trim());
  const [linkInvalid, setLinkInvalid] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [terms, setTerms] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [problem, setProblem] = useState<Problem>(null);
  const [busy, setBusy] = useState(false);

  function clearFieldError(field: string) {
    setErrors((current) => {
      if (!current[field]) return current;
      const next = { ...current };
      delete next[field];
      return next;
    });
  }

  useEffect(() => {
    if (location.hash) navigate("/registro", { replace: true });
  }, [location.hash, navigate]);

  useEffect(() => {
    if (token.length < MIN_TOKEN) return;
    let alive = true;
    registrationApi.preview(token).catch(() => alive && setLinkInvalid(true));
    return () => {
      alive = false;
    };
  }, [token]);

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
      token: token.length >= MIN_TOKEN ? token : null,
      email: email.trim(),
      password,
      full_name: fullName.trim(),
      remember: true,
    };
    try {
      await createAccount(body);
      navigate("/configurar", { replace: true });
    } catch (error) {
      const serverFields = mapServerErrors(error);
      if (Object.keys(serverFields).length) setErrors(serverFields);
      setProblem(problemFor(error, serverFields));
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <main className="login-main">
        <Logo width={150} />
        <div className="login-body">
          <div>
            <h1>Crea tu cuenta</h1>
            <p className="login-lead">
              Empieza tu prueba gratuita de Saint y configura el agente de tu negocio en pocos minutos.
            </p>
          </div>

          {linkInvalid && (
            <Alert kind="warn" title="El enlace ya no sirve">
              Este enlace venció o ya fue usado. Si deseas probar Saint, puedes recargar sin enlace para crear una cuenta en modo Demo.
            </Alert>
          )}
          {problem && (
            <Alert kind={problem.kind} title={problem.title}>
              {problem.text} {problem.login && <Link to="/iniciar-sesion">Iniciar sesión</Link>}
            </Alert>
          )}

          <form className="login-form" onSubmit={submit} noValidate>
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
                aria-invalid={errors.fullName ? "true" : undefined}
              />
              {errors.fullName && <span className="field-error">{errors.fullName}</span>}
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
                aria-invalid={errors.email ? "true" : undefined}
              />
              {errors.email && <span className="field-error">{errors.email}</span>}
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
              <span className={errors.password ? "field-error" : "field-hint"}>
                {errors.password ?? `Mínimo ${LIMITS.password} caracteres.`}
              </span>
            </div>

            <div className="field">
              <label htmlFor="reg-clave2">Confirma la contraseña</label>
              <div className="password">
                <input
                  id="reg-clave2"
                  className="input"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  value={repeat}
                  onChange={(e) => {
                    setRepeat(e.target.value);
                    clearFieldError("repeat");
                  }}
                  aria-invalid={errors.repeat ? "true" : undefined}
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
              {errors.repeat && <span className="field-error">{errors.repeat}</span>}
            </div>

            <label className="check-terms" htmlFor="reg-terminos">
              <input
                id="reg-terminos"
                type="checkbox"
                checked={terms}
                onChange={(e) => {
                  setTerms(e.target.checked);
                  clearFieldError("terms");
                }}
              />
              <span>
                Acepto los{" "}
                <a href="https://landing-page-know.vercel.app/" target="_blank" rel="noreferrer">
                  términos del servicio
                </a>{" "}
                y la{" "}
                <a href="https://landing-page-know.vercel.app/" target="_blank" rel="noreferrer">
                  política de privacidad
                </a>
              </span>
            </label>
            {errors.terms && <span className="field-error">{errors.terms}</span>}

            <button type="submit" className="btn btn-primary btn-big" disabled={busy} aria-busy={busy}>
              {busy && <Icon name="spinner" size={18} className="spin" />}
              {busy ? "Creando…" : "Crear cuenta"}
            </button>
          </form>

          <p className="login-help">
            ¿Ya tienes cuenta? <Link to="/iniciar-sesion">Inicia sesión</Link>
          </p>
        </div>
        <p className="login-foot">© 2026 Saint Agente IA</p>
      </main>

      <aside className="login-aside" aria-hidden="true">
        <div className="hero">
          <span className="hero-ring" style={{ right: -140, top: -140, width: 420, height: 420 }} />
          <span className="hero-ring" style={{ right: -60, top: -60, width: 260, height: 260 }} />
          <div className="hero-text">
            <span className="pill">
              <span className="dot" />
              Agente IA activo
            </span>
            <h2>Tu negocio responde. Tus clientes compran.</h2>
            <p>
              Configura tu negocio, tu catálogo y tu agente de inteligencia artificial para
              atender a tus clientes por WhatsApp.
            </p>
          </div>
        </div>
      </aside>
    </div>
  );
}
