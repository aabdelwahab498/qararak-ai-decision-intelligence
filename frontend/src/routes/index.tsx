import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ClipboardList, FilePlus2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ApiErrorState, EmptyState, LoadingState, StatusBadge } from "@/components/common/ui-states";
import { analysesQueries } from "@/lib/api/analyses";
import { ApiError, isApiConfigured } from "@/lib/api/client";
import { useI18n } from "@/i18n";
import heroArt from "@/assets/hero-platform.png.asset.json";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Overview — AI Decision Intelligence Platform" },
      { name: "description", content: "Dashboard for explainable, evidence-based decision analyses and their review status." },
      { property: "og:title", content: "Overview — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Dashboard for explainable, evidence-based decision analyses and their review status." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Overview,
});

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardContent className="p-5">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
        <p className="mt-2 font-display text-2xl font-semibold tabular-nums">{value}</p>
      </CardContent>
    </Card>
  );
}

function Overview() {
  const { t, dict, formatNumber } = useI18n();
  const q = useQuery(analysesQueries.list());
  const configured = isApiConfigured();
  const items = q.data?.items ?? [];
  const has = q.isSuccess;
  const count = (fn: (s: string) => boolean) => (has ? formatNumber(items.filter((a) => fn(a.status)).length) : "—");

  return (
    <div className="space-y-8">
      <section className="relative overflow-hidden rounded-lg border">
        <div className="flag-rule absolute inset-x-0 top-0 z-10" aria-hidden />
        <img
          src={heroArt.url}
          alt=""
          width={1668}
          height={936}
          className="block h-auto w-full"
        />
      </section>
      <section className="rounded-lg border bg-card p-6 sm:p-10">
        <div className="flex max-w-2xl flex-col gap-5">
          <div>
            <p className="text-xs font-medium uppercase tracking-widest text-gold">{t("overview.eyebrow")}</p>
            <h1 className="mt-3 text-2xl font-semibold sm:text-4xl">{t("overview.heading")}</h1>
            <p className="mt-2 text-sm font-medium text-gold">{t("overview.tagline")}</p>
            <p className="mt-3 text-sm text-muted-foreground sm:text-base">{t("overview.intro")}</p>
          </div>
          <Button asChild size="lg" className="w-fit">
            <Link to="/analyses/new">
              <FilePlus2 /> {t("overview.cta")}
            </Link>
          </Button>
          <p className="text-[11px] text-muted-foreground">{t("overview.artworkNote")}</p>
        </div>
      </section>

      <section aria-label={t("overview.statsLabel")}>
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Stat label={t("overview.total")} value={has ? formatNumber(q.data.total) : "—"} />
          <Stat label={t("overview.drafts")} value={count((s) => s === "draft")} />
          <Stat label={t("overview.processing")} value={count((s) => s === "submitted" || s === "processing")} />
          <Stat label={t("overview.awaiting")} value={count((s) => s === "awaiting_review")} />
        </div>
        {!has && <p className="mt-2 text-xs text-muted-foreground">{configured ? t("overview.statsFailed") : t("overview.statsNoBackend")}</p>}
      </section>

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-3">
          <CardHeader className="flex-row items-center justify-between gap-2 space-y-0">
            <div>
              <CardTitle className="text-base">{t("overview.recent")}</CardTitle>
              <CardDescription>{t("overview.recentDesc")}</CardDescription>
            </div>
            <Button asChild variant="ghost" size="sm">
              <Link to="/analyses">
                {t("common.viewAll")} <ArrowRight className="rtl:rotate-180" />
              </Link>
            </Button>
          </CardHeader>
          <CardContent>
            {!configured || q.isError ? (
              <ApiErrorState error={q.error ?? new ApiError("not_configured", "")} onRetry={() => q.refetch()} />
            ) : q.isPending ? (
              <LoadingState />
            ) : items.length === 0 ? (
              <EmptyState icon={ClipboardList} title={t("overview.noAnalyses")} description={t("overview.noAnalysesText")} />
            ) : (
              <ul className="divide-y">
                {items.slice(0, 5).map((a) => (
                  <li key={a.id}>
                    <Link to="/analyses/$id" params={{ id: a.id }} className="flex items-center justify-between gap-4 py-3 hover:text-primary">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium" dir="auto">{a.title}</p>
                        <p className="truncate text-xs text-muted-foreground">{t(`categories.${a.category}`)}</p>
                      </div>
                      <StatusBadge status={a.status} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base">{t("overview.methodTitle")}</CardTitle>
            <CardDescription>{t("overview.methodDesc")}</CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="space-y-3">
              {dict.methodology.steps.map((s, i) => (
                <li key={i} className="flex gap-3">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 font-mono text-xs text-primary">{i + 1}</span>
                  <div>
                    <p className="text-sm font-medium">{s.title}</p>
                    <p className="text-xs text-muted-foreground">{s.text}</p>
                  </div>
                </li>
              ))}
            </ol>
            <Button asChild variant="link" className="mt-2 px-0">
              <Link to="/methodology">{t("overview.readMore")}</Link>
            </Button>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("overview.activity")}</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted-foreground">{t("overview.activityText")}</p>
        </CardContent>
      </Card>
    </div>
  );
}
