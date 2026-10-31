import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { en } from "./locales/en";
import { ar } from "./locales/ar";
import { DEFAULT_LOCALE, UI_LOCALES, type Locale } from "./config";
import type { Dictionary, TKey } from "./types";

export const DICTIONARIES: Record<Locale, Dictionary> = { en, ar };
const STORAGE_KEY = "adip-locale";

type Vars = Record<string, string | number>;

function lookup(dict: Dictionary, key: string): string {
  const v = key.split(".").reduce<unknown>((o, k) => (o && typeof o === "object" ? (o as Record<string, unknown>)[k] : undefined), dict);
  return typeof v === "string" ? v : key;
}

export function translate(dict: Dictionary, key: TKey, vars?: Vars) {
  const s = lookup(dict, key);
  return vars ? s.replace(/\{(\w+)\}/g, (_, k: string) => String(vars[k] ?? `{${k}}`)) : s;
}

interface I18nValue {
  locale: Locale;
  dir: "ltr" | "rtl";
  setLocale: (l: Locale) => void;
  t: (key: TKey, vars?: Vars) => string;
  dict: Dictionary;
  formatDate: (iso: string) => string;
  formatNumber: (n: number) => string;
}

const I18nContext = createContext<I18nValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(DEFAULT_LOCALE);

  useEffect(() => {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored && UI_LOCALES.some((l) => l.code === stored)) setLocaleState(stored as Locale);
  }, []);

  const meta = UI_LOCALES.find((l) => l.code === locale) ?? UI_LOCALES[0];

  useEffect(() => {
    document.documentElement.lang = meta.code;
    document.documentElement.dir = meta.dir;
  }, [meta]);

  const setLocale = useCallback((l: Locale) => {
    setLocaleState(l);
    window.localStorage.setItem(STORAGE_KEY, l);
  }, []);

  const value = useMemo<I18nValue>(() => {
    const dict = DICTIONARIES[locale];
    // Western digits in every locale so values and identifiers stay consistent.
    const nf = new Intl.NumberFormat(meta.intl);
    const df = new Intl.DateTimeFormat(meta.intl, { dateStyle: "medium" });
    return {
      locale,
      dir: meta.dir,
      setLocale,
      dict,
      t: (key, vars) => translate(dict, key, vars),
      formatDate: (iso) => {
        const d = new Date(iso);
        return Number.isNaN(d.getTime()) ? iso : df.format(d);
      },
      formatNumber: (n) => nf.format(n),
    };
  }, [locale, meta, setLocale]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

/** English fallback so a missing provider (e.g. during hot reload) never blanks the app. */
const FALLBACK: I18nValue = {
  locale: DEFAULT_LOCALE,
  dir: "ltr",
  setLocale: () => {},
  dict: en,
  t: (key, vars) => translate(en, key, vars),
  formatDate: (iso) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso : new Intl.DateTimeFormat("en-US", { dateStyle: "medium" }).format(d);
  },
  formatNumber: (n) => new Intl.NumberFormat("en-US").format(n),
};

export function useI18n() {
  return useContext(I18nContext) ?? FALLBACK;
}
