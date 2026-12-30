import { useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import { useAuth } from "../auth/session";
import { Alert } from "../components/Alert";
import { Icon } from "../components/Icon";
import { AccessLayout } from "../auth/AccessLayout";

type Problem = { kind: "error" | "warn"; title: string; text: string } | null;

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function problemFor(error: unknown): Problem {
  if (error instanceof ApiError && error.status === 401) {
    return {
      kind: "error",
      title: "No pudimos iniciar sesión",
      text: "El correo o la contraseña no coinciden. Revísalos e inténtalo otra vez.",
    };
  }
  if (error instanceof ApiError && error.status === 429) {
    return {
      kind: "warn",
      title: "Espera unos minutos",
      text: "Hubo muchos intentos seguidos. Por seguridad, vuelve a probar en 15 minutos.",
    };
  }
  return {
    kind: "error",
    title: "No pudimos iniciar sesión",
    text: error instanceof ApiError ? error.message : "Algo salió mal. Vuelve a intentar.",
  };
}

export function Login() {
  const { login, notice } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(true);
  const [showPassword, setShowPassword] = useState(false);
  const [emailError, setEmailError] = useState<string | null>(null);
  const [missingPassword, setMissingPassword] = useState(false);
  const [problem, setProblem] = useState<Problem>(null);
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const cleanEmail = email.trim();
    setProblem(null);
    setMissingPassword(!password);
    if (!EMAIL.test(cleanEmail)) {
      setEmailError("Escribe un correo completo, por ejemplo nombre@negocio.com");
      event.currentTarget.querySelector<HTMLInputElement>("#correo")?.focus();
      return;
    }
    setEmailError(null);
    if (!password) {
      event.currentTarget.querySelector<HTMLInputElement>("#clave")?.focus();
      return;
    }
    setBusy(true);
    try {
      await login(cleanEmail, password, remember);
    } catch (error) {
      setProblem(problemFor(error));
      setBusy(false);
    }
  }

  return (
    <AccessLayout>
      <div>
        <h1>Inicia sesión en tu panel</h1>
        <p className="login-lead">
          Usa el correo con el que creaste tu cuenta de Saint.
        </p>
      </div>

      <form className="login-form" onSubmit={submit} noValidate>
        {problem && (
          <Alert kind={problem.kind} title={problem.title}>
            {problem.text}
          </Alert>
        )}
        {!problem && notice === "expired" && (
          <Alert kind="info" title="Vuelve a iniciar sesión">
            Por seguridad cerramos tu sesión. Tus conversaciones siguen igual.
          </Alert>
        )}

        <div className="field">
          <label htmlFor="correo">Correo</label>
          <input
            id="correo"
            className="input"
            type="email"
            autoComplete="email"
            placeholder="tu@negocio.com"
            value={email}
            onChange={(e) => { setEmail(e.target.value); setEmailError(null); }}
            aria-invalid={emailError ? "true" : undefined}
            aria-describedby={emailError ? "correo-error" : undefined}
            required
          />
          {emailError && (
            <span id="correo-error" className="field-error">
              {emailError}
            </span>
          )}
        </div>

        <div className="field">
          <label htmlFor="clave">Contraseña</label>
          <div className="password">
            <input
              id="clave"
              className="input"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={password}
              onChange={(e) => { setPassword(e.target.value); setMissingPassword(false); }}
              aria-invalid={missingPassword || undefined}
              aria-describedby={missingPassword ? "clave-error" : undefined}
              required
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
          {missingPassword && <span className="field-error" id="clave-error">Escribe tu contraseña.</span>}
        </div>

        <label className="check" htmlFor="recordar">
          <input
            id="recordar"
            type="checkbox"
            checked={remember}
            onChange={(e) => setRemember(e.target.checked)}
          />
          Mantener la sesión iniciada
        </label>

        <button type="submit" className="btn btn-primary btn-big" disabled={busy} aria-busy={busy}>
          {busy && <Icon name="spinner" size={18} className="spin" />}
          {busy ? "Entrando…" : "Iniciar sesión"}
        </button>
      </form>

      <p className="login-help">
        ¿Tu negocio aún no usa Saint?{" "}
        <Link to="/registro">Crea tu cuenta gratis</Link>
      </p>
    </AccessLayout>
  );
}
