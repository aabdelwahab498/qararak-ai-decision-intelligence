import { useRouterState } from "@tanstack/react-router";
import main from "@/assets/banner-main.jpg";
import analysesNew from "@/assets/banner-analyses-new.jpg";
import methodology from "@/assets/banner-methodology.jpg";
import comparison from "@/assets/banner-comparison.jpg";
import evidence from "@/assets/banner-evidence.jpg";
import reports from "@/assets/banner-reports.jpg";
import risks from "@/assets/banner-risks.jpg";
import defense from "@/assets/banner-defense.jpg";
import readiness from "@/assets/banner-readiness.jpg";
import maintenance from "@/assets/banner-maintenance.jpg";
import logistics from "@/assets/banner-logistics.jpg";
import library from "@/assets/banner-library.jpg";
import ai from "@/assets/banner-ai.jpg";
import agentsActivity from "@/assets/banner-agents-activity.jpg";
import agentsEvaluation from "@/assets/banner-agents-evaluation.jpg";
import workflows from "@/assets/banner-workflows.jpg";
import dev from "@/assets/banner-dev.jpg";
import devApi from "@/assets/banner-dev-api.jpg";
import devData from "@/assets/banner-dev-data.jpg";
import devArchitecture from "@/assets/banner-dev-architecture.jpg";
import devIntegrations from "@/assets/banner-dev-integrations.jpg";
import devReleases from "@/assets/banner-dev-releases.jpg";
import devTests from "@/assets/banner-dev-tests.jpg";
import settings from "@/assets/banner-settings.jpg";
import admin from "@/assets/banner-admin.jpg";
import adminAudit from "@/assets/banner-admin-audit.jpg";
import adminUsers from "@/assets/banner-admin-users.jpg";
import strategic from "@/assets/banner-strategic.jpg";

/** Unique banner per page; falls back to the section banner for unknown sub-routes. */
const PAGE_BANNERS: Record<string, string> = {
  "/analyses": main,
  "/analyses/new": analysesNew,
  "/methodology": methodology,
  "/comparison": comparison,
  "/evidence": evidence,
  "/reports": reports,
  "/risks": risks,
  "/defense": defense,
  "/defense/readiness": readiness,
  "/defense/maintenance": maintenance,
  "/defense/logistics": logistics,
  "/defense/library": library,
  "/agents": ai,
  "/agents/activity": agentsActivity,
  "/agents/evaluation": agentsEvaluation,
  "/agents/workflows": workflows,
  "/dev": dev,
  "/dev/api": devApi,
  "/dev/data": devData,
  "/dev/architecture": devArchitecture,
  "/dev/integrations": devIntegrations,
  "/dev/releases": devReleases,
  "/dev/tests": devTests,
  "/settings": settings,
  "/admin": admin,
  "/admin/audit": adminAudit,
  "/admin/users": adminUsers,
};

function pick(path: string): string | null {
  if (path.startsWith("/analyses/strategic")) return strategic;
  if (path === "/" || path === "/admin-login") return null;
  if (PAGE_BANNERS[path]) return PAGE_BANNERS[path];
  if (path.startsWith("/defense")) return defense;
  if (path.startsWith("/agents")) return ai;
  if (path.startsWith("/dev")) return dev;
  if (path.startsWith("/admin")) return admin;
  return main;
}

/** Decorative per-page banner shown at the top of every page except the home page. */
export function PageBanner() {
  const path = useRouterState({ select: (s) => s.location.pathname });
  const src = pick(path);
  if (!src) return null;
  return (
    <div className="mb-6 overflow-hidden rounded-xl border border-primary/30 shadow-lg">
      <img src={src} alt="" aria-hidden width={1920} height={640} loading="lazy" className="h-32 w-full object-cover sm:h-44 lg:h-56" />
    </div>
  );
}
