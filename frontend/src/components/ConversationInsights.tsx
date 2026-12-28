import { useState } from "react";

import type { Conversation } from "../api/types";
import { dateTime } from "../lib/format";
import { Icon } from "./Icon";

const SENTIMENT = { positive: "Positivo", neutral: "Neutral", negative: "Negativo" };

function confidence(value: number | null): string {
  return value === null ? "" : ` · ${Math.round(value * 100)} % de confianza`;
}

export function ConversationInsights({ conversation }: {
  conversation: Pick<Conversation, "intelligence" | "analysis_pending">;
}) {
  const [view, setView] = useState("overview");
  const [summaryOpen, setSummaryOpen] = useState(false);
  const analysis = conversation.intelligence;
  if (!analysis && !conversation.analysis_pending) return null;
  const groups = analysis ? [
    { id: "needs", tab: "Necesidades", title: "Necesidades expresadas", icon: "userCheck", items: analysis.needs },
    { id: "questions", tab: "Pendientes", title: "Preguntas pendientes", icon: "clock", items: analysis.open_questions },
    { id: "opportunities", tab: "Oportunidades", title: "Posibles oportunidades", icon: "sparkles", items: analysis.opportunities },
    { id: "signals", tab: "Señales", title: "Señales para revisión humana", icon: "alertTriangle", items: analysis.escalation_signals },
  ] as const : [];
  const selected = groups.find((group) => group.id === view);
  const summary = analysis?.summary ?? "";
  const longSummary = summary.length > 220;

  return (
    <section className="pane-info-section conversation-insights" aria-label="Análisis de la conversación">
      <div className="insights-heading">
        <h4>Análisis de la conversación</h4>
        {analysis && <small className="insights-caption" title={dateTime(analysis.updated_at)}>
          {analysis.source === "model" ? "Inferencias de IA" : "Señales explícitas"}
        </small>}
      </div>
      {conversation.analysis_pending && <small role="status">Actualizando análisis…</small>}
      {analysis && (
        <>
          <dl className="insights-classification">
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
          {analysis.automated_detected && <small>Se detectó un aviso automatizado.</small>}
          <div className="insights-tabs" role="group" aria-label="Secciones del análisis">
            <button type="button" aria-pressed={view === "overview"} onClick={() => setView("overview")}>Resumen</button>
            {groups.filter((group) => group.id !== "signals" || group.items.length).map((group) => (
              <button type="button" key={group.id} aria-pressed={view === group.id} onClick={() => setView(group.id)}>
                {group.tab}<span>{group.items.length}</span>
              </button>
            ))}
          </div>
          {!selected && summary && (
            <div className="insights-summary">
              <h5>Resumen</h5>
              <p>{longSummary && !summaryOpen ? `${summary.slice(0, 220).trimEnd()}…` : summary}</p>
              {longSummary && (
                <button className="link-button insights-summary-more" type="button" aria-expanded={summaryOpen}
                  onClick={() => setSummaryOpen((current) => !current)}>
                  {summaryOpen ? "Ver menos" : "Ver resumen completo"}
                </button>
              )}
            </div>
          )}
          <div className="insights-grid">
            {(selected ? [selected] : groups.filter((group) => group.items.length)).map((group) => (
              <div key={group.id} className={selected ? "insights-card insights-card-full" : "insights-card"}>
                <h5><Icon name={group.icon} size={14} />{group.title}</h5>
                {group.items.length ? (
                  selected ? <ul>{group.items.map((entry, index) => <li key={index}>{entry}</li>)}</ul>
                    : <p className="insights-preview">{group.items[0]}</p>
                ) : <p>Aún no hay elementos en esta sección.</p>}
              </div>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
