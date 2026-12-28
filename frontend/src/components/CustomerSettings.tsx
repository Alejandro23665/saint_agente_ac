import { useState } from "react";

import { crmApi, FIELD_KINDS } from "../api/crm";
import type { CustomField, FieldKind } from "../api/crm";
import { errorText, useResource } from "../lib/useResource";
import { Alert } from "./Alert";
import { Button } from "./Button";
import { Spinner } from "./Feedback";
import { SelectField, TextField } from "./Field";

export function CustomerSettings({ onChange }: { onChange: () => void }) {
  const tags = useResource(crmApi.tags);
  const fields = useResource(crmApi.fields);
  const [tagName, setTagName] = useState("");
  const [fieldName, setFieldName] = useState("");
  const [kind, setKind] = useState<FieldKind>("text");
  const [selected, setSelected] = useState<CustomField | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function write(run: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await run();
      onChange();
    } catch (reason) {
      setError(errorText(reason));
    } finally {
      setBusy(false);
    }
  }

  if (tags.loading || fields.loading) return <Spinner label="Cargando configuración de clientes" />;
  return (
    <div className="crm-section">
      {(error || tags.error || fields.error) && (
        <Alert kind="error" title="No pudimos actualizar la configuración">{error || tags.error || fields.error}</Alert>
      )}
      <form className="crm-inline-form" onSubmit={(e) => {
        e.preventDefault();
        if (tagName.trim()) void write(async () => {
          await crmApi.createTag(tagName.trim());
          setTagName("");
          await tags.reload();
        });
      }}>
        <TextField label="Nueva etiqueta" maxLength={60} value={tagName} required onChange={(e) => setTagName(e.target.value)} />
        <Button small type="submit" disabled={busy}>Crear etiqueta</Button>
      </form>
      {!!tags.data?.length && <ul className="crm-badges crm-tag-list">
        {tags.data.map((tag) => <li key={tag.id}>{tag.name}</li>)}
      </ul>}
      <section className="crm-section">
        <h3>Campos personalizados</h3>
        <form className="crm-inline-form" onSubmit={(e) => {
          e.preventDefault();
          if (fieldName.trim()) void write(async () => {
            await crmApi.createField(fieldName.trim(), kind);
            setFieldName("");
            await fields.reload();
          });
        }}>
          <TextField label="Nuevo campo" maxLength={60} value={fieldName} required onChange={(e) => setFieldName(e.target.value)} />
          <SelectField label="Tipo de campo" value={kind} onChange={(e) => setKind(e.target.value as FieldKind)}>
            {Object.entries(FIELD_KINDS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </SelectField>
          <Button small type="submit" disabled={busy}>Crear campo</Button>
        </form>
        <ul className="crm-rows">
          {fields.data?.map((field) => <li className="crm-settings-row" key={field.id}>
            <span><strong>{field.name}</strong><small className="muted">{FIELD_KINDS[field.kind]}{field.is_active ? "" : " · Archivado"}</small></span>
            <Button small variant="secondary" onClick={() => setSelected(field)} disabled={busy}>Editar campo</Button>
          </li>)}
        </ul>
        {selected && (
          <form className="crm-inline-form" onSubmit={(e) => {
            e.preventDefault();
            if (selected.name.trim()) void write(async () => {
              await crmApi.updateField(selected.id, selected.name.trim(), selected.is_active);
              setSelected(null);
              await fields.reload();
            });
          }}>
            <TextField label="Nombre del campo" value={selected.name} maxLength={60} required
              onChange={(e) => setSelected({ ...selected, name: e.target.value })} />
            <label className="check"><input type="checkbox" checked={selected.is_active}
              onChange={(e) => setSelected({ ...selected, is_active: e.target.checked })} /> Campo activo</label>
            <Button small type="submit" busy={busy}>Guardar campo</Button>
            <Button small variant="ghost" type="button" disabled={busy} onClick={() => setSelected(null)}>Cancelar</Button>
          </form>
        )}
      </section>
    </div>
  );
}
