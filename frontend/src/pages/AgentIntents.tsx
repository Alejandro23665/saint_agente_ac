import { useState } from "react";

import { makeAgentApi } from "../api/agent";
import { useProfileApi } from "../api/profileScope";
import type { IntentCategory, IntentSettings } from "../api/types";
import { Alert } from "../components/Alert";
import { Button } from "../components/Button";
import { Spinner } from "../components/Feedback";
import { useToast } from "../components/Toast";
import { errorText, useResource } from "../lib/useResource";

function IntentForm({ settings, onSaved }: { settings: IntentSettings; onSaved: (settings: IntentSettings) => void }) {
  const agentApi = useProfileApi(makeAgentApi);
  const toast = useToast();
  const [categories, setCategories] = useState(settings.categories);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function change(id: string, update: Partial<IntentCategory>) {
    setCategories((current) => current.map((entry) => entry.id === id ? { ...entry, ...update } : entry));
  }

  async function save() {
    setSaving(true);
    setError(null);
    try {
      const enabled = Object.fromEntries(
        categories.filter((entry) => entry.enabled && entry.id !== "unknown")
          .map((entry) => [entry.id, entry.label.trim()]),
      );
      const updated = await agentApi.saveIntents(enabled);
      setCategories(updated.categories);
      onSaved(updated);
      toast.success("Se guardaron las categorías");
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="card intent-form" onSubmit={(event) => { event.preventDefault(); void save(); }}>
      {error && <Alert kind="error" title="No pudimos guardar las categorías">{error}</Alert>}
      {settings.can_edit && (
        <div className="intent-head" aria-hidden="true">
          <span>Categoría activa</span>
          <span>Nombre visible en la bandeja</span>
        </div>
      )}
      {categories.map((entry) => {
        const fixed = entry.id === "unknown";
        const label = settings.categories.find((category) => category.id === entry.id)?.label ?? entry.label;
        return (
          <div className="intent-row" key={entry.id}>
            <label>
              <input
                type="checkbox"
                checked={entry.enabled}
                disabled={!settings.can_edit || fixed || saving}
                onChange={(event) => change(entry.id, { enabled: event.target.checked })}
              />
              {label}
            </label>
            {settings.can_edit && !fixed && (
              <input
                className="input"
                aria-label={`Nombre visible de ${label}`}
                placeholder={label}
                value={entry.label}
                required={entry.enabled}
                maxLength={70}
                disabled={!entry.enabled || saving}
                onChange={(event) => change(entry.id, { label: event.target.value })}
              />
            )}
          </div>
        );
      })}
      {settings.can_edit && <Button type="submit" busy={saving}>Guardar categorías</Button>}
    </form>
  );
}

export function AgentIntents() {
  const agentApi = useProfileApi(makeAgentApi);
  const resource = useResource(agentApi.intents);
  return (
    <main className="page">
      <div className="page-head">
        <h1>Intenciones</h1>
        <p>Elige las categorías que Saint usa para clasificar las conversaciones.</p>
      </div>
      {resource.loading && <Spinner label="Cargando categorías" />}
      {resource.error && <Alert kind="error" title="No pudimos cargar las categorías">{resource.error}</Alert>}
      {resource.data && <IntentForm settings={resource.data} onSaved={resource.setData} />}
    </main>
  );
}
