import { useState } from "react";

import { crmApi, CRM_ORIGIN, SALES_STATUS } from "../api/crm";
import type { Customer, CustomerInput, CustomValue } from "../api/crm";
import { useRole } from "../auth/session";
import { useDashboard } from "../layout/dashboard";
import { errorText, useResource } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { Spinner } from "./Feedback";
import { SelectField, TextField } from "./Field";

export function CustomerForm({ customer, saved, cancel }: {
  customer?: Customer;
  saved: (value: Customer) => void;
  cancel: () => void;
}) {
  const { canEdit } = useRole();
  const { members } = useDashboard();
  const definitions = useResource(() => Promise.all([crmApi.tags(), crmApi.fields()]));
  const [draft, setDraft] = useState<CustomerInput>({
    name: customer?.name ?? "", phone: customer?.phone ?? "", email: customer?.email ?? "",
    company: customer?.company ?? "", location: customer?.location ?? "",
    status: customer?.status ?? "lead", owner_user_id: customer?.owner_user_id ?? null,
    preferred_channel: customer?.preferred_channel ?? null,
    ai_context_allowed: customer?.ai_context_allowed ?? false,
    tag_ids: customer?.tags.map((tag) => tag.id) ?? [],
    values: customer?.values ?? {},
  });
  const [origin, setOrigin] = useState<"manual" | "whatsapp">("manual");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function change<K extends keyof CustomerInput>(key: K, value: CustomerInput[K]) {
    setDraft((previous) => ({ ...previous, [key]: value }));
  }

  function custom(id: string, value: CustomValue) {
    setDraft((previous) => ({ ...previous, values: { ...previous.values, [id]: value } }));
  }

  async function submit() {
    const name = draft.name?.trim();
    if (!name || !definitions.data) return;
    const [, fields] = definitions.data;
    const values = Object.fromEntries(fields.filter((field) => field.is_active).flatMap((field) => {
      const value = draft.values?.[field.id];
      return value === undefined ? [] : [[field.id, value]];
    }));
    const body: CustomerInput = {
      name, phone: draft.phone?.trim() || null, email: draft.email?.trim() || null,
      company: draft.company?.trim() || null, location: draft.location?.trim() || null,
      status: draft.status, preferred_channel: draft.preferred_channel, tag_ids: draft.tag_ids, values,
    };
    if (canEdit) {
      if (draft.owner_user_id !== (customer?.owner_user_id ?? null)) body.owner_user_id = draft.owner_user_id;
      if (draft.ai_context_allowed !== (customer?.ai_context_allowed ?? false)) body.ai_context_allowed = draft.ai_context_allowed;
      if (draft.consent) {
        body.consent = draft.consent;
        body.consent_evidence = draft.consent_evidence?.trim() || null;
      }
    }
    setSaving(true);
    setError(null);
    try {
      saved(customer ? await crmApi.update(customer.id, body) : await crmApi.create({ ...body, name, origin }));
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setSaving(false);
    }
  }

  if (definitions.loading) return <Spinner label="Cargando opciones de la ficha" />;
  if (definitions.error) {
    return <Alert kind="error" title="No pudimos cargar la configuración de clientes">
      {definitions.error} <button className="link-button" onClick={() => void definitions.reload()}>Reintentar</button>
    </Alert>;
  }
  const [tags, fields] = definitions.data ?? [[], []];

  return (
    <form className="crm-edit" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      {error && <Alert kind="error" title="No pudimos guardar la ficha">{error}</Alert>}
      <fieldset disabled={saving} className="crm-fields">
        <legend>Datos del cliente</legend>
        <TextField label="Nombre" value={draft.name ?? ""} onChange={(e) => change("name", e.target.value)}
          required maxLength={120} autoComplete="off" />
        <TextField label="Teléfono" type="tel" placeholder="+58 412 1234567" value={draft.phone ?? ""}
          required={!customer && origin === "whatsapp"} maxLength={32}
          onChange={(e) => change("phone", e.target.value)} />
        <TextField label="Correo electrónico" type="email" value={draft.email ?? ""} maxLength={254}
          onChange={(e) => change("email", e.target.value)} />
        <TextField label="Empresa" value={draft.company ?? ""} maxLength={120}
          onChange={(e) => change("company", e.target.value)} />
        <TextField label="Ubicación" value={draft.location ?? ""} maxLength={160}
          onChange={(e) => change("location", e.target.value)} />
        {!customer && <SelectField label="Origen" value={origin}
          onChange={(e) => setOrigin(e.target.value === "whatsapp" ? "whatsapp" : "manual")}>
          <option value="manual">Registro manual</option><option value="whatsapp">WhatsApp</option>
        </SelectField>}
      </fieldset>
      <fieldset disabled={saving} className="crm-fields">
        <legend>Seguimiento</legend>
        <SelectField label="Estado comercial" value={draft.status}
          onChange={(e) => change("status", e.target.value as CustomerInput["status"])}>
          {Object.entries(SALES_STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </SelectField>
        {canEdit && (
          <SelectField label="Responsable" value={draft.owner_user_id ?? ""}
            onChange={(e) => change("owner_user_id", e.target.value || null)}>
            <option value="">Sin responsable</option>
            {(members ?? []).map((member) => <option key={member.user_id} value={member.user_id}>{member.full_name}</option>)}
          </SelectField>
        )}
        {!!tags.length && <div className="crm-wide crm-tags-input" role="group" aria-label="Etiquetas">
          {tags.map((tag) => <label className="check" key={tag.id}>
            <input type="checkbox" checked={draft.tag_ids?.includes(tag.id) ?? false}
              onChange={(e) => change("tag_ids", e.target.checked
                ? [...(draft.tag_ids ?? []), tag.id] : (draft.tag_ids ?? []).filter((id) => id !== tag.id))} />
            {tag.name}
          </label>)}
        </div>}
      </fieldset>
      <fieldset disabled={saving} className="crm-fields">
        <legend>Comunicaciones</legend>
        <SelectField label="Canal preferido" value={draft.preferred_channel ?? ""}
          onChange={(e) => change("preferred_channel", (e.target.value || null) as CustomerInput["preferred_channel"])}>
          <option value="">Sin preferencia</option>
          <option value="whatsapp">{CRM_ORIGIN.whatsapp}</option>
          <option value="instagram">{CRM_ORIGIN.instagram}</option>
        </SelectField>
        {canEdit && (
          <>
            <SelectField label="Registrar consentimiento" value={draft.consent ?? ""}
              onChange={(e) => change("consent", (e.target.value || undefined) as CustomerInput["consent"])}>
              <option value="">Sin cambios</option>
              <option value="granted">Autorizó las comunicaciones</option>
              <option value="withdrawn">Pidió dejar de recibir mensajes</option>
            </SelectField>
            {draft.consent && <TextField label="Cómo se confirmó" required={draft.consent === "granted"}
              className="crm-consent-input" value={draft.consent_evidence ?? ""} maxLength={240}
              onChange={(e) => change("consent_evidence", e.target.value)} />}
            <label className="check crm-wide">
              <input type="checkbox" checked={Boolean(draft.ai_context_allowed)}
                onChange={(e) => change("ai_context_allowed", e.target.checked)} />
              Permitir que el agente use el primer nombre y la empresa de este cliente
            </label>
          </>
        )}
      </fieldset>
      {fields.some((field) => field.is_active) && (
        <fieldset disabled={saving} className="crm-fields">
          <legend>Campos personalizados</legend>
          {fields.filter((field) => field.is_active).map((field) => {
            const value = draft.values?.[field.id];
            return field.kind === "boolean" ? (
              <SelectField key={field.id} label={field.name} value={value == null ? "" : String(value)}
                onChange={(e) => custom(field.id, e.target.value === "" ? null : e.target.value === "true")}>
                <option value="">Sin valor</option><option value="true">Sí</option><option value="false">No</option>
              </SelectField>
            ) : (
              <TextField key={field.id} label={field.name} type={field.kind}
                step={field.kind === "number" ? "any" : undefined} maxLength={field.kind === "text" ? 400 : undefined}
                value={value == null ? "" : String(value)}
                onChange={(e) => custom(field.id, e.target.value === "" ? null :
                  field.kind === "number" ? e.target.valueAsNumber : e.target.value)} />
            );
          })}
        </fieldset>
      )}
      <div className="crm-form-actions">
        <Button type="button" variant="secondary" onClick={cancel} disabled={saving}>Cancelar</Button>
        <Button type="submit" busy={saving}>{customer ? "Guardar ficha" : "Crear cliente"}</Button>
      </div>
    </form>
  );
}
