import { ReplyDrafts } from "../components/ReplyDrafts";
import { useAuth } from "../auth/session";
import { Workspace } from "../simple/Workspace";
import { SimpleLayout } from "../simple/SimpleLayout";
import { DashboardProvider } from "./dashboard";

export function AppLayout() {
  const { session } = useAuth();
  if (!session?.active_tenant) return null;
  return (
    <DashboardProvider key={session.user.id + ":" + session.active_tenant.id} tenantId={session.active_tenant.id}>
      <Workspace>
        <ReplyDrafts>
          <SimpleLayout />
        </ReplyDrafts>
      </Workspace>
    </DashboardProvider>
  );
}
