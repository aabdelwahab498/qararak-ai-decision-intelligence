import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/evidence")({ head: () => pageHead("Strategic Evidence and Sources", "Manual public-source registration, provenance, source reliability, contradictions and recency checks."), component: Page });
function Page() { return <StrategicWorkspace section="evidence" />; }