import { createFileRoute } from "@tanstack/react-router";
import { Truck } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/defense/logistics")({
  head: () => ({
    meta: [
      { title: "Logistics and Resources — AI Decision Intelligence Platform" },
      { name: "description", content: "Logistics and Resources: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Logistics and Resources — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Logistics and Resources: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="logistics" icon={Truck} />,
});
