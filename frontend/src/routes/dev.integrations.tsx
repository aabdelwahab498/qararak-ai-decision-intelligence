import { createFileRoute } from "@tanstack/react-router";
import { Card, CardContent } from "@/components/ui/card";
import { PageHeader } from "@/components/common/ui-states";
import { IntegrationBadge } from "@/components/common/ImplBadge";
import { useIntegrations } from "@/features/dev/useIntegrations";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";

export const Route = createFileRoute("/dev/integrations")({
  head: () => pageHead("Integration Status", "Verified status of backend, database, authentication, AI provider, and document-processing integrations."),
  component: Integrations,
});

function Integrations() {
  const { t } = useI18n();
  const list = useIntegrations();
  return (
    <div className="space-y-6">
      <PageHeader title={t("dev.integrationsTitle")} description={t("dev.integrationsDesc")} />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {list.map((i) => (
          <Card key={i.key}>
            <CardContent className="flex items-center justify-between gap-3 p-5">
              <p className="text-sm font-medium">{t(`dev.integrationNames.${i.key}`)}</p>
              <IntegrationBadge state={i.state} />
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
