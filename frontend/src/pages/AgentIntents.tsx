import { useState } from "react";
import { Link } from "react-router-dom";

import { makeAgentApi } from "../api/agent";
import { useProfileApi, useProfileId } from "../api/profileScope";
import type { IntentCategory, IntentSettings } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Spinner, StatusPill } from "../components/Feedback";
import { TextArea, TextField } from "../components/Field";
import { Icon } from "../components/Icon";
import { Modal } from "../components/Modal";
import { ContextSplit, SalesContextPanel } from "../components/SalesContextPanel";
import { useToast } from "../components/Toast";
import { errorText, useResource } from "../lib/useResource";

import "./sales-workspace.css";
import "./agent-intents.css";

const motives: Record<string, { meaning: string; example: string }> = {
  general: { meaning: "Pregunta por el negocio, su horario o ubicación.", example: "¿Dónde están ubicados?" },
  price: { meaning: "Pregunta cuánto cuesta un producto o servicio.", example: "Hola, ¿cuánto cuesta el envío a Valencia?" },
  purchase: { meaning: "Quiere comprar o hacer un pedido.", example: "Quiero pedir dos unidades. ¿Cómo hago el pedido?" },
  product: { meaning: "Pregunta por características, tallas o disponibilidad.", example: "¿Tienen este modelo en negro y talla M?" },
  objection: { meaning: "Expresa una duda que le impide decidir.", example: "Me interesa, pero se me sale del presupuesto." },
  negotiation: { meaning: "Propone un descuento o condiciones distintas.", example: "Si compro diez unidades, ¿me pueden dar un descuento?" },
  payment: { meaning: "Pregunta cómo pagar o confirmar un pago.", example: "¿Puedo pagar por transferencia?" },
  support: { meaning: "Necesita ayuda con un producto o pedido.", example: "Recibí el equipo. ¿Me pueden ayudar a configurarlo?" },
  complaint: { meaning: "Expresa inconformidad con la compra o la atención.", example: "Mi pedido llegó incompleto y necesito que lo resuelvan." },
  human: { meaning: "Pide hablar con alguien del equipo.", example: "¿Me pueden comunicar con un asesor?" },
  opt_out: { meaning: "Pide que dejen de enviarle mensajes.", example: "Por favor, dejen de enviarme promociones." },
  unknown: { meaning: "El mensaje no da suficiente contexto para identificar el motivo.", example: "Hola." },
};

