import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/findings")({ head: () => pageHead("Strategic Strengths and Constraints", "Evidence-supported findings, national resilience, qualifying evidence and competing interpretations."), component: Page });
function Page() { return <StrategicWorkspace section="findings" />; }