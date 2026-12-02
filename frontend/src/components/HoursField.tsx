import { useMemo } from "react";

import type { DayKey } from "../api/types";
import { copyDay, DAYS, DEFAULT_RANGE, MAX_RANGES, validateDraft } from "../lib/hours";
import type { Draft } from "../lib/hours";
import { Icon } from "./Icon";

interface Props {
  value: Draft;
  onChange: (draft: Draft) => void;
}

/**
 * Horario de atención dentro del asistente de registro. Es obligatorio: al menos un día
 * abierto. Reusa las mismas reglas del panel (lib/hours): hasta 3 tramos por día, el cierre
 * después de la apertura y sin tramos que se pisen.
 */
export function HoursField({ value, onChange }: Props) {
  const errors = useMemo(() => validateDraft(value), [value]);

  function change(day: DayKey, ranges: Draft[DayKey]) {
    onChange({ ...value, [day]: ranges });
  }

  return (
    <ul className="week">
      {DAYS.map(({ key, label }) => {
        const ranges = value[key];
        const open = ranges.length > 0;
        return (
          <li key={key} className="day-row">
            <label className="day-name check" htmlFor={`reg-dia-${key}`}>
              <input
                id={`reg-dia-${key}`}
                type="checkbox"
                role="switch"
                aria-label={`${label} abierto`}
                checked={open}
                onChange={(e) => change(key, e.target.checked ? [{ ...DEFAULT_RANGE }] : [])}
              />
              <strong>{label}</strong>
            </label>

            <div className="day-ranges">
              {!open && <span className="muted">Cerrado</span>}
              {ranges.map((range, index) => (
                <div key={index} className="range">
                  <input
                    type="time"
                    className="input input-time"
                    aria-label={`${label}, tramo ${index + 1}, abre`}
                    value={range.start}
                    onChange={(e) =>
                      change(
                        key,
                        ranges.map((r, i) => (i === index ? { ...r, start: e.target.value } : r)),
                      )
                    }
                  />
                  <span aria-hidden="true">a</span>
                  <input
                    type="time"
                    className="input input-time"
                    aria-label={`${label}, tramo ${index + 1}, cierra`}
                    value={range.end}
                    onChange={(e) =>
                      change(
                        key,
                        ranges.map((r, i) => (i === index ? { ...r, end: e.target.value } : r)),
                      )
                    }
                  />
                  {ranges.length > 1 && (
                    <button
                      type="button"
                      className="btn-icon"
                      aria-label={`Quitar el tramo ${index + 1} del ${label.toLowerCase()}`}
                      onClick={() => change(key, ranges.filter((_, i) => i !== index))}
                    >
                      <Icon name="close" size={18} />
                    </button>
                  )}
                </div>
              ))}
              {errors[key] && (
                <span className="field-error" role="alert">
                  {errors[key]}
                </span>
              )}
              {open && (
                <span className="day-tools">
                  {ranges.length < MAX_RANGES && (
                    <button
                      type="button"
                      className="link-button"
                      onClick={() =>
                        change(key, [
                          ...ranges,
                          { start: ranges[ranges.length - 1].end, end: "23:00" },
                        ])
                      }
                    >
                      Agregar tramo
                    </button>
                  )}
                  <button type="button" className="link-button" onClick={() => onChange(copyDay(value, key))}>
                    Copiar a todos los días
                  </button>
                </span>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
