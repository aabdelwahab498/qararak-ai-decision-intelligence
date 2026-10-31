import { createFileRoute } from "@tanstack/react-router";
import { ShieldAlert } from "lucide-react";
import { BackendRequiredPage } from "@/components/common/BackendRequiredPage";
import { ResearcherSources } from "@/features/comparison/ResearcherSources";

export const Route = createFileRoute("/risks")({
  head: () => ({
    meta: [
      { title: "Risk Assessment — AI Decision Intelligence Platform" },
      { name: "description", content: "Risk register with likelihood, impact, evidence, mitigation, and review dates." },
      { property: "og:title", content: "Risk Assessment — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Risk register with likelihood, impact, evidence, mitigation, and review dates." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <BackendRequiredPage ns="risks" icon={ShieldAlert}><ResearcherSources /></BackendRequiredPage>,
});
