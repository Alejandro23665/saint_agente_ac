import { useAuth } from "../auth/session";
import { SimpleLayout } from "../simple/SimpleLayout";
import { DashboardProvider } from "./dashboard";

export function AppLayout() {
  const { session } = useAuth();
  if (!session?.active_tenant) return null;
  return (
    <DashboardProvider tenantId={session.active_tenant.id}>
      <SimpleLayout />
    </DashboardProvider>
  );
}
