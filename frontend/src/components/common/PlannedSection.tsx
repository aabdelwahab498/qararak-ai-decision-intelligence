import type { LucideIcon } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState, PageHeader } from "./ui-states";
import { isApiConfigured } from "@/lib/api/client";
import { useI18n } from "@/i18n";
import type { Dictionary } from "@/i18n/types";

export type SectionId = keyof Dictionary["sections"];

/** Backend-dependent section: planned fields + honest empty state. */
export function PlannedSection({ id, icon }: { id: SectionId; icon: LucideIcon }) {
  const { t, dict } = useI18n();
  const s = dict.sections[id];
  return (
    <div className="space-y-6">
      <PageHeader title={s.title} description={s.description} />
      <Card>
        <CardHeader>
          <CardTitle className="text-sm">{t("backendPages.planned")}</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap gap-2">
          {s.columns.map((c) => (
            <span key={c} className="rounded-sm border bg-muted/50 px-2 py-1 text-xs text-muted-foreground">{c}</span>
          ))}
        </CardContent>
      </Card>
      <EmptyState icon={icon} title={s.emptyTitle} description={`${s.emptyText} ${isApiConfigured() ? "" : t("backendPages.notConnected")}`} className="bg-tech-grid" />
    </div>
  );
}
