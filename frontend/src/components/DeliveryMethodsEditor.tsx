import type { DeliveryKind, DeliveryMethod } from "../api/types";
import { Button } from "./Button";
import { Icon } from "./Icon";

const PRESETS: { kind: DeliveryKind; name: string }[] = [
  { kind: "delivery", name: "Delivery" },
  { kind: "retiro", name: "Retiro en el local" },
  { kind: "consumo", name: "Consumo en el local" },
];

const NAME_MAX = 60;
const DETAILS_MAX = 200;

interface Props {
  value: DeliveryMethod[];
  onChange: (methods: DeliveryMethod[]) => void;
}

/** Entrega o prestación del servicio: se marcan las formas y se escribe condición y costo. */
export function DeliveryMethodsEditor({ value, onChange }: Props) {
  function toggle(kind: DeliveryKind, name: string, on: boolean) {
    if (on) onChange([...value, { kind, name, details: null, cost: null }]);
    else onChange(value.filter((m) => !(m.kind === kind && m.name === name)));
  }

  function update(index: number, patch: Partial<DeliveryMethod>) {
    onChange(value.map((m, i) => (i === index ? { ...m, ...patch } : m)));
  }

  function addCustom() {
    onChange([...value, { kind: "otro", name: "", details: null, cost: null }]);
  }

  const parseCost = (text: string) => (text === "" ? null : Number(text));

  return (
    <div className="stack">
      {PRESETS.map((preset) => {
        const item = value.find((m) => m.kind === preset.kind && m.name === preset.name);
        const index = item ? value.indexOf(item) : -1;
        return (
          <div key={preset.kind} className={item ? "delivery-row on" : "delivery-row"}>
            <label className="check">
              <input
                type="checkbox"
                checked={Boolean(item)}
                onChange={(e) => toggle(preset.kind, preset.name, e.target.checked)}
                aria-label={preset.name}
              />
            </label>
            <input className="input" value={preset.name} readOnly aria-label="Nombre" />
            <input
              className="input"
              placeholder="Zonas, condiciones, tiempos"
              maxLength={DETAILS_MAX}
              value={item?.details ?? ""}
              disabled={!item}
              onChange={(e) => update(index, { details: e.target.value })}
            />
            <input
              className="input input-cost"
              type="number"
              min={0}
              step="0.01"
              placeholder="Costo $"
              value={item?.cost ?? ""}
              disabled={!item}
              onChange={(e) => update(index, { cost: parseCost(e.target.value) })}
            />
          </div>
        );
      })}

      {value.map((method, index) =>
        method.kind === "otro" ? (
          <div key={`otro-${index}`} className="delivery-row on">
            <span className="check" aria-hidden="true" />
            <input
              className="input"
              placeholder="Otro (nombre)"
              maxLength={NAME_MAX}
              value={method.name}
              onChange={(e) => update(index, { name: e.target.value })}
            />
            <input
              className="input"
              placeholder="Zonas, condiciones, tiempos"
              maxLength={DETAILS_MAX}
              value={method.details ?? ""}
              onChange={(e) => update(index, { details: e.target.value })}
            />
            <input
              className="input input-cost"
              type="number"
              min={0}
              step="0.01"
              placeholder="Costo $"
              value={method.cost ?? ""}
              onChange={(e) => update(index, { cost: parseCost(e.target.value) })}
            />
            <button
              type="button"
              className="btn-icon"
              aria-label="Quitar esta forma de entrega"
              onClick={() => onChange(value.filter((_, i) => i !== index))}
            >
              <Icon name="close" size={18} />
            </button>
          </div>
        ) : null,
      )}

      <div>
        <Button variant="secondary" icon="plus" onClick={addCustom}>
          Agregar otra
        </Button>
      </div>
    </div>
  );
}
