import { createFileRoute } from "@tanstack/react-router";
import { FlaskConical } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/agents/evaluation")({
  head: () => ({
    meta: [
      { title: "Agent Evaluation and Testing — AI Decision Intelligence Platform" },
      { name: "description", content: "Agent Evaluation and Testing: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Agent Evaluation and Testing — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Agent Evaluation and Testing: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="agentEvaluation" icon={FlaskConical} />,
});
