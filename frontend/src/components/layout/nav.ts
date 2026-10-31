import {
  Activity,
  BookOpen,
  ClipboardCheck,
  ClipboardList,
  Code2,
  FilePlus2,
  FileText,
  FlaskConical,
  GitCompareArrows,
  Gauge,
  History,
  LayoutDashboard,
  Library,
  Network,
  PlugZap,
  Settings,
  ShieldAlert,
  Truck,
  Users,
  Workflow,
  Wrench,
  Bot,
  ScrollText,
  BookMarked,
  Radar,
  Layers,
  ShieldCheck,
} from "lucide-react";
import type { TKey } from "@/i18n/types";
import type { UserRole } from "@/types/domain";

type NavItem = { to: string; label: TKey; icon: typeof Activity };
type NavGroup = {
  label: TKey;
  roles: UserRole[] | "all";
  items: readonly NavItem[];
  /** Hidden groups never render in the sidebar; their routes stay reachable by direct URL. */
  hidden?: boolean;
};

/**
 * Navigation groups. `roles` controls VISIBILITY only — it is not authorization.
 * The backend must enforce access for every privileged route and action.
 */
export const NAV_GROUPS = [
  {
    label: "navGroups.main",
    roles: "all",
    items: [
      { to: "/", label: "nav.overview", icon: LayoutDashboard },
      { to: "/analyses/new", label: "nav.newAnalysis", icon: FilePlus2 },
      { to: "/analyses", label: "nav.myAnalyses", icon: ClipboardList },
      { to: "/comparison", label: "nav.comparison", icon: GitCompareArrows },
      { to: "/risks", label: "nav.risks", icon: ShieldAlert },
      { to: "/evidence", label: "nav.evidence", icon: Library },
      { to: "/reports", label: "nav.reports", icon: FileText },
      { to: "/methodology", label: "nav.methodology", icon: BookOpen },
    ],
  },
  {
    label: "navGroups.defense",
    roles: "all",
    items: [
      { to: "/defense", label: "navx.defense", icon: Radar },
      { to: "/defense/readiness", label: "navx.readiness", icon: Gauge },
      { to: "/defense/maintenance", label: "navx.maintenance", icon: Wrench },
      { to: "/defense/logistics", label: "navx.logistics", icon: Truck },
      { to: "/defense/library", label: "navx.defenseLibrary", icon: BookMarked },
    ],
  },
  {
    label: "navGroups.ai",
    roles: ["administrator"],
    hidden: true,
    items: [
      { to: "/agents", label: "navx.agents", icon: Bot },
      { to: "/agents/workflows", label: "navx.workflows", icon: Workflow },
      { to: "/agents/activity", label: "navx.agentActivity", icon: Activity },
      { to: "/agents/evaluation", label: "navx.agentEvaluation", icon: FlaskConical },
    ],
  },
  {
    label: "navGroups.dev",
    roles: ["administrator"],
    hidden: true,
    items: [
      { to: "/dev", label: "navx.devOverview", icon: Code2 },
      { to: "/dev/architecture", label: "navx.architecture", icon: Layers },
      { to: "/dev/api", label: "navx.api", icon: Network },
      { to: "/dev/integrations", label: "navx.integrations", icon: PlugZap },
      { to: "/dev/tests", label: "navx.devTests", icon: ClipboardCheck },
      { to: "/dev/releases", label: "navx.releases", icon: History },
    ],
  },
  {
    label: "navGroups.admin",
    roles: ["administrator"],
    hidden: true,
    items: [
      { to: "/admin", label: "navx.admin", icon: ShieldCheck },
      { to: "/admin/users", label: "navx.adminUsers", icon: Users },
      { to: "/admin/audit", label: "navx.adminAudit", icon: ScrollText },
      { to: "/settings", label: "navx.platformSettings", icon: Settings },
    ],
  },
] as const satisfies readonly NavGroup[];

type Group = (typeof NAV_GROUPS)[number];
export type NavEntry = Group["items"][number];
export const ALL_NAV_ITEMS: readonly NavEntry[] = NAV_GROUPS.flatMap((g): readonly NavEntry[] => g.items);

/** Visibility filter. With no signed-in role (no backend auth yet) every group is shown. */
export function visibleGroups(role: UserRole | null): readonly Group[] {
  const shown = NAV_GROUPS.filter((g: Group) => !("hidden" in g && g.hidden));
  if (!role) return shown;
  return shown.filter((g: Group) => g.roles === "all" || (g.roles as readonly UserRole[]).includes(role));
}

export function titleKeyForPath(pathname: string): TKey {
  if (pathname.startsWith("/analyses/strategic")) return "strategic.title";
  if (/^\/analyses\/(?!new$)[^/]+$/.test(pathname)) return "nav.analysisDetails";
  return ALL_NAV_ITEMS.find((i) => i.to === pathname)?.label ?? "nav.overview";
}
