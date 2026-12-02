import { useEffect, useState } from "react";

import { agentApi } from "../api/agent";
import type { Agent, AgentTone } from "../api/types";
import { LIMITS } from "../api/types";
import { timeAgo } from "../lib/format";
import { errorText } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { StatusPill } from "./Feedback";
import { Switch, TextArea, TextField } from "./Field";
import { Icon } from "./Icon";
import { useToast } from "./Toast";

export const AGENT_TONES: { value: AgentTone; label: string; description: string }[] = [
  {
    value: "profesional",
    label: "Profesional y cordial",
    description: "Atento, respetuoso y claro en cada respuesta.",
  },
  {
    value: "amigable",
    label: "Cercano y amigable",
    description: "Cálido, natural y conversacional.",
  },
  {
    value: "formal",
    label: "Formal y corporativo",
    description: "Sobrio, estructurado y tratando al cliente de usted.",
  },
  {
    value: "directo",
    label: "Directo y conciso",
    description: "Respuestas breves, precisas y sin rodeos.",
  },
  {
    value: "entusiasta",
    label: "Entusiasta y dinámico",
    description: "Positivo, energético y orientado a ayudar.",
  },
];

export function toneLabel(tone?: string): string {
  return AGENT_TONES.find((t) => t.value === tone)?.label ?? "Cercano y amigable";
}

/**
 * Personalidad del agente: nombre, tono, uso de emojis, reglas e instrucciones,
 * organizados en recuadros independientes. Cada cambio en tono, emojis, reglas o
 * instrucciones crea una versión nueva y el agente la usa desde su siguiente respuesta.
 */
