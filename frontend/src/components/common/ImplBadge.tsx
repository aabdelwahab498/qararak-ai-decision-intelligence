import { useI18n } from "@/i18n";
import { cn } from "@/lib/utils";
import type { ImplStatus } from "@/lib/dev-status";
import type { IntegrationState } from "@/types/platform";

const IMPL: Record<ImplStatus, string> = {
  implemented_frontend: "bg-primary/10 text-primary",
  planned: "bg-muted text-muted-foreground",
  verified: "bg-success/15 text-success",
};
const INTEG: Record<IntegrationState, string> = {
  not_configured: "bg-muted text-muted-foreground",
  configured: "bg-secondary text-secondary-foreground",
  connected: "bg-primary/10 text-primary",
  tested: "bg-success/15 text-success",
  failed: "bg-destructive/10 text-destructive",
};

export function ImplBadge({ status }: { status: ImplStatus }) {
  const { t } = useI18n();
  return <span className={cn("inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium", IMPL[status])}>{t(`dev.statuses.${status}`)}</span>;
}

export function IntegrationBadge({ state }: { state: IntegrationState }) {
  const { t } = useI18n();
  return <span className={cn("inline-flex whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium", INTEG[state])}>{t(`dev.integrationStatuses.${state}`)}</span>;
}
