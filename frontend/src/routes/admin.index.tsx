import { createFileRoute, Link } from "@tanstack/react-router";
import { ShieldAlert } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/common/ui-states";
import { IntegrationBadge } from "@/components/common/ImplBadge";
import { useIntegrations } from "@/features/dev/useIntegrations";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";
import { NAV_GROUPS } from "@/components/layout/nav";

export const Route = createFileRoute("/admin/")({
  head: () => pageHead("Admin Dashboard", "Administrator overview of users, agents, workflows, evaluations, integrations, and audit events."),
  component: Admin,
});

const CARDS = [
  { key: "platform", to: "/dev" },
  { key: "users", to: "/admin/users" },
  { key: "agents", to: "/agents" },
  { key: "workflows", to: "/agents/workflows" },
  { key: "executions", to: "/agents/activity" },
  { key: "evaluations", to: "/agents/evaluation" },
  { key: "audit", to: "/admin/audit" },
  { key: "config", to: "/settings" },
] as const;

function Admin() {
  const { t, dict } = useI18n();
  const backend = useIntegrations()[0]!;
  return (
    <div className="space-y-6">
      <PageHeader title={t("admin.title")} description={t("admin.description")} />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <Card className="border-primary/30">
          <CardHeader className="pb-2"><CardTitle className="text-sm">{t("admin.cards.integrations")}</CardTitle></CardHeader>
          <CardContent className="flex items-center justify-between gap-2">
            <span className="text-xs text-muted-foreground">{t("dev.integrationNames.backend")}</span>
            <IntegrationBadge state={backend.state} />
          </CardContent>
        </Card>
        {CARDS.map((c) => (
          <Card key={c.key}>
            <CardHeader className="pb-2"><CardTitle className="text-sm">{t(`admin.cards.${c.key}`)}</CardTitle></CardHeader>
            <CardContent className="flex items-center justify-between gap-2">
              <span className="text-xs text-muted-foreground">{t("admin.noData")}</span>
              <Button asChild variant="ghost" size="sm"><Link to={c.to}>{t("admin.open")}</Link></Button>
            </CardContent>
          </Card>
        ))}
      </div>
      {NAV_GROUPS.filter((g) => g.label === "navGroups.ai" || g.label === "navGroups.dev").map((g) => (
        <Card key={g.label}>
          <CardHeader className="pb-2"><CardTitle className="text-sm">{t(g.label)}</CardTitle></CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
            {g.items.map((i) => (
              <Button key={i.to} asChild variant="outline" className="justify-start">
                <Link to={i.to}><i.icon className="h-4 w-4" /> {t(i.label)}</Link>
              </Button>
            ))}
          </CardContent>
        </Card>
      ))}
      <Card className="border-warning/40">
        <CardHeader className="flex-row items-center gap-2 space-y-0"><ShieldAlert className="h-4 w-4 text-warning" /><CardTitle className="text-sm">{t("admin.securityTitle")}</CardTitle></CardHeader>
        <CardContent>
          <ul className="list-disc space-y-1 ps-5 text-sm text-muted-foreground">{dict.admin.security.map((s) => <li key={s}>{s}</li>)}</ul>
        </CardContent>
      </Card>
    </div>
  );
}
