import { useBackendState } from "@/components/layout/BackendStatus";
import type { IntegrationState } from "@/types/platform";

export type IntegrationKey = "backend" | "database" | "auth" | "ai" | "documents" | "orchestration";

/**
 * Integration states. Only the backend has a real check (a request to the
 * proposed list endpoint). It is never reported as "tested" — no test suite exists.
 * Everything else is "not_configured" until the backend reports otherwise.
 */
export function useIntegrations(): { key: IntegrationKey; state: IntegrationState }[] {
  const b = useBackendState();
  const backend: IntegrationState = b === "not_configured" ? "not_configured" : b === "connected" || b === "auth" ? "connected" : b === "unavailable" ? "failed" : "configured";
  return [
    { key: "backend", state: backend },
    { key: "database", state: "not_configured" },
    { key: "auth", state: "not_configured" },
    { key: "ai", state: "not_configured" },
    { key: "documents", state: "not_configured" },
    { key: "orchestration", state: "not_configured" },
  ];
}
