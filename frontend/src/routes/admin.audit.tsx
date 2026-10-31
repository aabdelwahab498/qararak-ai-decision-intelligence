import { createFileRoute } from "@tanstack/react-router";
import { ScrollText } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/admin/audit")({
  head: () => ({
    meta: [
      { title: "Audit Logs — AI Decision Intelligence Platform" },
      { name: "description", content: "Audit Logs: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Audit Logs — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Audit Logs: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="adminAudit" icon={ScrollText} />,
});
