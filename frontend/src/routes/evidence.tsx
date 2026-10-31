import { createFileRoute } from "@tanstack/react-router";
import { Library } from "lucide-react";
import { BackendRequiredPage } from "@/components/common/BackendRequiredPage";

export const Route = createFileRoute("/evidence")({
  head: () => ({
    meta: [
      { title: "Evidence Library — AI Decision Intelligence Platform" },
      { name: "description", content: "Manage supporting evidence with clear provenance and verification status." },
      { property: "og:title", content: "Evidence Library — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Manage supporting evidence with clear provenance and verification status." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <BackendRequiredPage ns="evidenceLib" icon={Library} />,
});
