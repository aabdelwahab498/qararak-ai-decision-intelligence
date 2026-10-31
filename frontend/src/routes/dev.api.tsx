import { createFileRoute } from "@tanstack/react-router";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { PageHeader } from "@/components/common/ui-states";
import { API_CONTRACT } from "@/lib/api/platform";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";

export const Route = createFileRoute("/dev/api")({
  head: () => pageHead("API Contract", "Proposed FastAPI endpoints, schemas, and authentication requirements. None confirmed yet."),
  component: ApiContract,
});

function ApiContract() {
  const { t } = useI18n();
  const confirmed = API_CONTRACT.filter((e) => e.status === "confirmed");
  return (
    <div className="space-y-6">
      <PageHeader title={t("dev.apiTitle")} description={t("dev.apiDesc")} />
      <Card className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="text-start">{t("dev.method")}</TableHead>
              <TableHead className="text-start">{t("dev.path")}</TableHead>
              <TableHead className="text-start">{t("dev.purpose")}</TableHead>
              <TableHead className="text-start">{t("dev.auth")}</TableHead>
              <TableHead className="text-start">{t("dev.status")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {API_CONTRACT.filter((e) => e.status === "proposed").map((e) => (
              <TableRow key={e.method + e.path}>
                <TableCell className="font-mono text-xs font-semibold" dir="ltr">{e.method}</TableCell>
                <TableCell className="font-mono text-xs" dir="ltr">{e.path}</TableCell>
                <TableCell className="text-xs text-muted-foreground" dir="ltr">{e.purpose}</TableCell>
                <TableCell className="text-xs">{t("dev.authValue")}</TableCell>
                <TableCell><span className="rounded-full bg-muted px-2 py-0.5 text-xs">{t("dev.proposed")}</span></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
      <Card>
        <CardHeader><CardTitle className="text-sm">{t("dev.confirmedTitle")}</CardTitle></CardHeader>
        <CardContent className="text-sm text-muted-foreground">{confirmed.length === 0 ? t("dev.confirmedNone") : confirmed.map((e) => <p key={e.path} dir="ltr" className="font-mono text-xs">{e.method} {e.path}</p>)}</CardContent>
      </Card>
    </div>
  );
}
