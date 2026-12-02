import type { PaymentKind, PaymentMethod } from "../api/types";

const OPTIONS: { kind: PaymentKind; label: string }[] = [
  { kind: "pago_movil", label: "Pago Móvil" },
  { kind: "transferencia", label: "Transferencia bancaria" },
  { kind: "zelle", label: "Zelle" },
  { kind: "efectivo_usd", label: "Efectivo en dólares" },
  { kind: "efectivo_bs", label: "Efectivo en bolívares" },
  { kind: "punto_venta", label: "Punto de venta" },
  { kind: "binance", label: "Binance Pay" },
  { kind: "paypal", label: "PayPal" },
  { kind: "otro", label: "Otro" },
];

const LABEL_MAX = 60;
const DETAILS_MAX = 200;

interface Props {
  value: PaymentMethod[];
  onChange: (methods: PaymentMethod[]) => void;
}

/** Métodos de pago: se marcan los que se aceptan y se escribe el nombre visible y los datos. */
export function PaymentMethodsEditor({ value, onChange }: Props) {
  const selected = new Map(value.map((m) => [m.kind, m]));

  function toggle(kind: PaymentKind, on: boolean) {
    if (on) onChange([...value, { kind, label: null, details: null }]);
    else onChange(value.filter((m) => m.kind !== kind));
  }

  function update(kind: PaymentKind, patch: Partial<PaymentMethod>) {
    onChange(value.map((m) => (m.kind === kind ? { ...m, ...patch } : m)));
  }

  return (
    <div className="method-grid">
      {OPTIONS.map((option) => {
        const item = selected.get(option.kind);
        return (
          <div key={option.kind} className={item ? "method-card on" : "method-card"}>
            <label className="check">
              <input
                type="checkbox"
                checked={Boolean(item)}
                onChange={(e) => toggle(option.kind, e.target.checked)}
              />
              <strong>{option.label}</strong>
            </label>
            {item && (
              <div className="stack stack-tight">
                <input
                  className="input"
                  placeholder={`Nombre visible (ej. ${option.label} Banesco)`}
                  maxLength={LABEL_MAX}
                  value={item.label ?? ""}
                  onChange={(e) => update(option.kind, { label: e.target.value })}
                />
                <input
                  className="input"
                  placeholder="Datos para pagar (banco, cédula, teléfono…)"
                  maxLength={DETAILS_MAX}
                  value={item.details ?? ""}
                  onChange={(e) => update(option.kind, { details: e.target.value })}
                />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
