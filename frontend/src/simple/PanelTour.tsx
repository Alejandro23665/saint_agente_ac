import { useEffect, useState } from "react";
import { createPortal } from "react-dom";

import { Button } from "../components/Button";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";

interface TourStep {
  id: string;
  target?: string;
  icon: IconName;
  title: string;
  description: string;
  tip?: string;
}

const TOUR_STEPS: TourStep[] = [
  {
    id: "welcome",
    icon: "sparkles",
    title: "¡Bienvenido a tu panel de Sainti!",
    description:
      "Te mostramos en menos de 1 minuto cómo está estructurado tu panel para que sepas exactamente para qué sirve cada sección.",
    tip: "Puedes omitir esta guía en cualquier momento si ya conoces el panel.",
  },
  {
    id: "status",
    target: "status",
    icon: "activity",
    title: "Estado de tu agente en vivo",
    description:
      "Esta tarjeta te muestra si tu agente está en línea, en pausa o pendiente por conectar un canal. Al hacer clic vas directo a revisarlo o activarlo.",
  },
  {
    id: "actions",
    target: "actions",
    icon: "layers",
    title: "Tus herramientas principales",
    description:
      "Aquí tienes los accesos directos del día a día: Conversaciones (bandeja de chats), Catálogo de productos, Horarios de atención, configuración de Mi agente y la sección de Ayuda.",
  },
  {
    id: "ask",
    target: "ask",
    icon: "chat",
    title: "¿Necesitas hacer algo rápido?",
    description:
      "Escribe lo que buscas en «Pregúntale a Saint» (por ejemplo: conectar canales, cambiar precios o ver tu consumo) y te llevará directo a la pantalla correcta.",
  },
  {
    id: "header",
    target: "header",
    icon: "bell",
    title: "Alertas, perfil y ajustes",
    description:
      "En la barra superior verás la campana de notificaciones (chats que piden ayuda humana o avisos de canales) y tu perfil para gestionar los ajustes de tu cuenta.",
  },
];

interface HighlightRect {
  top: number;
  left: number;
  width: number;
  height: number;
}

export function PanelTour({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const [stepIndex, setStepIndex] = useState(0);
  const [rect, setRect] = useState<HighlightRect | null>(null);

  const step = TOUR_STEPS[stepIndex];
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  useEffect(() => {
    if (!open) return;
    setStepIndex(0);
  }, [open]);

  useEffect(() => {
    if (!open) return;

    function updatePosition() {
      if (!step.target) {
        setRect(null);
        return;
      }
      const el = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      if (!el) {
        setRect(null);
        return;
      }
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) {
        setRect(null);
        return;
      }
      const pad = 8;
      setRect({
        top: Math.max(8, r.top - pad),
        left: Math.max(8, r.left - pad),
        width: Math.min(window.innerWidth - 16, r.width + pad * 2),
        height: r.height + pad * 2,
      });
    }

    if (step.target) {
      const el = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      el?.scrollIntoView({ behavior: "smooth", block: "center" });
    }

    updatePosition();
    const timer = window.setTimeout(updatePosition, 260);
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open, step.target]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") {
        onClose();
      } else if (e.key === "ArrowRight") {
        if (isLast) onClose();
        else setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1));
      } else if (e.key === "ArrowLeft" && !isFirst) {
        setStepIndex((i) => Math.max(0, i - 1));
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, isFirst, isLast, onClose]);

  if (!open) return null;

  return createPortal(
    <div className="panel-tour-root" role="dialog" aria-modal="true" aria-labelledby="panel-tour-title">
      <div className="panel-tour-backdrop" onClick={onClose} />

      {rect && (
        <div
          className="panel-tour-spotlight"
          style={{
            top: rect.top,
            left: rect.left,
            width: rect.width,
            height: rect.height,
          }}
        />
      )}

      <div className={`panel-tour-card${rect ? " anchored" : ""}`}>
        <div className="panel-tour-head">
          <div className="panel-tour-badge">
            <Icon name={step.icon} size={15} />
            <span>
              Guía del panel · Paso {stepIndex + 1} de {TOUR_STEPS.length}
            </span>
          </div>
          <button
            type="button"
            className="panel-tour-close"
            onClick={onClose}
            aria-label="Cerrar guía"
          >
            <Icon name="close" size={16} />
          </button>
        </div>

        <h2 id="panel-tour-title" className="panel-tour-title">
          {step.title}
        </h2>
        <p className="panel-tour-desc">{step.description}</p>
        {step.tip && <p className="panel-tour-tip">{step.tip}</p>}

        <div className="panel-tour-dots" aria-hidden="true">
          {TOUR_STEPS.map((s, idx) => (
            <span
              key={s.id}
              className={`panel-tour-dot${idx === stepIndex ? " active" : ""}${idx < stepIndex ? " done" : ""}`}
            />
          ))}
        </div>

        <div className="panel-tour-foot">
          <button type="button" className="panel-tour-skip" onClick={onClose}>
            Omitir guía
          </button>
          <div className="panel-tour-nav">
            {!isFirst && (
              <Button
                variant="secondary"
                small
                onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
              >
                Anterior
              </Button>
            )}
            <Button
              variant="primary"
              small
              onClick={() => {
                if (isLast) onClose();
                else setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1));
              }}
            >
              {isLast ? "¡Entendido, empezar!" : "Siguiente"}
            </Button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
}
