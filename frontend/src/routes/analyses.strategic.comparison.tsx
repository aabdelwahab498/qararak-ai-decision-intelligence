import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/comparison")({ head: () => pageHead("Comparative Strategic Assessment", "Compare source-linked country indicators using matching definitions, units and reporting periods."), component: Page });
function Page() { return <StrategicWorkspace section="comparison" />; }