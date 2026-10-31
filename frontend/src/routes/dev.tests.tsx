import { createFileRoute } from "@tanstack/react-router";
import { ClipboardCheck } from "lucide-react";
import { PlannedSection } from "@/components/common/PlannedSection";

export const Route = createFileRoute("/dev/tests")({
  head: () => ({
    meta: [
      { title: "Test Results — AI Decision Intelligence Platform" },
      { name: "description", content: "Test Results: backend-dependent research workspace with honest empty states." },
      { property: "og:title", content: "Test Results — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Test Results: backend-dependent research workspace with honest empty states." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: () => <PlannedSection id="devTests" icon={ClipboardCheck} />,
});
