import { createFileRoute } from "@tanstack/react-router";
import { GitCompareArrows } from "lucide-react";
import { BackendRequiredPage } from "@/components/common/BackendRequiredPage";
import { ResearcherSources } from "@/features/comparison/ResearcherSources";

export const Route = createFileRoute("/comparison")({
  head: () => ({
    meta: [
      { title: "Alternatives Comparison — AI Decision Intelligence Platform" },
      { name: "description", content: "Criteria-by-alternative matrix with weights, trade-offs, and transparent ranking explanations." },
      { property: "og:title", content: "Alternatives Comparison — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Criteria-by-alternative matrix with weights, trade-offs, and transparent ranking explanations." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <BackendRequiredPage ns="comparison" icon={GitCompareArrows}><ResearcherSources /></BackendRequiredPage>,
});
