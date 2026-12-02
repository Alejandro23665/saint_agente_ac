import { useState } from "react";

import { agentApi } from "../api/agent";
import { Alert } from "../components/Alert";
import { AgentEditor } from "../components/AgentEditor";
import { AgentSimulator } from "../components/AgentSimulator";
import { Button } from "../components/Button";
import { Spinner } from "../components/Feedback";
import { VersionHistory } from "../components/VersionHistory";
import { useDashboardRefresh } from "../layout/dashboard";
import { useResource } from "../lib/useResource";

export function AgentPage() {
  const refreshDashboard = useDashboardRefresh();
  const agent = useResource(agentApi.get);
  const versions = useResource(agentApi.versions);
  const [simOpen, setSimOpen] = useState(false);

  return (
    <main className="page">
      <div className="page-head page-head-row">
        <div>
          <h1>Personalidad</h1>
          <p>Cómo habla y se comporta tu agente de IA: su nombre, tono e instrucciones.</p>
        </div>
        {agent.data && (
          <Button variant="secondary" icon="bot" onClick={() => setSimOpen(true)}>
            Probar agente
          </Button>
        )}
      </div>

      {agent.error && !agent.data && (
        <Alert kind="error" title="No pudimos cargar el agente">
          {agent.error}{" "}
          <button type="button" className="link-button" onClick={() => void agent.reload()}>
            Reintentar
          </button>
        </Alert>
      )}
      {agent.loading ? (
        <div className="center-box">
          <Spinner label="Cargando el agente" size={28} />
        </div>
      ) : (
        agent.data && (
          // Al guardar o volver a una versión, el editor se rehace con lo nuevo.
          <AgentEditor
            key={`${agent.data.version}-${agent.data.updated_at}`}
            agent={agent.data}
            onSaved={(saved) => {
              agent.setData(saved);
              void versions.reload();
              refreshDashboard(["agent"]);
            }}
          />
        )
      )}

      {agent.data && (
        <VersionHistory
          versions={versions}
          canEdit={agent.data.can_edit}
          onRestored={(restored) => {
            agent.setData(restored);
            void versions.reload();
            refreshDashboard(["agent"]);
          }}
        />
      )}

      {agent.data && (
        <AgentSimulator
          open={simOpen}
          agentName={agent.data.name}
          onClose={() => setSimOpen(false)}
        />
      )}

    </main>
  );
}
