import { createFileRoute } from "@tanstack/react-router";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { PageHeader } from "@/components/common/ui-states";
import { useI18n } from "@/i18n";

export const Route = createFileRoute("/methodology")({
  head: () => ({
    meta: [
      { title: "Research Methodology — AI Decision Intelligence Platform" },
      { name: "description", content: "The eight-stage explainable decision-support methodology, from problem definition to human review." },
      { property: "og:title", content: "Research Methodology — AI Decision Intelligence Platform" },
      { property: "og:description", content: "The eight-stage explainable decision-support methodology, from problem definition to human review." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Methodology,
});

function Methodology() {
  const { t, dict } = useI18n();
  return (
    <div className="space-y-8">
      <PageHeader title={t("methodology.title")} description={t("methodology.description")} actions={<Badge variant="outline">{t("common.conceptual")}</Badge>} />
      <ol className="grid gap-4 md:grid-cols-2">
        {dict.methodology.steps.map((s, i) => (
          <li key={i}>
            <Card className="h-full">
              <CardHeader className="flex-row items-center gap-3 space-y-0">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-primary/10 font-mono text-sm text-primary">{i + 1}</span>
                <CardTitle className="text-base">{s.title}</CardTitle>
              </CardHeader>
              <CardContent className="text-sm text-muted-foreground">{s.text}</CardContent>
            </Card>
          </li>
        ))}
      </ol>
      <Card>
        <CardHeader><CardTitle className="text-base">{t("methodology.techniquesTitle")}</CardTitle></CardHeader>
        <CardContent className="space-y-2 text-sm text-muted-foreground">
          <p><strong className="text-foreground" dir="ltr">AHP</strong> {t("methodology.ahp")}</p>
          <p><strong className="text-foreground" dir="ltr">TOPSIS</strong> {t("methodology.topsis")}</p>
          <p>{t("methodology.techniquesNote")}</p>
        </CardContent>
      </Card>
      <div className="grid gap-4 md:grid-cols-3">
        {dict.methodology.placeholders.map((p) => (
          <div key={p} className="rounded-lg border border-dashed p-6 text-center">
            <p className="text-sm font-medium">{p}</p>
            <p className="mt-1 text-xs text-muted-foreground">{t("methodology.placeholderText")}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
