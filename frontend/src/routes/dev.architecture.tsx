import { createFileRoute } from "@tanstack/react-router";
import { ArrowDown } from "lucide-react";
import { PageHeader } from "@/components/common/ui-states";
import { ImplBadge } from "@/components/common/ImplBadge";
import { ARCH_LAYERS } from "@/lib/dev-status";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/dev/architecture")({
  head: () => pageHead("Architecture", "Planned system layers: frontend, FastAPI, decision engine, agent orchestration, PostgreSQL, reporting, infrastructure."),
  component: Architecture,
});

function Architecture() {
  const { t } = useI18n();
  return (
    <div className="space-y-6">
      <PageHeader title={t("dev.archTitle")} description={t("dev.archDesc")} />
      <ol className="mx-auto flex max-w-2xl flex-col items-center rounded-lg border bg-tech-grid p-6">
        {ARCH_LAYERS.map((l, i) => (
          <li key={l.key} className="flex w-full flex-col items-center">
            <div className={cn("w-full rounded-md border bg-card p-4", l.status === "planned" && "border-dashed")}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-display font-semibold" dir="ltr">{l.name}</p>
                <ImplBadge status={l.status} />
              </div>
              <p className="mt-1 text-sm text-muted-foreground">{t(`dev.layers.${l.key}`)}</p>
            </div>
            {i < ARCH_LAYERS.length - 1 && <ArrowDown className="my-1 h-4 w-4 text-muted-foreground" aria-hidden />}
          </li>
        ))}
      </ol>
    </div>
  );
}
