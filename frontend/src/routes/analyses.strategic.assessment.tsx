import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/assessment")({ head: () => pageHead("Country Assessment", "Define strategic questions, country scope, public indicator categories and assessment languages."), component: Page });
function Page() { return <StrategicWorkspace section="assessment" />; }