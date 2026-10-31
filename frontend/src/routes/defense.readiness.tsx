import { createFileRoute } from "@tanstack/react-router";
import { Gauge } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/defense/readiness")({
  head: () => ({
    meta: [
      { title: "Equipment Readiness — AI Decision Intelligence Platform" },
      { name: "description", content: "Equipment Readiness: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Equipment Readiness — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Equipment Readiness: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="readiness" icon={Gauge} />,
});
