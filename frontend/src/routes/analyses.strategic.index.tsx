import { createFileRoute } from "@tanstack/react-router";
import { StrategicWorkspace } from "@/features/strategic/StrategicWorkspace";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/analyses/strategic/")({ head: () => pageHead("Strategic Assessment Overview", "Public-source evidence coverage, national resilience and strategic assessment working drafts."), component: Page });
function Page() { return <StrategicWorkspace section="overview" />; }