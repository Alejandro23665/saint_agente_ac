import { useState } from "react";

import { crmApi } from "../api/crm";
import {
  OPPORTUNITY_ORIGIN_LABELS,
  pipelinesApi,
} from "../api/pipelines";
import type {
  OpportunityDetail,
  OpportunityOrigin,
  SalesPipeline,
} from "../api/pipelines";
import { useDashboard } from "../layout/dashboard";
import { errorText, useResource } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { Spinner } from "./Feedback";
import { SelectField, TextField } from "./Field";
import { Modal } from "./Modal";

export function OpportunityCreateModal({
  pipelines,
  defaultPipelineId,
  defaultStageId,
  contactId,
  conversationId,
  defaultOrigin = "manual",
  onClose,
  onSaved,
}: {
  pipelines?: SalesPipeline[];
  defaultPipelineId?: string;
  defaultStageId?: string;
  contactId?: string;
  conversationId?: string;
  defaultOrigin?: OpportunityOrigin;
  onClose: () => void;
  onSaved: (created: OpportunityDetail) => void;
}) {
  const { members } = useDashboard();
  const loadedPipelines = useResource(
    () => (pipelines ? Promise.resolve(pipelines) : pipelinesApi.list()),
    [pipelines],
  );
  const contacts = useResource(
    () => (contactId ? Promise.resolve({ items: [], after: null }) : crmApi.list({})),
    [contactId],
  );

  const list = loadedPipelines.data ?? [];
  const [pipelineId, setPipelineId] = useState(defaultPipelineId ?? "");
  const activePipeline = list.find((p) => p.id === (pipelineId || list[0]?.id)) ?? list[0];
  const [stageId, setStageId] = useState(defaultStageId ?? "");
  const [selectedContact, setSelectedContact] = useState(contactId ?? "");
  const [title, setTitle] = useState("");
  const [interestItem, setInterestItem] = useState("");
  const [value, setValue] = useState("");
  const [currency, setCurrency] = useState("USD");
  const [ownerId, setOwnerId] = useState("");
  const [origin, setOrigin] = useState<OpportunityOrigin>(defaultOrigin);
  const [probability, setProbability] = useState("");
  const [closeDate, setCloseDate] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const effectivePipelineId = activePipeline?.id ?? "";
  const effectiveStageId =
    activePipeline?.stages.some((s) => s.id === stageId)
      ? stageId
      : activePipeline?.stages[0]?.id ?? "";

  async function submit() {
    if (!title.trim() || !effectivePipelineId || !effectiveStageId || !selectedContact) return;
    setSaving(true);
    setError(null);
    try {
      const created = await pipelinesApi.createOpportunity({
        pipeline_id: effectivePipelineId,
        stage_id: effectiveStageId,
        contact_id: selectedContact,
        conversation_id: conversationId ?? null,
        title: title.trim(),
        interest_item: interestItem.trim() || null,
        estimated_value: value.trim() ? value.trim() : null,
        currency: currency.trim().toUpperCase() || "USD",
        owner_user_id: ownerId || null,
        origin,
        probability: probability.trim() ? Number(probability) : null,
        expected_close_date: closeDate || null,
      });
      onSaved(created);
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal title="Nueva oportunidad" wide onClose={onClose}>
      {loadedPipelines.loading || contacts.loading ? (
        <Spinner label="Cargando embudos" />
      ) : list.length === 0 ? (
        <Alert kind="warn" title="Primero crea un embudo">
          Crea al menos un embudo de ventas en la sección Embudos antes de registrar oportunidades.
        </Alert>
      ) : (
        <form
          className="pipe-form"
          onSubmit={(e) => {
            e.preventDefault();
            void submit();
          }}
        >
          {error && <Alert kind="error" title="No pudimos crear la oportunidad">{error}</Alert>}
          <div className="pipe-grid">
            <TextField
              label="Nombre de la oportunidad"
              value={title}
              required
              maxLength={120}
              placeholder="Ej. Pedido mensual de panadería"
              onChange={(e) => setTitle(e.target.value)}
            />
            {!contactId && (
              <SelectField
                label="Cliente"
                value={selectedContact}
                required
                onChange={(e) => setSelectedContact(e.target.value)}
              >
                <option value="">Selecciona un cliente</option>
                {(contacts.data?.items ?? []).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name || c.phone || c.email || "Cliente sin nombre"}
                  </option>
                ))}
              </SelectField>
            )}
            <SelectField
              label="Embudo"
              value={effectivePipelineId}
              onChange={(e) => {
                setPipelineId(e.target.value);
                setStageId("");
              }}
            >
              {list.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </SelectField>
            <SelectField
              label="Etapa"
              value={effectiveStageId}
              onChange={(e) => setStageId(e.target.value)}
            >
              {(activePipeline?.stages ?? []).map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </SelectField>
            <TextField
              label="Producto o servicio de interés"
              value={interestItem}
              maxLength={120}
              onChange={(e) => setInterestItem(e.target.value)}
            />
            <TextField
              label="Valor estimado"
              type="number"
              min={0}
              step="0.01"
              value={value}
              onChange={(e) => setValue(e.target.value)}
            />
            <TextField
              label="Moneda (ISO)"
              value={currency}
              maxLength={3}
              onChange={(e) => setCurrency(e.target.value.toUpperCase())}
            />
            <SelectField
              label="Responsable"
              value={ownerId}
              onChange={(e) => setOwnerId(e.target.value)}
            >
              <option value="">Sin responsable</option>
              {(members ?? []).map((m) => (
                <option key={m.user_id} value={m.user_id}>{m.full_name}</option>
              ))}
            </SelectField>
            <SelectField
              label="Origen"
              value={origin}
              onChange={(e) => setOrigin(e.target.value as OpportunityOrigin)}
            >
              {(Object.entries(OPPORTUNITY_ORIGIN_LABELS) as [OpportunityOrigin, string][]).map(
                ([k, label]) => <option key={k} value={k}>{label}</option>,
              )}
            </SelectField>
            <TextField
              label="Probabilidad % (opcional)"
              type="number"
              min={0}
              max={100}
              value={probability}
              onChange={(e) => setProbability(e.target.value)}
            />
            <TextField
              label="Fecha prevista de cierre"
              type="date"
              value={closeDate}
              onChange={(e) => setCloseDate(e.target.value)}
            />
          </div>
          <div className="pipe-actions">
            <Button type="button" variant="secondary" onClick={onClose}>Cancelar</Button>
            <Button type="submit" busy={saving}>Crear oportunidad</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
