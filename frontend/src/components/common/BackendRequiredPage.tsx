import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { Link } from "@tanstack/react-router";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, PageHeader } from "./ui-states";
import { isApiConfigured } from "@/lib/api/client";
import { useI18n } from "@/i18n";

/** Shared scaffold for workspaces whose data comes only from the backend. */
export function BackendRequiredPage({ ns, icon, children }: { ns: "comparison" | "risks" | "evidenceLib"; icon: LucideIcon; children?: ReactNode }) {
  const { t, dict } = useI18n();
  return (
    <div className="space-y-6">
      <PageHeader title={t(`${ns}.title`)} description={t(`${ns}.description`)} />
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">{t("backendPages.planned")}</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {dict[ns].columns.map((c) => (
            <span key={c} className="rounded-md border bg-muted/50 px-2 py-1 text-xs text-muted-foreground">{c}</span>
          ))}
        </CardContent>
      </Card>
      <EmptyState
        icon={icon}
        title={t(`${ns}.emptyTitle`)}
        description={`${t(`${ns}.emptyText`)} ${isApiConfigured() ? "" : t("backendPages.notConnected")}`}
        action={
          <Button asChild variant="outline">
            <Link to="/analyses/new">{t("common.startAnalysis")}</Link>
          </Button>
        }
      />
      {children}
    </div>
  );
}
