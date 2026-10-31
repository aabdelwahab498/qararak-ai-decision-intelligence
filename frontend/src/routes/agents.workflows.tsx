import { useState } from "react";
import { createFileRoute } from "@tanstack/react-router";
import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, ArrowDown, ChevronDown, ChevronUp, Plus, Save, Trash2, UserCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PageHeader } from "@/components/common/ui-states";
import { platformApi } from "@/lib/api/platform";
import { ApiError } from "@/lib/api/client";
import { pageHead } from "@/lib/seo";
import { useI18n } from "@/i18n";
import { cn } from "@/lib/utils";
import { OrchestratorRunPanel } from "@/features/agents/OrchestratorRunPanel";
import type { WorkflowNode, WorkflowNodeKind } from "@/types/platform";

export const Route = createFileRoute("/agents/workflows")({
  head: () => pageHead("Agent Workflows", "Design workspace for composing agent workflow steps, including an explicit human-approval stage."),
  component: Workflows,
});

const KINDS: WorkflowNodeKind[] = ["start", "evidence", "analysis", "risk", "decision", "quality", "human", "report", "end"];
let seq = 0;
const node = (kind: WorkflowNodeKind): WorkflowNode => ({ id: `n${++seq}`, kind });

function Workflows() {
  const { t } = useI18n();
  const [nodes, setNodes] = useState<WorkflowNode[]>(() => KINDS.map(node));
  const [selected, setSelected] = useState<string | null>(null);
  const [addKind, setAddKind] = useState<WorkflowNodeKind>("analysis");
  const sel = nodes.find((n) => n.id === selected);
  const hasHuman = nodes.some((n) => n.kind === "human");

  const move = (i: number, d: -1 | 1) =>
    setNodes((ns) => {
      const j = i + d;
      if (j < 0 || j >= ns.length) return ns;
      const c = [...ns];
      [c[i], c[j]] = [c[j]!, c[i]!];
      return c;
    });
  const insert = () => setNodes((ns) => {
    const endIdx = ns.findIndex((n) => n.kind === "end");
    const c = [...ns];
    c.splice(endIdx === -1 ? c.length : endIdx, 0, node(addKind));
    return c;
  });

  const save = useMutation({
    mutationFn: () =>
      platformApi.saveWorkflow({
        name: "workflow",
        version: "0.1.0",
        nodes,
        edges: nodes.slice(0, -1).map((n, i) => [n.id, nodes[i + 1]!.id] as [string, string]),
        published: false,
      }),
  });
  const err = save.error instanceof ApiError ? save.error : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("workflows.title")}
        description={t("workflows.description")}
        actions={<Badge variant="outline" className="border-warning/50 bg-warning/10">{t("workflows.designBadge")}</Badge>}
      />
      <p className="text-xs text-muted-foreground">{t("workflows.templateNote")}</p>
      <OrchestratorRunPanel />
      {!hasHuman && (
        <Alert variant="destructive"><AlertTriangle /><AlertDescription>{t("workflows.humanMissing")}</AlertDescription></Alert>
      )}

      <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
        <Card className="bg-tech-grid">
          <CardContent className="pt-6">
            <ol className="mx-auto flex max-w-md flex-col items-stretch">
              {nodes.map((n, i) => (
                <li key={n.id} className="flex flex-col items-center">
                  <div
                    className={cn(
                      "w-full rounded-md border bg-card p-3 shadow-sm transition-colors",
                      selected === n.id && "border-primary ring-2 ring-primary/30",
                      n.kind === "human" && "border-s-4 border-s-insight",
                    )}
                  >
                    <div className="flex items-center gap-2">
                      <button type="button" className="min-w-0 flex-1 text-start" onClick={() => setSelected(n.id)}>
                        <span className="flex items-center gap-2 text-sm font-medium">
                          {n.kind === "human" && <UserCheck className="h-4 w-4 text-insight" aria-hidden />}
                          {t(`workflows.nodes.${n.kind}`)}
                        </span>
                        <span className="block truncate text-xs text-muted-foreground">{t(`workflows.purposes.${n.kind}`)}</span>
                      </button>
                      <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => move(i, -1)} disabled={i === 0} aria-label={t("workflows.moveUp")}><ChevronUp /></Button>
                      <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => move(i, 1)} disabled={i === nodes.length - 1} aria-label={t("workflows.moveDown")}><ChevronDown /></Button>
                      <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => { setNodes((ns) => ns.filter((x) => x.id !== n.id)); if (selected === n.id) setSelected(null); }} aria-label={t("workflows.remove")}><Trash2 /></Button>
                    </div>
                    <p className="mt-1 text-[11px] text-muted-foreground">{t("workflows.configStatus")}: {t("workflows.notConfigured")}</p>
                  </div>
                  {i < nodes.length - 1 && <ArrowDown className="my-1 h-4 w-4 text-muted-foreground" aria-hidden />}
                </li>
              ))}
            </ol>
            <div className="mx-auto mt-4 flex max-w-md gap-2">
              <Select value={addKind} onValueChange={(v) => setAddKind(v as WorkflowNodeKind)}>
                <SelectTrigger aria-label={t("workflows.addNode")}><SelectValue /></SelectTrigger>
                <SelectContent>{KINDS.filter((k) => k !== "start" && k !== "end").map((k) => <SelectItem key={k} value={k}>{t(`workflows.nodes.${k}`)}</SelectItem>)}</SelectContent>
              </Select>
              <Button variant="outline" onClick={insert}><Plus /> {t("workflows.addNode")}</Button>
            </div>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader className="pb-2"><CardTitle className="text-sm">{t("workflows.inspect")}</CardTitle></CardHeader>
            <CardContent className="text-sm">
              {!sel ? (
                <p className="text-muted-foreground">{t("workflows.selectNode")}</p>
              ) : (
                <dl className="space-y-3">
                  <div><dt className="text-xs text-muted-foreground">{t(`workflows.nodes.${sel.kind}`)}</dt><dd className="font-mono text-xs" dir="ltr">{sel.kind} · {sel.id}</dd></div>
                  <div><dt className="text-xs text-muted-foreground">{t("workflows.purpose")}</dt><dd>{t(`workflows.purposes.${sel.kind}`)}</dd></div>
                  <div><dt className="text-xs text-muted-foreground">{t("workflows.configStatus")}</dt><dd>{t("workflows.notConfigured")}</dd></div>
                  <div><dt className="text-xs text-muted-foreground">{t("workflows.connection")}</dt><dd>{nodes[nodes.length - 1]?.id === sel.id ? t("workflows.terminal") : t("workflows.connected")}</dd></div>
                </dl>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardContent className="space-y-3 pt-6">
              <p className="text-xs text-muted-foreground">{t("workflows.publishWarn")}</p>
              <Button className="w-full" onClick={() => save.mutate()} disabled={save.isPending || !hasHuman}><Save /> {t("workflows.save")}</Button>
              {err && <p role="alert" className="text-xs text-destructive">{err.kind === "not_configured" ? t("workflows.notConnected") : t(`errors.${err.kind}`)}</p>}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
