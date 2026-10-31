import { useQuery } from "@tanstack/react-query";
import { analysesQueries } from "@/lib/api/analyses";
import { ApiError, isApiConfigured } from "@/lib/api/client";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { useI18n } from "@/i18n";
import { cn } from "@/lib/utils";

export type BackendState = "not_configured" | "checking" | "auth" | "unavailable" | "connected";

export function useBackendState(): BackendState {
  const configured = isApiConfigured();
  const q = useQuery(analysesQueries.list());
  if (!configured) return "not_configured";
  if (q.isPending) return "checking";
  if (q.isError) {
    const kind = q.error instanceof ApiError ? q.error.kind : "unknown";
    return kind === "unauthorized" || kind === "forbidden" ? "auth" : "unavailable";
  }
  return "connected";
}

const DOT: Record<BackendState, string> = {
  not_configured: "bg-muted-foreground",
  checking: "bg-warning animate-pulse",
  auth: "bg-warning",
  unavailable: "bg-destructive",
  connected: "bg-success",
};

export function BackendStatus() {
  const state = useBackendState();
  const { t } = useI18n();
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="hidden items-center gap-2 whitespace-nowrap rounded-full border px-3 py-1 text-xs text-muted-foreground md:inline-flex" role="status">
          <span className={cn("h-2 w-2 rounded-full", DOT[state])} aria-hidden />
          {t(`backend.${state}`)}
        </span>
      </TooltipTrigger>
      <TooltipContent>{t("backend.tooltip")}</TooltipContent>
    </Tooltip>
  );
}
