import { createFileRoute } from "@tanstack/react-router";
import { PageHeader } from "@/components/common/ui-states";
import { NewAnalysisWizard } from "@/features/analysis-wizard/NewAnalysisWizard";

export const Route = createFileRoute("/analyses/new")({
  head: () => ({
    meta: [
      { title: "New Analysis — AI Decision Intelligence Platform" },
      { name: "description", content: "Define a problem, evidence, alternatives, and weighted criteria for a new decision analysis." },
      { property: "og:title", content: "New Analysis — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Define a problem, evidence, alternatives, and weighted criteria for a new decision analysis." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => (
    <div className="space-y-6">
      <PageHeader title="New analysis" description="Five steps: define the problem, record evidence, list alternatives, set weighted criteria, then review and submit." />
      <NewAnalysisWizard />
    </div>
  ),
});
