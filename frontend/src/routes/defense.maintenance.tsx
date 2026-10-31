import { createFileRoute } from "@tanstack/react-router";
import { Wrench } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/defense/maintenance")({
  head: () => ({
    meta: [
      { title: "Maintenance and Reliability — AI Decision Intelligence Platform" },
      { name: "description", content: "Maintenance and Reliability: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Maintenance and Reliability — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Maintenance and Reliability: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="maintenance" icon={Wrench} />,
});
