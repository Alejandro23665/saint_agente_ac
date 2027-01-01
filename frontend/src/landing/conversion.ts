import { useEffect, useState } from "react";

type EventName = "landing_view" | "demo_open" | "demo_verify" |
  "demo_complete" | "plan_contact" | "sales_contact" | "signup_click" | "signup_success" | "business_created" | "first_channel" | "first_reply" | "paid_activation";
type Context = { placement?: string; scenario?: string; plan?: string; cycle?: string };

// Solo eventos locales. No incluir datos del formulario ni contenido de conversaciones.
export function measure(event: EventName, context: Context = {}) {
  window.dispatchEvent(new CustomEvent("saint:conversion", { detail: { event, ...context } }));
}

// Solo para negocios creados en este navegador. No se atribuyen cuentas antiguas.
export function startActivation(tenantId: string) {
  try { localStorage.setItem("saint:activation:" + tenantId, "created"); } catch { return; }
  measure("business_created");
}

export function recordActivation(tenantId: string, connected: boolean, replies: number, paid: boolean) {
  const key = "saint:activation:" + tenantId;
  try {
    const saved = localStorage.getItem(key);
    if (!saved) return;
    const seen = new Set(saved.split(","));
    const record = (name: EventName, reached: boolean) => {
      if (!reached || seen.has(name)) return;
      seen.add(name);
      localStorage.setItem(key, Array.from(seen).join(","));
      measure(name);
    };
    record("first_channel", connected);
    record("first_reply", replies > 0);
    record("paid_activation", paid);
  } catch { /* El bloqueo del almacenamiento no impide usar el panel. */ }
}

export function useTrial() {
  const [terms, setTerms] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    fetch("/registration/trial", { signal: controller.signal })
      .then(response => response.ok ? response.json() : null)
      .then(data => {
        if (!data || controller.signal.aborted || !Number.isInteger(data.days) || data.days < 1) return;
        const duration = data.days === 1 ? "1 día" : data.days + " días";
        const limit = data.replies === 1 ? "1 respuesta de IA" : data.replies + " respuestas de IA";
        setTerms(Number.isInteger(data.replies) && data.replies > 0 ? duration + " o " + limit : duration);
      })
      .catch(() => { /* El registro sigue accesible si la consulta falla. */ });
    return () => controller.abort();
  }, []);
  return terms;
}