export function AgentEditor({ agent, onSaved }: { agent: Agent; onSaved: (agent: Agent) => void }) {
  const toast = useToast();
  const readOnly = !agent.can_edit;
  const initialTone: AgentTone = agent.tone ?? "amigable";
  const initialEmojis = Boolean(agent.use_emojis);
  const initialRules = agent.rules ?? "";
  const initialHandoff = agent.handoff_instructions ?? "";

  const [name, setName] = useState(agent.name);
  const [tone, setTone] = useState<AgentTone>(initialTone);
  const [useEmojis, setUseEmojis] = useState(initialEmojis);
  const [rules, setRules] = useState(initialRules);
  const [handoff, setHandoff] = useState(initialHandoff);
  const [instructions, setInstructions] = useState(agent.instructions);
  const [busy, setBusy] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const nameChanged = name.trim() !== agent.name;
  const toneChanged = tone !== initialTone;
  const emojisChanged = useEmojis !== initialEmojis;
  const rulesChanged = rules.trim() !== initialRules.trim();
  const handoffChanged = handoff.trim() !== initialHandoff.trim();
  const instructionsChanged = instructions.trim() !== agent.instructions.trim();
  const versionedChanged = toneChanged || emojisChanged || rulesChanged || handoffChanged || instructionsChanged;
  const dirty = nameChanged || versionedChanged;

  const length = instructions.trim().length;
  const instructionsProblem =
    length < LIMITS.instructionsMin
      ? `Escribe al menos ${LIMITS.instructionsMin} caracteres para que el agente sepa qué hacer.`
      : null;
  const rulesProblem =
    rules.length > LIMITS.rules ? `Las reglas no pueden superar los ${LIMITS.rules.toLocaleString("es")} caracteres.` : null;
  const handoffProblem =
    handoff.length > LIMITS.handoff ? `Este campo no puede superar los ${LIMITS.handoff.toLocaleString("es")} caracteres.` : null;
  const nameProblem = !name.trim() ? "El agente necesita un nombre." : null;
  const invalid = Boolean(instructionsProblem || rulesProblem || handoffProblem || nameProblem);

  // Si cierras la pestaña con cambios sin guardar, el navegador pregunta.
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      const saved = await agentApi.update({
        ...(nameChanged ? { name: name.trim() } : {}),
        ...(toneChanged ? { tone } : {}),
        ...(emojisChanged ? { use_emojis: useEmojis } : {}),
        ...(rulesChanged ? { rules: rules.trim() } : {}),
        ...(handoffChanged ? { handoff_instructions: handoff.trim() } : {}),
        ...(instructionsChanged ? { instructions: instructions.trim() } : {}),
      });
      toast.success(versionedChanged ? `Guardado como versión ${saved.version}` : "Guardado");
      onSaved(saved);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function reset() {
    setResetting(true);
    setError(null);
    try {
      const factory = await agentApi.defaultInstructions();
      setInstructions(factory.instructions);
      toast.show("Se cargó el texto de fábrica. Revísalo y pulsa Guardar.");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setResetting(false);
    }
  }

  function discard() {
    setName(agent.name);
    setTone(initialTone);
    setUseEmojis(initialEmojis);
    setRules(initialRules);
    setHandoff(initialHandoff);
    setInstructions(agent.instructions);
    setError(null);
  }

  return (
    <section className="personality-stack" aria-labelledby="agente-titulo">
      <div className="personality-meta-bar">
        <div>
          <h2 id="agente-titulo">Instrucciones del agente</h2>
          <p className="muted">Última actualización: {timeAgo(agent.updated_at)}.</p>
        </div>
        {dirty ? <StatusPill tone="warn">Cambios sin guardar</StatusPill> : <StatusPill tone="muted">Versión {agent.version}</StatusPill>}
      </div>

      {readOnly && (
        <Alert kind="info" title="Solo lectura">
          Las instrucciones las cambia el dueño o un administrador.
        </Alert>
      )}
      {error && (
        <Alert kind="error" title="No se pudo hacer">
          {error}
        </Alert>
      )}

      {/* 1. Nombre del agente */}
      <div className="card">
        <div className="personality-card-head">
          <span className="icon-box">
            <Icon name="user" size={18} />
          </span>
          <div>
            <h3>Identidad</h3>
            <p className="muted">Cómo se presentará tu agente ante los clientes.</p>
          </div>
        </div>
        <TextField
          label="Nombre del agente"
          hint="Este será el nombre con el que tu agente se presentará a los clientes."
          placeholder="Ej. Sofía, Asistente de Ventas"
          value={name}
          maxLength={LIMITS.agentName}
          readOnly={readOnly}
          onChange={(e) => setName(e.target.value)}
          error={dirty ? nameProblem : null}
        />
      </div>

      {/* 2. Tono */}
      <div className="card">
        <div className="personality-card-head">
          <span className="icon-box">
            <Icon name="sliders" size={18} />
          </span>
          <div>
            <h3 id="tono-label">Tono</h3>
            <p className="muted">Elige el estilo de comunicación que mejor representa a tu negocio.</p>
          </div>
        </div>
        <div className="tone-grid" role="group" aria-labelledby="tono-label">
          {AGENT_TONES.map((option) => {
            const active = tone === option.value;
            return (
              <button
                key={option.value}
                type="button"
                className={active ? "tone-card on" : "tone-card"}
                aria-pressed={active}
                disabled={readOnly}
                onClick={() => setTone(option.value)}
              >
                <strong>{option.label}</strong>
                <small>{option.description}</small>
              </button>
            );
          })}
        </div>
      </div>

      {/* 3. Uso de emojis */}
      <div className="card">
        <Switch
          label="Uso de emojis"
          hint={
            useEmojis
              ? "Activado: el agente puede usar emojis con moderación para dar calidez a sus mensajes."
              : "Desactivado: el agente responderá únicamente con texto, sin incluir emojis."
          }
          checked={useEmojis}
          onChange={setUseEmojis}
          disabled={readOnly}
        />
      </div>

      {/* 4. Reglas */}
      <div className="card">
        <div className="personality-card-head">
          <span className="icon-box">
            <Icon name="shield" size={18} />
          </span>
          <div>
            <h3>Reglas y límites</h3>
            <p className="muted">Define qué puede hacer el agente y qué tiene prohibido.</p>
          </div>
        </div>
        <TextArea
          label="Reglas"
          hint="Por ejemplo: no ofrecer descuentos, no inventar precios, derivar reclamos a una persona."
          placeholder="Ej.&#10;- Nunca inventes precios ni disponibilidad que no estén en el catálogo.&#10;- No ofrezcas descuentos sin autorización.&#10;- Si el cliente tiene un reclamo sobre un pedido, pásalo a una persona del equipo."
          rows={5}
          maxLength={LIMITS.rules}
          counter
          value={rules}
          readOnly={readOnly}
          onChange={(e) => setRules(e.target.value)}
          error={dirty ? rulesProblem : null}
        />
      </div>

      {/* 5. Cuándo pasar a una persona */}
      <div className="card">
        <div className="personality-card-head">
          <span className="icon-box">
            <Icon name="userCheck" size={18} />
          </span>
          <div>
            <h3>Derivación a humano</h3>
            <p className="muted">Indica en qué situaciones el agente debe transferir la conversación a tu equipo.</p>
          </div>
        </div>
        <TextArea
          label="Cuándo pasar a una persona"
          hint="Cuando ocurra alguno de estos casos, el agente avisará al cliente y derivará el chat automáticamente."
          placeholder="Ej.&#10;- Cuando el cliente pida explícitamente hablar con una persona.&#10;- Cuando haya una queja, reclamo o problema con un pedido.&#10;- Cuando se trate de pagos, reembolsos o acuerdos especiales."
          rows={5}
          maxLength={LIMITS.handoff}
          counter
          value={handoff}
          readOnly={readOnly}
          onChange={(e) => setHandoff(e.target.value)}
          error={dirty ? handoffProblem : null}
        />
      </div>

      {/* 6. Instrucciones */}
      <div className="card">
        <div className="personality-card-head">
          <span className="icon-box">
            <Icon name="fileText" size={18} />
          </span>
          <div>
            <h3>Flujo de atención</h3>
            <p className="muted">Cómo debe atender a los clientes y el proceso paso a paso que debe seguir.</p>
          </div>
        </div>
        <TextArea
          label="Instrucciones"
          hint="El agente aplica los cambios a partir de su siguiente respuesta."
          rows={12}
          maxLength={LIMITS.instructions}
          counter
          value={instructions}
          readOnly={readOnly}
          onChange={(e) => setInstructions(e.target.value)}
          error={dirty ? instructionsProblem : null}
        />
      </div>

      {!readOnly && (
        <div className="card personality-actions-bar">
          <div className="row row-end">
            <Button variant="ghost" onClick={() => void reset()} busy={resetting} disabled={busy}>
              Restablecer las de fábrica
            </Button>
            <Button variant="secondary" onClick={discard} disabled={!dirty || busy}>
              Descartar cambios
            </Button>
            <Button onClick={() => void save()} busy={busy} disabled={!dirty || invalid}>
              Guardar
            </Button>
          </div>
        </div>
      )}
    </section>
  );
}
