import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiErrorState, LoadingState, PageHeader, StatusBadge } from "@/components/common/ui-states";
import { analysesQueries } from "@/lib/api/analyses";
import { ApiError, isApiConfigured } from "@/lib/api/client";
import { useI18n } from "@/i18n";
import { contentLanguageName } from "@/i18n/config";
import type { TKey } from "@/i18n/types";
import type { Analysis, SectionStatus } from "@/types/domain";

export const Route = createFileRoute("/analyses/$id")({
  head: () => ({
    meta: [
      { title: "Analysis Details — AI Decision Intelligence Platform" },
      { name: "description", content: "Structured analysis workspace: evidence, alternatives, results, risk, sensitivity, and human review." },
      { property: "og:title", content: "Analysis Details — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Structured analysis workspace with explainable results and human review." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: AnalysisDetails,
});

type T = (k: TKey, v?: Record<string, string | number>) => string;

function sections(a: Analysis, t: T): { key: string; status: SectionStatus; body: string }[] {
  const computing = a.status === "submitted" || a.status === "processing";
  const failed = a.status === "failed";
  const rs = (present: boolean): SectionStatus => (present ? "completed" : failed ? "failed" : computing ? "processing" : "not_started");
  const decision = a.review ? t(`details.decisions.${a.review.decision}`) : "";
  return [
    { key: "summary", status: a.recommendation ? "draft" : "not_started", body: t(a.recommendation ? "details.body.summaryHas" : "details.body.summaryNone") },
    { key: "problem", status: "completed", body: `${a.objective} · ${t(`categories.${a.category}`)}` },
    { key: "evidence", status: a.evidence.length ? "completed" : "not_started", body: t("details.body.evidence", { count: a.evidence.length, assumptions: a.evidence.filter((e) => e.kind === "assumption").length }) },
    { key: "alternatives", status: a.alternatives.length ? "completed" : "not_started", body: a.alternatives.map((x) => `${x.name}${x.origin === "system" ? ` (${t("details.body.systemSuggested")})` : ""}`).join(", ") || t("common.none") },
    { key: "criteria", status: a.criteria.length ? "completed" : "not_started", body: a.criteria.map((c) => `${c.name} (${t(c.type === "benefit" ? "wizard.criteria.benefitShort" : "wizard.criteria.costShort")}, ${c.weight}%)`).join(", ") || t("common.none") },
    { key: "results", status: rs(!!a.results?.length), body: a.results?.length ? t("details.body.results", { count: a.results.length, method: a.results[0]!.method }) : t("details.body.resultsNone") },
    { key: "risk", status: rs(!!a.risks?.length), body: a.risks?.length ? t("details.body.risks", { count: a.risks.length }) : t("details.body.risksNone") },
    { key: "sensitivity", status: rs(!!a.sensitivity?.length), body: a.sensitivity?.length ? t("details.body.sensitivity", { count: a.sensitivity.length }) : t("details.body.sensitivityNone") },
    { key: "rationale", status: a.recommendation ? (a.review ? "completed" : "awaiting_review") : rs(false), body: a.recommendation?.rationale ?? t("details.body.rationaleNone") },
    { key: "review", status: a.review ? "completed" : a.recommendation ? "awaiting_review" : "not_started", body: a.review ? t("details.body.reviewBy", { decision, name: a.review.reviewerName }) : t("details.body.reviewNone") },
    { key: "audit", status: a.audit?.length ? "completed" : "not_started", body: a.audit?.length ? t("details.body.audit", { count: a.audit.length }) : t("details.body.auditNone") },
  ];
}

function AnalysisDetails() {
  const { id } = Route.useParams();
  const { t } = useI18n();
  const q = useQuery(analysesQueries.detail(id));
  if (!isApiConfigured() || q.isError)
    return (
      <div className="space-y-6">
        <PageHeader title={t("details.title")} />
        <ApiErrorState error={q.error ?? new ApiError("not_configured", "")} onRetry={() => q.refetch()} />
        <Link to="/analyses" className="text-sm text-primary hover:underline">{t("details.backToList")}</Link>
      </div>
    );
  if (q.isPending) return <LoadingState label={t("details.loading")} />;
  const a = q.data;
  return (
    <div className="space-y-6">
      <PageHeader title={a.title} description={a.description} actions={<StatusBadge status={a.status} />} />
      <p className="text-xs text-muted-foreground">
        {t("details.author")}: <bdi>{a.author ?? t("common.unknown")}</bdi> · {t("details.review")}: {a.review ? t(`details.decisions.${a.review.decision}`) : t("details.notReviewed")} · {t("details.languages")}:{" "}
        {contentLanguageName(a.inputLanguage)} → {contentLanguageName(a.analysisLanguage)} / {contentLanguageName(a.reportLanguage)}
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        {sections(a, t).map((s) => (
          <Card key={s.key}>
            <CardHeader className="flex-row items-center justify-between gap-2 space-y-0 pb-2">
              <CardTitle className="text-sm">{t(`details.sections.${s.key}` as TKey)}</CardTitle>
              <StatusBadge status={s.status} />
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground" dir="auto">{s.body}</CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
