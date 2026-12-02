import { Icon } from "./Icon";

export interface Step {
  key: string;
  label: string;
}

/** Barra de pasos del asistente de registro: "Paso X de N" con lo ya hecho en verde. */
export function Stepper({ steps, current }: { steps: Step[]; current: number }) {
  return (
    <ol className="stepper" aria-label={`Paso ${current + 1} de ${steps.length}`}>
      {steps.map((step, index) => {
        const state = index < current ? "done" : index === current ? "current" : "todo";
        return (
          <li
            key={step.key}
            className={`step step-${state}`}
            aria-current={index === current ? "step" : undefined}
          >
            <span className="step-dot" aria-hidden="true">
              {index < current ? <Icon name="check" size={16} /> : index + 1}
            </span>
            <span className="step-label">{step.label}</span>
          </li>
        );
      })}
    </ol>
  );
}
