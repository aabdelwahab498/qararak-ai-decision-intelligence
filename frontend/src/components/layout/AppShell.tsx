import { PageBanner } from "./PageBanner";
import type { ReactNode } from "react";
import { Link, useRouterState } from "@tanstack/react-router";
import { Moon, Sun } from "lucide-react";
import logoMark from "@/assets/logo-concept-a.png";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarInset,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarProvider,
  SidebarTrigger,
} from "@/components/ui/sidebar";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useTheme } from "@/hooks/use-theme";
import { useI18n } from "@/i18n";
import { titleKeyForPath, visibleGroups } from "./nav";
import { LanguageSwitcher } from "./LanguageSwitcher";
import { apiRequest } from "@/lib/api/client";

function isActive(pathname: string, to: string) {
  if (to === "/") return pathname === "/";
  if (to === "/analyses") return pathname === "/analyses" || pathname.startsWith("/analyses/strategic") || (/^\/analyses\/[^/]+$/.test(pathname) && pathname !== "/analyses/new");
  return pathname === to;
}

function AppSidebar() {
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const { t, dir } = useI18n();
  return (
    <Sidebar collapsible="icon" side={dir === "rtl" ? "right" : "left"}>
      <div className="flag-rule" aria-hidden />
      <SidebarHeader>
        <Link to="/" className="flex items-center gap-2 px-2 py-2">
          <img
            src={logoMark}
            alt=""
            width={1024}
            height={1024}
            className="h-10 w-10 shrink-0 object-contain"
          />
          <div className="leading-tight group-data-[collapsible=icon]:hidden">
            <p className="font-display text-sm font-semibold text-sidebar-accent-foreground">{t("common.appName")}</p>
            <p className="text-xs text-sidebar-foreground/70">{t("common.appSub")}</p>
          </div>
        </Link>
      </SidebarHeader>
      <SidebarContent>
        {visibleGroups(null).map((group) => (
          <SidebarGroup key={group.label}>
            <SidebarGroupLabel>{t(group.label)}</SidebarGroupLabel>
            <SidebarGroupContent>
              <SidebarMenu>
                {group.items.map((item) => (
                  <SidebarMenuItem key={item.to}>
                    <SidebarMenuButton asChild isActive={isActive(pathname, item.to)} tooltip={t(item.label)}>
                      <Link to={item.to}>
                        <item.icon aria-hidden />
                        <span>{t(item.label)}</span>
                      </Link>
                    </SidebarMenuButton>
                  </SidebarMenuItem>
                ))}
              </SidebarMenu>
            </SidebarGroupContent>
          </SidebarGroup>
        ))}
      </SidebarContent>
      <SidebarFooter>
        <div className="space-y-1 px-2 pb-2 text-[11px] leading-snug text-sidebar-foreground/60 group-data-[collapsible=icon]:hidden">
          <p>{t("common.footerNote")}</p>
          <p>{t("navx.roleNote")}</p>
        </div>
      </SidebarFooter>
    </Sidebar>
  );
}

function TopBar() {
  async function handleLogout() {
    try {
      await apiRequest<{ message: string }>("/api/v1/auth/logout", {
        method: "POST",
      });
      window.location.assign("/login");
    } catch {
      alert("تعذر تسجيل الخروج. يرجى المحاولة مرة أخرى.");
    }
  }

  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const { theme, toggle } = useTheme();
  const { t } = useI18n();
  return (
    <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b bg-background/90 px-4 backdrop-blur">
      <SidebarTrigger aria-label={t("common.toggleNav")} className="rtl:-scale-x-100" />
      <Separator orientation="vertical" className="h-5" />
      <h2 className="truncate text-sm font-medium">{t(titleKeyForPath(pathname))}</h2>
      <div className="ms-auto flex items-center gap-1 sm:gap-2">
        <LanguageSwitcher />
        <Button variant="ghost" size="icon" onClick={toggle} aria-label={theme === "dark" ? t("common.switchToLight") : t("common.switchToDark")}>
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </Button>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="ghost" size="icon" aria-label={t("common.profileMenu")} className="rounded-full">
              <img
                src="/apple-touch-icon.png"
                alt=""
                width={24}
                height={24}
                className="h-6 w-6 rounded-full object-cover ring-1 ring-border"
              />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-56">
            <DropdownMenuLabel className="font-normal">
              <p className="text-sm font-medium">{t("common.notSignedIn")}</p>
              <p className="text-xs text-muted-foreground">{t("common.signInByBackend")}</p>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem onSelect={handleLogout}>
              تسجيل الخروج
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset>
        <TopBar />
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-8"><PageBanner />{children}</main>
      </SidebarInset>
    </SidebarProvider>
  );
}
