import { useMemo, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { GitCompareArrows, Radar, ShieldOff } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiErrorState, EmptyState, LoadingState, PageHeader } from "@/components/common/ui-states";
import { platformQueries } from "@/lib/api/platform";
import { ApiError, isApiConfigured } from "@/lib/api/client";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";
import { cn } from "@/lib/utils";
import type { DataClassification, DefenseCategory, DefenseEvalStatus } from "@/types/platform";

export const Route = createFileRoute("/defense/")({
  head: () => pageHead("Defense Systems Analysis", "Non-operational, evidence-based analysis of equipment capability, reliability, readiness, and lifecycle cost."),
  component: DefenseSystems,
});

const CATS: DefenseCategory[] = ["ground_vehicle", "aviation", "naval", "communications", "support"];
const STATUSES: DefenseEvalStatus[] = ["not_evaluated", "in_review", "evaluated"];
export const CLASS_STYLE: Record<DataClassification, string> = {
  verified: "border-success/40 bg-success/10 text-success",
  estimate: "border-warning/50 bg-warning/10 text-warning-foreground dark:text-warning",
  assumption: "border-border bg-secondary text-secondary-foreground",
  ai: "border-insight/40 bg-insight/10 text-insight",
};

function DefenseSystems() {
  const { t, formatDate } = useI18n();
  const q = useQuery(platformQueries.defenseSystems());
  const [cat, setCat] = useState("all");
  const [status, setStatus] = useState("all");
  const [source, setSource] = useState("");
  const [from, setFrom] = useState("");
  const items = q.data?.items ?? [];
  const filtered = useMemo(
    () =>
      items.filter(
        (s) =>
          (cat === "all" || s.category === cat) &&
          (status === "all" || s.evaluationStatus === status) &&
          (!source.trim() || s.sources.some((x) => `${x.title} ${x.publisher ?? ""}`.toLowerCase().includes(source.trim().toLowerCase()))) &&
          (!from || (s.analysisDate && s.analysisDate >= from)),
      ),
    [items, cat, status, source, from],
  );
  const hasData = q.isSuccess && items.length > 0;

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("defense.title")}
        description={t("defense.description")}
        actions={
          <Button asChild variant="outline">
            <Link to="/comparison"><GitCompareArrows /> {t("defense.compare")}</Link>
          </Button>
        }
      />
      <div className="flex items-start gap-3 rounded-md border border-destructive/30 bg-destructive/5 p-3 text-xs">
        <ShieldOff className="mt-0.5 h-4 w-4 shrink-0 text-destructive" aria-hidden />
        <p>{t("defense.scope")}</p>
      </div>

      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-sm">{t("defense.filters")}</CardTitle></CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div className="space-y-1.5">
            <Label htmlFor="f-cat">{t("defense.category")}</Label>
            <Select value={cat} onValueChange={setCat} disabled={!hasData}>
              <SelectTrigger id="f-cat"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("defense.all")}</SelectItem>
                {CATS.map((c) => <SelectItem key={c} value={c}>{t(`defense.categories.${c}`)}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="f-src">{t("defense.source")}</Label>
            <Input id="f-src" dir="auto" value={source} onChange={(e) => setSource(e.target.value)} disabled={!hasData} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="f-status">{t("defense.status")}</Label>
            <Select value={status} onValueChange={setStatus} disabled={!hasData}>
              <SelectTrigger id="f-status"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("defense.all")}</SelectItem>
                {STATUSES.map((s) => <SelectItem key={s} value={s}>{t(`defense.statuses.${s}`)}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="f-date">{t("defense.date")}</Label>
            <Input id="f-date" type="date" value={from} onChange={(e) => setFrom(e.target.value)} disabled={!hasData} />
          </div>
        </CardContent>
      </Card>

      {!isApiConfigured() || q.isError ? (
        <ApiErrorState error={q.error ?? new ApiError("not_configured", "")} onRetry={() => q.refetch()} />
      ) : q.isPending ? (
        <LoadingState />
      ) : items.length === 0 ? (
        <EmptyState icon={Radar} title={t("defense.emptyTitle")} description={t("defense.emptyText")} className="bg-tech-grid" />
      ) : filtered.length === 0 ? (
        <p className="py-8 text-center text-sm text-muted-foreground">{t("defense.noMatch")}</p>
      ) : (
        <Card className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead className="text-start">{t("defense.colName")}</TableHead>
                <TableHead className="text-start">{t("defense.colCategory")}</TableHead>
                <TableHead className="text-start">{t("defense.colSource")}</TableHead>
                <TableHead className="text-start">{t("defense.colConfidence")}</TableHead>
                <TableHead className="text-start">{t("defense.colStatus")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filtered.map((s) => (
                <TableRow key={s.id}>
                  <TableCell className="font-medium"><bdi>{s.name}</bdi>{s.analysisDate && <span className="block text-xs text-muted-foreground">{formatDate(s.analysisDate)}</span>}</TableCell>
                  <TableCell>{t(`defense.categories.${s.category}`)}</TableCell>
                  <TableCell className="text-muted-foreground"><bdi>{s.sources[0]?.publisher ?? s.sources[0]?.title ?? "—"}</bdi></TableCell>
                  <TableCell className="font-mono text-xs">{s.confidence}</TableCell>
                  <TableCell>{t(`defense.statuses.${s.evaluationStatus}`)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-sm">{t("defense.profileTitle")}</CardTitle></CardHeader>
          <CardContent>
            <ul className="grid gap-2 text-sm text-muted-foreground sm:grid-cols-2">
              {useI18n().dict.defense.profileFields.map((f) => <li key={f} className="border-s-2 border-primary/40 ps-2">{f}</li>)}
            </ul>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-sm">{t("classification.title")}</CardTitle></CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {(["verified", "estimate", "assumption", "ai"] as const).map((c) => (
              <span key={c} className={cn("rounded-sm border px-2 py-1 text-xs", CLASS_STYLE[c])}>{t(`classification.${c}`)}</span>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
