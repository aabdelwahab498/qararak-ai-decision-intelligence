import { createFileRoute } from "@tanstack/react-router";
import { Activity } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/agents/activity")({
  head: () => ({
    meta: [
      { title: "Agent Activity — AI Decision Intelligence Platform" },
      { name: "description", content: "Agent Activity: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Agent Activity — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Agent Activity: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="agentActivity" icon={Activity} />,
});
