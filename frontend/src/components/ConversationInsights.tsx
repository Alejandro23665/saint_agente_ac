import type { Conversation } from "../api/types";
import { dateTime } from "../lib/format";

const SENTIMENT = { positive: "Positivo", neutral: "Neutral", negative: "Negativo" };

function confidence(value: number | null): string {
  return value === null ? "" : ` · ${Math.round(value * 100)} % de confianza`;
}

export function ConversationInsights({ conversation }: { conversation: Conversation }) {
  const analysis = conversation.intelligence;
  if (!analysis && !conversation.analysis_pending) return null;

  return (
    <section className="pane-info-section conversation-insights" aria-label="Análisis de la conversación">
      <h4>Análisis de la conversación</h4>
      {conversation.analysis_pending && <small role="status">Actualizando análisis…</small>}
      {analysis && (
        <>
          <small>
            {analysis.source === "model" ? "Inferencias de IA" : "Revisión de señales explícitas"} · {dateTime(analysis.updated_at)}
          </small>
          <dl className="kv-list">
            <div>
              <dt>Intención</dt>
              <dd>{analysis.intent_label}{confidence(analysis.intent_confidence)}</dd>
            </div>
            <div>
              <dt>Sentimiento</dt>
              <dd>
                {analysis.sentiment_confidence === null ? "Sin estimación" :
                  `${SENTIMENT[analysis.sentiment]}${confidence(analysis.sentiment_confidence)}`}
              </dd>
            </div>
          </dl>
          {analysis.automated_detected && <p>Se detectó un aviso automatizado del otro contacto.</p>}
          {analysis.summary && (
            <div>
              <h5>Resumen</h5>
              <p>{analysis.summary}</p>
            </div>
          )}
          {([
            ["Necesidades expresadas", analysis.needs],
            ["Preguntas pendientes", analysis.open_questions],
            ["Posibles oportunidades", analysis.opportunities],
            ["Señales para revisión humana", analysis.escalation_signals],
          ] as const).map(([label, entries]) => entries.length > 0 && (
            <div key={label}>
              <h5>{label}</h5>
              <ul>{entries.map((entry, index) => <li key={index}>{entry}</li>)}</ul>
            </div>
          ))}
        </>
      )}
    </section>
  );
}