function NewMotive({ onAdd, onClose }: { onAdd: (category: IntentCategory) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [example, setExample] = useState("");

  return (
    <Modal title="Agregar motivo" onClose={onClose}>
      <form className="stack" onSubmit={(event) => {
        event.preventDefault();
        if (!name.trim() || !description.trim()) return;
        onAdd({
          id: `custom_${crypto.randomUUID().replaceAll("-", "")}`,
          label: name.trim(), description: description.trim().replace(/\s+/g, " "),
          example: example.trim(), enabled: true,
        });
      }}>
        <TextField label="Nombre del motivo" data-autofocus required maxLength={70}
          placeholder="Ej. Solicitar una demostración" value={name} onChange={(event) => setName(event.target.value)} />
        <TextArea label="¿Cuándo debe reconocerlo Saint?" required rows={3} maxLength={300}
          placeholder="Ej. Cuando el cliente pide ver cómo funciona el producto antes de comprar."
          value={description} onChange={(event) => setDescription(event.target.value)} />
        <TextField label="Ejemplo de mensaje (opcional)" maxLength={200}
          placeholder="Ej. ¿Me pueden mostrar cómo funciona?" value={example}
          onChange={(event) => setExample(event.target.value)} />
        <div className="motives-create-actions">
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button type="submit" disabled={!name.trim() || !description.trim()}>Añadir a la lista</Button>
        </div>
      </form>
    </Modal>
  );
}

function IntentForm({ settings, onSaved }: { settings: IntentSettings; onSaved: (settings: IntentSettings) => void }) {
  const agentApi = useProfileApi(makeAgentApi);
  const toast = useToast();
  const [categories, setCategories] = useState(settings.categories);
  const [removedIds, setRemovedIds] = useState(settings.removed ?? []);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const visible = categories.filter((entry) => !removedIds.includes(entry.id));
  const removed = categories.filter((entry) => removedIds.includes(entry.id));
  const selected = visible.find((entry) => entry.id === selectedId)
    ?? visible.find((entry) => entry.id === "price")
    ?? visible[0];
  const savedCategories = new Map(settings.categories.map((entry) => [entry.id, entry]));
  const savedLabel = selected && (savedCategories.get(selected.id)?.label ?? selected.label);
  const example = selected && (selected.example ?? motives[selected.id]?.example);
  const fixed = selected?.id === "unknown";
  const activeCount = visible.filter((entry) => entry.enabled && entry.id !== "unknown").length;
  const configurableCount = visible.filter((entry) => entry.id !== "unknown").length;
  const additions = removedIds.filter((id) => !settings.removed?.includes(id));
  const restorations = (settings.removed ?? []).filter((id) => !removedIds.includes(id));
  const removedChanged = additions.length > 0 || restorations.length > 0;
  const edited = visible.filter((entry) => {
    const saved = savedCategories.get(entry.id);
    return !saved || entry.enabled !== saved.enabled || entry.label.trim() !== saved.label;
  });
  const dirty = removedChanged || edited.length > 0;

  function change(id: string, update: Partial<IntentCategory>) {
    setCategories((current) => current.map((entry) => entry.id === id ? { ...entry, ...update } : entry));
  }

  async function save() {
    if (!settings.can_edit || !dirty || saving) return;
    const missing = visible.find((entry) => entry.enabled && entry.id !== "unknown" && !entry.label.trim());
    if (missing) {
      setSelectedId(missing.id);
      setError("Escribe un nombre visible para cada motivo que esté activo.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const enabled = Object.fromEntries(
        visible.filter((entry) => entry.enabled && entry.id !== "unknown" && entry.description === undefined)
          .map((entry) => [entry.id, entry.label.trim()]),
      );
      const custom = Object.fromEntries(
        edited.filter((entry) => entry.description !== undefined).map((entry) => [entry.id, {
          label: entry.label.trim(),
          description: entry.description ?? "",
          example: entry.example ?? "",
          enabled: entry.enabled,
        }]),
      );
      const customChanged = Object.keys(custom).length > 0;
      const updated = removedChanged || customChanged
        ? await agentApi.saveIntents(enabled, {
            removed: additions, restored: restorations, ...(customChanged ? { custom } : {}),
          })
        : await agentApi.saveIntents(enabled);
      setCategories(updated.categories);
      setRemovedIds(updated.removed ?? []);
      onSaved(updated);
      toast.success("Se guardaron los motivos de conversación");
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
    <MotivesIntro onAdd={settings.can_edit ? () => setAdding(true) : undefined} saving={saving} />
    <form className="motives-form" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      {error && <Alert kind="error" title="No pudimos guardar los motivos">{error}</Alert>}
      <ContextSplit className="motives-split" context={selected && (
        <SalesContextPanel key={selected.id} title={savedLabel ?? selected.label}
          icon="chat" focusOnOpen={selectedId !== null}>
          <div className="motives-detail">
            <StatusPill tone={selected.enabled ? "success" : "muted"}>
              {fixed ? "Siempre disponible" : selected.enabled ? "Activo" : "Desactivado"}
            </StatusPill>
            {selected.description !== undefined && <p>{selected.description}</p>}
            {example && (
              <figure className="motives-example">
                <figcaption>Ejemplo de mensaje</figcaption>
                <blockquote>{example}</blockquote>
              </figure>
            )}
            {selected.enabled ? (
              <div className="motives-preview">
                <strong>En la conversación</strong>
                <p>Cuando Saint detecta este motivo, aparece en <b>Análisis de la conversación</b>.</p>
                <div><span>Intención</span><b>{selected.label.trim() || savedLabel}</b></div>
              </div>
            ) : <p>Saint omite este motivo al clasificar las conversaciones de este agente.</p>}
            {settings.can_edit && !fixed && (
              <label className="motives-name">
                <strong>Nombre visible en Conversaciones</strong>
                <input className="input" aria-label={`Nombre visible de ${savedLabel}`}
                  placeholder={savedLabel} value={selected.label} maxLength={70}
                  disabled={!selected.enabled || saving}
                  onChange={(event) => change(selected.id, { label: event.target.value })} />
                <small>El nombre cambia cómo se muestra el motivo. Saint sigue detectando la misma situación.</small>
              </label>
            )}
            <div className="motives-detail-links">
              <Link to="/bandeja">Abrir Conversaciones <Icon name="chevronRight" size={15} /></Link>
              <Link to="/reglas">Ir a Reglas <Icon name="chevronRight" size={15} /></Link>
            </div>
            {settings.can_edit && !fixed && (
              <button type="button" className="btn btn-ghost motives-remove" disabled={saving} onClick={() => {
                if (savedCategories.has(selected.id)) setRemovedIds([...removedIds, selected.id]);
                else setCategories(categories.filter((entry) => entry.id !== selected.id));
                setSelectedId(visible.find((entry) => entry.id !== selected.id)?.id ?? null);
              }}>
                <Icon name="trash" size={16} /> Eliminar motivo
              </button>
            )}
          </div>
        </SalesContextPanel>
      )}>
        <section className="motives-list" aria-labelledby="motives-heading">
          <header>
            <div>
              <h2 id="motives-heading">Motivos disponibles</h2>
              <p>Selecciona un motivo para ver un ejemplo.</p>
            </div>
            <span>{activeCount} de {configurableCount} activos</span>
          </header>
          <ul>
            {visible.map((entry) => {
              const label = savedCategories.get(entry.id)?.label ?? entry.label;
              const isSelected = entry.id === selected?.id;
              return (
                <li className={isSelected ? "is-selected" : undefined} key={entry.id}>
                  <button type="button" className="motives-select" aria-pressed={isSelected}
                    onClick={() => setSelectedId(entry.id)}>
                    <span><strong>{entry.label.trim() || label}</strong><small>{entry.description ?? motives[entry.id]?.meaning}</small></span>
                    <Icon name="chevronRight" size={16} />
                  </button>
                  <label className="motives-toggle">
                    <input type="checkbox" aria-label={label} checked={entry.enabled}
                      disabled={!settings.can_edit || entry.id === "unknown" || saving}
                      onChange={(event) => change(entry.id, { enabled: event.target.checked })} />
                    <span>{entry.id === "unknown" ? "Fijo" : entry.enabled ? "Activo" : "Inactivo"}</span>
                  </label>
                </li>
              );
            })}
          </ul>
          {settings.can_edit && removed.length > 0 && (
            <details className="motives-removed">
              <summary>Motivos eliminados ({removed.length})</summary>
              <ul>
                {removed.map((entry) => (
                  <li key={entry.id}>
                    <span>{entry.label}</span>
                    <Button variant="secondary" small disabled={saving} onClick={() => {
                      setRemovedIds(removedIds.filter((id) => id !== entry.id));
                      setSelectedId(entry.id);
                    }}>Restaurar <span className="visually-hidden">{entry.label}</span></Button>
                  </li>
                ))}
              </ul>
            </details>
          )}
          {settings.can_edit && (
            <footer className="motives-save">
              <span role="status">{dirty ? "Cambios sin guardar" : "Sin cambios pendientes"}</span>
              <Button type="submit" busy={saving} disabled={!dirty}>Guardar cambios</Button>
            </footer>
          )}
        </section>
      </ContextSplit>
    </form>
    {adding && <NewMotive onClose={() => setAdding(false)} onAdd={(entry) => {
      setCategories([...categories, entry]);
      setSelectedId(entry.id);
      setAdding(false);
    }} />}
    </>
  );
}

export function AgentIntents() {
  const profileId = useProfileId();
  return <ProfileIntents key={profileId ?? "default"} />;
}

function ProfileIntents() {
  const agentApi = useProfileApi(makeAgentApi);
  const resource = useResource(agentApi.intents);
  return (
    <main className="page sales-workspace motives-page">
      {!resource.data && <MotivesIntro />}
      {resource.loading && <Spinner label="Cargando motivos" />}
      {resource.error && <Alert kind="error" title="No pudimos cargar los motivos">{resource.error}</Alert>}
      {resource.data && <IntentForm settings={resource.data} onSaved={resource.setData} />}
    </main>
  );
}

function MotivesIntro({ onAdd, saving }: { onAdd?: () => void; saving?: boolean }) {
  return (
    <>
      <header className="page-head page-head-row">
        <div>
          <h1>Motivos de conversación</h1>
          <p>Elige qué motivos puede reconocer Saint cuando un cliente escribe a este agente.</p>
        </div>
        {onAdd && <Button icon="plus" disabled={saving} onClick={onAdd}>Agregar motivo</Button>}
      </header>
      <ol className="motives-flow" aria-label="Cómo se usa un motivo">
        <li><Icon name="chat" size={19} /><div><strong>El cliente escribe</strong><span>«¿Cuánto cuesta el envío?»</span></div></li>
        <li><Icon name="search" size={19} /><div><strong>Saint reconoce el motivo</strong><span>Lo muestra en la conversación como intención.</span></div></li>
        <li><Icon name="bot" size={19} /><div><strong>Una regla puede actuar</strong><span>Por ejemplo, añade una etiqueta si detecta una consulta de precio.</span></div></li>
      </ol>
    </>
  );
}
