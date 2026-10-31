import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { PageHeader } from "@/components/common/ui-states";
import { ContentLanguageSelect } from "@/features/analysis-wizard/steps";
import { DICTIONARIES, translate, useI18n } from "@/i18n";
import { CONTENT_LANGUAGES, type Locale } from "@/i18n/config";
import type { TKey } from "@/i18n/types";
import { ResearcherSources } from "@/features/comparison/ResearcherSources";
import { FileSearch } from "lucide-react";

export const Route = createFileRoute("/reports")({
  head: () => ({
    meta: [
      { title: "Reports — AI Decision Intelligence Platform" },
      { name: "description", content: "Report layout separating calculated results, AI explanations, translations, assumptions, and human decisions." },
      { property: "og:title", content: "Reports — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Report layout separating calculated results, AI explanations, translations, assumptions, and human decisions." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Reports,
});

type Prov = "user" | "calculation" | "ai" | "translation" | "human";
const SECTIONS: [TKey, Prov][] = [
  ["wizard.review.objective", "user"],
  ["nav.methodology", "calculation"],
  ["details.sections.evidence", "user"],
  ["details.sections.alternatives", "user"],
  ["details.sections.criteria", "user"],
  ["details.sections.results", "calculation"],
  ["details.sections.risk", "calculation"],
  ["nav.evidence", "translation"],
  ["details.sections.rationale", "ai"],
  ["details.sections.review", "human"],
];

const PROV_CLS: Record<Prov, string> = {
  user: "bg-secondary text-secondary-foreground",
  calculation: "bg-primary/10 text-primary",
  ai: "bg-insight/15 text-insight",
  translation: "bg-warning/15 text-warning-foreground dark:text-warning",
  human: "bg-success/15 text-success",
};

function Reports() {
  const { t, locale } = useI18n();
  const [reportLang, setReportLang] = useState<string>(locale);
  const meta = CONTENT_LANGUAGES.find((l) => l.code === reportLang);
  // Report labels come from the report language's dictionary, independent of UI language.
  const rDict = reportLang in DICTIONARIES ? DICTIONARIES[reportLang as Locale] : null;
  const rt = (k: TKey) => (rDict ? translate(rDict, k) : t(k));

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("reports.title")}
        description={t("reports.description")}
        actions={
          <Button disabled variant="outline" title={t("reports.exportTitle")}>
            <Download /> {t("reports.export")}
          </Button>
        }
      />
      <Card>
        <CardContent className="grid gap-4 pt-6 md:grid-cols-[260px_1fr] md:items-start">
          <div className="space-y-1.5">
            <Label htmlFor="report-lang">{t("reports.reportLanguage")}</Label>
            <ContentLanguageSelect id="report-lang" value={reportLang} onChange={(v) => setReportLang(v ?? locale)} />
          </div>
          <p className="text-xs text-muted-foreground">{t("reports.languageNote")}</p>
        </CardContent>
      </Card>
      {!rDict && <p className="rounded-md border border-warning/40 bg-warning/10 p-3 text-xs">{t("reports.languageUnavailable")}</p>}
      <Card lang={rDict ? reportLang : locale} dir={rDict ? meta?.dir : undefined}>
        <CardHeader className="border-b">
          <p className="font-mono text-xs uppercase text-muted-foreground">{rt("reports.preview")}</p>
          <CardTitle>{rt("reports.noAnalysis")}</CardTitle>
        </CardHeader>
        <CardContent className="divide-y p-0">
          {SECTIONS.map(([key, p]) => (
            <div key={key} className="flex flex-col gap-2 px-6 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-sm font-medium">{rt(key)}</p>
                <p className="text-xs text-muted-foreground">{rt("reports.sectionPending")}</p>
              </div>
              <span className={`w-fit whitespace-nowrap rounded-full px-2 py-0.5 text-xs ${PROV_CLS[p]}`}>{rt(`reports.prov.${p}`)}</span>
            </div>
          ))}
        </CardContent>
      </Card>
      <ResearcherSources />
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><FileSearch className="size-4" /> {t("similarReports.title")}</CardTitle>
          <p className="text-sm text-muted-foreground">{t("similarReports.description")}</p>
        </CardHeader>
        <CardContent className="space-y-2">
          <p className="rounded-md border border-warning/40 bg-warning/10 p-3 text-sm">{t("similarReports.unavailable")}</p>
          <p className="text-xs text-muted-foreground">{t("similarReports.hint")}</p>
        </CardContent>
      </Card>
    </div>
  );
}
