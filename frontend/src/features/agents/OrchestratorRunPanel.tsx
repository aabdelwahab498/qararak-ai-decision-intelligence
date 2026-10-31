import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { apiRequest } from "@/lib/api/client";
import { Button } from "@/components/ui/button";

const AGENTS: Record<string, string[]> = {
  "evidence-retrieval-agent": ["extract_evidence", "synthesize_evidence"],
  "bayesian-risk-agent": ["assess_risk", "quantify_uncertainty"],
  "terrain-analysis-agent": ["analyze_terrain", "assess_geospatial_suitability"],
  "tradeoff-analysis-agent": ["evaluate_tradeoffs", "rank_alternatives", "analyze_criteria_sensitivity"],
  "consistency-qa-agent": ["audit_workflow_outputs", "validate_consistency", "verify_statistical_reliability"],
  "recommendation-synthesis-agent": ["synthesize_recommendations", "generate_decision_briefing", "synthesize_decision_memo"],
  "forces-capability-analysis-agent": ["assess_resource_readiness"],
  "weapons-inventory-safety-agent": ["audit_inventory_safety"],
};

type Workflow = {
  executionId: string;
  status: string;
  tasks?: Array<{
    taskId: string;
    agentId: string;
    status: string;
    resultStatus?: string | null;
    resultData?: unknown;
    resultError?: unknown;
  }>;
};

export function OrchestratorRunPanel() {
  const [agent, setAgent] = useState("evidence-retrieval-agent");
  const [taskType, setTaskType] = useState("extract_evidence");
  const [parameters, setParameters] = useState(JSON.stringify({
    query: "Summarize evidence on reliable background workflows",
    maxResults: 3,
    minCredibility: "high"
  }, null, 2));
  const [executionId, setExecutionId] = useState("smoke-evidence-20261030-02");

  const submit = useMutation({
    mutationFn: async () => {
      const parsed: unknown = JSON.parse(parameters);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("Parameters must be a JSON object");
      }
      return apiRequest<Workflow>("/api/v1/orchestrator/workflows", {
        method: "POST",
        body: {
          workflowVersion: "1.0.0",
          maxConcurrency: 1,
          metadata: { source: "qararak-frontend" },
          tasks: [{
            taskId: "task-1",
            agentId: agent,
            taskType,
            parameters: parsed,
            dependencies: []
          }]
        }
      });
    },
    onSuccess: (data) => setExecutionId(data.executionId)
  });

  const execution = useQuery({
    queryKey: ["orchestrator-execution", executionId],
    queryFn: () => apiRequest<Workflow>(
      `/api/v1/orchestrator/workflows/${encodeURIComponent(executionId)}`
    ),
    enabled: !!executionId,
    retry: false,
    refetchInterval: query => {
      const status = query.state.data?.status;
      return status && ["completed", "failed", "cancelled"].includes(status.toLowerCase())
        ? false : 2000;
    }
  });

  return (
    <section className="space-y-4 rounded-lg border p-5">
      <h2 className="text-lg font-semibold">Central Orchestrator — التشغيل الفعلي</h2>
      <p className="text-sm text-muted-foreground">
        إرسال مهمة إلى محرك التنفيذ ومتابعة حالتها ونتيجتها المسجلة.
        قد تتطلب بعض أنواع المهام معاملات إضافية.
      </p>

      <label className="block space-y-2 text-sm">
        <span>الوكيل (Agent)</span>
        <select
          className="w-full rounded border bg-background p-2"
          value={agent}
          onChange={e => {
            const next = e.target.value;
            setAgent(next);
            setTaskType(AGENTS[next]?.[0] ?? "");
            setParameters("{}");
          }}
        >
          {Object.keys(AGENTS).map(a =>
            <option key={a} value={a}>{a}</option>
          )}
        </select>
      </label>

      <label className="block space-y-2 text-sm">
        <span>نوع المهمة</span>
        <select
          className="w-full rounded border bg-background p-2"
          value={taskType}
          onChange={e => setTaskType(e.target.value)}
        >
          {(AGENTS[agent] ?? []).map(t =>
            <option key={t} value={t}>{t}</option>
          )}
        </select>
      </label>

      <label className="block space-y-2 text-sm">
        <span>معاملات المهمة — JSON</span>
        <textarea
          className="w-full rounded border bg-background p-3 font-mono text-xs"
          dir="ltr"
          rows={6}
          value={parameters}
          onChange={e => setParameters(e.target.value)}
        />
      </label>

      <Button
        disabled={submit.isPending}
        onClick={() => submit.mutate()}
      >
        {submit.isPending ? "جارٍ الإرسال..." : "تشغيل المهمة"}
      </Button>

      {submit.error && (
        <pre role="alert" className="whitespace-pre-wrap break-words text-sm text-destructive">
          {String(submit.error)}
        </pre>
      )}

      <div className="space-y-2 border-t pt-4">
        <label className="block text-sm">Execution ID</label>
        <input
          className="w-full rounded border bg-background p-2 font-mono text-xs"
          dir="ltr"
          value={executionId}
          onChange={e => setExecutionId(e.target.value.trim())}
        />

        <Button
          variant="outline"
          onClick={() => void execution.refetch()}
          disabled={!executionId || execution.isFetching}
        >
          تحديث حالة التنفيذ
        </Button>

        {execution.error && (
          <pre role="alert" className="whitespace-pre-wrap text-sm text-destructive">
            {String(execution.error)}
          </pre>
        )}

        {execution.data && (
          <div className="space-y-3">
            <p className="font-semibold">
              حالة Workflow: {execution.data.status}
            </p>

            {(execution.data.tasks ?? []).map(task => {
              const result = task.resultData as
                | { isSimulated?: boolean; dataMode?: string }
                | null | undefined;

              const simulated =
                result?.isSimulated === true ||
                result?.dataMode === "demo_simulation";

              return (
                <div key={task.taskId} className="rounded border p-3">
                  <p className="text-sm font-medium">
                    {task.agentId} — {task.status}
                  </p>

                  {simulated && (
                    <p className="my-2 font-semibold text-amber-600">
                      DEMO / SIMULATION — نتيجة غير موثقة من مصادر حقيقية
                    </p>
                  )}

                  <pre
                    dir="ltr"
                    className="max-h-80 overflow-auto whitespace-pre-wrap break-words bg-muted p-3 text-xs"
                  >
                    {JSON.stringify(
                      task.resultData ?? task.resultError ?? {},
                      null,
                      2
                    )}
                  </pre>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
