/**
 * Language configuration.
 * - UI_LOCALES: interface languages with complete translation dictionaries.
 * - CONTENT_LANGUAGES: languages analyses/sources may be written in. "untested"
 *   until verified end-to-end with the connected backend and its models.
 * Add a language by adding a dictionary + an entry here; components need no changes.
 */
export const UI_LOCALES = [
  { code: "en", nativeName: "English", dir: "ltr", intl: "en-US" },
  { code: "ar", nativeName: "العربية", dir: "rtl", intl: "ar-EG-u-nu-latn" },
] as const;

export type Locale = (typeof UI_LOCALES)[number]["code"];
export const DEFAULT_LOCALE: Locale = "en";

export type ContentLanguageSupport = "untested" | "verified";

export const CONTENT_LANGUAGES: { code: string; nativeName: string; dir: "ltr" | "rtl"; support: ContentLanguageSupport }[] = [
  { code: "ar", nativeName: "العربية", dir: "rtl", support: "untested" },
  { code: "en", nativeName: "English", dir: "ltr", support: "untested" },
  { code: "fr", nativeName: "Français", dir: "ltr", support: "untested" },
  { code: "es", nativeName: "Español", dir: "ltr", support: "untested" },
  { code: "de", nativeName: "Deutsch", dir: "ltr", support: "untested" },
];

export const contentLanguageName = (code?: string) => CONTENT_LANGUAGES.find((l) => l.code === code)?.nativeName ?? code ?? "—";
