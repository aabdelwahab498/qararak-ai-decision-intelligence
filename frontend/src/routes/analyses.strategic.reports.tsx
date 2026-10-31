import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/reports")({ head: () => pageHead("Intelligence Assessment Reports", "Unapproved working report with citations, source metadata, confidence and human-review dependencies."), component: Page });
function Page() { return <StrategicWorkspace section="reports" />; }