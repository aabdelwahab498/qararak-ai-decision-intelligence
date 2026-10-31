import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { Bot, Copy, Pencil, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ApiErrorState, EmptyState, LoadingState, PageHeader } from "@/components/common/ui-states";
import { AgentForm } from "@/features/agents/AgentForm";
import { draftFromAgent, emptyAgentDraft, type AgentDraft } from "@/features/agents/agentDraft";
import { platformQueries } from "@/lib/api/platform";
import { ApiError, isApiConfigured } from "@/lib/api/client";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";
import type { AgentDefinition } from "@/types/platform";

export const Route = createFileRoute("/agents/")({
  head: () => pageHead("AI Agents", "Registry of proposed AI agent definitions with structured, validated configuration."),
  component: Agents,
});

type FormState = { mode: "new" | "edit" | "clone"; draft: AgentDraft; id?: string | undefined; key: number } | null;

function Agents() {
  const { t, dict, formatDate } = useI18n();
  const q = useQuery(platformQueries.agents());
  const [form, setForm] = useState<FormState>(null);
  const open = (mode: "new" | "edit" | "clone", a?: AgentDefinition) =>
    setForm({ mode, draft: a ? draftFromAgent(a, mode === "clone") : emptyAgentDraft(), id: mode === "edit" ? a?.id : undefined, key: Date.now() });

  return (
    <div className="space-y-6">
      <PageHeader title={t("agents.title")} description={t("agents.description")} actions={<Button onClick={() => open("new")}><Plus /> {t("agents.newBtn")}</Button>} />

      <Card>
        <CardHeader className="pb-2"><CardTitle className="text-sm">{t("agents.lifecycleTitle")}</CardTitle></CardHeader>
        <CardContent className="space-y-3">
          <ol className="flex flex-wrap gap-2">
            {dict.agents.lifecycle.map((s, i) => (
              <li key={s} className="flex items-center gap-2 rounded-sm border bg-muted/40 px-2 py-1 text-xs">
                <span className="font-mono text-muted-foreground">{i + 1}</span> {s}
              </li>
            ))}
          </ol>
          <p className="text-xs text-muted-foreground">{t("agents.lifecycleNote")}</p>
        </CardContent>
      </Card>

      {!isApiConfigured() || q.isError ? (
        <ApiErrorState error={q.error ?? new ApiError("not_configured", "")} onRetry={() => q.refetch()} />
      ) : q.isPending ? (
        <LoadingState />
      ) : q.data.items.length === 0 ? (
        <EmptyState icon={Bot} title={t("agents.emptyTitle")} description={t("agents.emptyText")} />
      ) : (
        <Card className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                {(["colName", "colId", "colCategory", "colVersion", "colStatus", "colValidation", "colUpdated"] as const).map((c) => <TableHead key={c} className="text-start">{t(`agents.${c}`)}</TableHead>)}
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {q.data.items.map((a) => (
                <TableRow key={a.id}>
                  <TableCell className="font-medium"><bdi>{a.name}</bdi></TableCell>
                  <TableCell className="font-mono text-xs" dir="ltr">{a.slug}</TableCell>
                  <TableCell>{t(`agents.categories.${a.category}`)}</TableCell>
                  <TableCell className="font-mono text-xs" dir="ltr">{a.version}</TableCell>
                  <TableCell>{t(`agents.statuses.${a.status}`)}</TableCell>
                  <TableCell>{t(`agents.validation.${a.validationStatus}`)}</TableCell>
                  <TableCell className="text-muted-foreground">{formatDate(a.updatedAt)}</TableCell>
                  <TableCell className="whitespace-nowrap">
                    <Button variant="ghost" size="sm" onClick={() => open("edit", a)} aria-label={t("agents.edit")}><Pencil /></Button>
                    <Button variant="ghost" size="sm" onClick={() => open("clone", a)} aria-label={t("agents.clone")}><Copy /></Button>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Card>
      )}

      {form && <AgentForm key={form.key} open onOpenChange={(o) => !o && setForm(null)} initial={form.draft} mode={form.mode} agentId={form.id} />}
    </div>
  );
}
