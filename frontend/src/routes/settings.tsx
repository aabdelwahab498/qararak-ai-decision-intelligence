import { createFileRoute } from "@tanstack/react-router";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/common/ui-states";
import { useTheme } from "@/hooks/use-theme";
import { getApiBaseUrl } from "@/lib/api/client";
import { useBackendState } from "@/components/layout/BackendStatus";
import { useI18n } from "@/i18n";
import { CONTENT_LANGUAGES, UI_LOCALES } from "@/i18n/config";

export const Route = createFileRoute("/settings")({
  head: () => ({
    meta: [
      { title: "Settings — AI Decision Intelligence Platform" },
      { name: "description", content: "Profile, appearance, language, and backend connection settings." },
      { property: "og:title", content: "Settings — AI Decision Intelligence Platform" },
      { property: "og:description", content: "Profile, appearance, language, and backend connection settings." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Settings,
});

function Settings() {
  const { theme, setTheme } = useTheme();
  const { t, locale, setLocale } = useI18n();
  const base = getApiBaseUrl();
  const backend = useBackendState();
  return (
    <div className="space-y-6">
      <PageHeader title={t("settings.title")} />
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="text-base">{t("settings.profile")}</CardTitle><CardDescription>{t("settings.profileDesc")}</CardDescription></CardHeader>
          <CardContent className="text-sm text-muted-foreground">{t("settings.profileText")}</CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">{t("settings.appearance")}</CardTitle></CardHeader>
          <CardContent className="flex gap-2">
            {(["light", "dark"] as const).map((m) => (
              <Button key={m} variant={theme === m ? "default" : "outline"} onClick={() => setTheme(m)} aria-pressed={theme === m}>
                {t(`settings.${m}`)}
              </Button>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">{t("common.interfaceLanguage")}</CardTitle><CardDescription>{t("settings.languageDesc")}</CardDescription></CardHeader>
          <CardContent className="flex gap-2">
            {UI_LOCALES.map((l) => (
              <Button key={l.code} lang={l.code} variant={locale === l.code ? "default" : "outline"} onClick={() => setLocale(l.code)} aria-pressed={locale === l.code}>
                {l.nativeName}
              </Button>
            ))}
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle className="text-base">{t("settings.contentLanguages")}</CardTitle><CardDescription>{t("settings.contentLanguagesDesc")}</CardDescription></CardHeader>
          <CardContent>
            <ul className="flex flex-wrap gap-2">
              {CONTENT_LANGUAGES.map((l) => (
                <li key={l.code} className="rounded-md border px-2 py-1 text-xs">
                  <span lang={l.code} dir={l.dir}>{l.nativeName}</span> <span className="font-mono text-muted-foreground">{l.code}</span> · {t("wizard.lang.untested")}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
        <Card className="md:col-span-2">
          <CardHeader><CardTitle className="text-base">{t("settings.api")}</CardTitle><CardDescription>{t("settings.apiDesc")}</CardDescription></CardHeader>
          <CardContent className="space-y-1 text-sm">
            <p>{t("settings.baseUrl")}: <span className="font-mono text-xs" dir="ltr">{base ?? t("settings.notConfigured")}</span></p>
            <p>{t("settings.status")}: {t(`backend.${backend}`)}</p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
