import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/scenarios")({ head: () => pageHead("Strategic Trends and Scenarios", "Analytical possibilities with assumptions, public evidence and preparedness implications, not predictions."), component: Page });
function Page() { return <StrategicWorkspace section="scenarios" />; }