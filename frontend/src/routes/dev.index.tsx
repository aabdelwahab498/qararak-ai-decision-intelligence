import { createFileRoute } from "@tanstack/react-router";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/common/ui-states";
import { ImplBadge } from "@/components/common/ImplBadge";
import { ARCH_LAYERS, COMPONENT_INVENTORY } from "@/lib/dev-status";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";

export const Route = createFileRoute("/dev/")({
  head: () => pageHead("Development Overview", "Project architecture, component inventory, and implementation status."),
  component: DevOverview,
});

function DevOverview() {
  const { t } = useI18n();
  return (
    <div className="space-y-6">
      <PageHeader title={t("dev.overviewTitle")} description={t("dev.overviewDesc")} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-sm">{t("dev.inventoryTitle")}</CardTitle></CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader><TableRow><TableHead className="text-start">{t("dev.area")}</TableHead><TableHead className="text-start">{t("dev.status")}</TableHead></TableRow></TableHeader>
              <TableBody>
                {COMPONENT_INVENTORY.map((c) => (
                  <TableRow key={c.area}><TableCell dir="ltr" className="text-start text-xs">{c.area}</TableCell><TableCell><ImplBadge status={c.status} /></TableCell></TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-sm">{t("dev.archTitle")}</CardTitle></CardHeader>
          <CardContent className="space-y-2">
            {ARCH_LAYERS.map((l) => (
              <div key={l.key} className="flex items-center justify-between gap-2 rounded-sm border px-3 py-2 text-sm">
                <span dir="ltr">{l.name}</span>
                <ImplBadge status={l.status} />
              </div>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
