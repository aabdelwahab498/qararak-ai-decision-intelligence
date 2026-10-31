import { createFileRoute } from "@tanstack/react-router";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/common/ui-states";
import { RELEASES } from "@/lib/dev-status";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";

export const Route = createFileRoute("/dev/releases")({
  head: () => pageHead("Release Notes", "Documented frontend changes and version history."),
  component: Releases,
});

function Releases() {
  const { t, locale, formatDate } = useI18n();
  return (
    <div className="space-y-6">
      <PageHeader title={t("dev.releasesTitle")} description={t("dev.releasesDesc")} />
      <ol className="space-y-4 border-s-2 border-primary/30 ps-6">
        {RELEASES.map((r) => (
          <li key={r.version}>
            <Card>
              <CardHeader className="flex-row items-baseline justify-between gap-2 space-y-0 pb-2">
                <CardTitle className="font-mono text-base" dir="ltr">v{r.version}</CardTitle>
                <span className="text-xs text-muted-foreground">{formatDate(r.date)}</span>
              </CardHeader>
              <CardContent>
                <ul className="list-disc space-y-1 ps-5 text-sm text-muted-foreground">
                  {(locale === "ar" ? r.items.ar : r.items.en).map((it) => <li key={it}>{it}</li>)}
                </ul>
              </CardContent>
            </Card>
          </li>
        ))}
      </ol>
    </div>
  );
}
