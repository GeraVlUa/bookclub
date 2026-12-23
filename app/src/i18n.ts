import { FluentBundle, FluentResource } from "@fluent/bundle";
import { LocalizationProvider, ReactLocalization, useLocalization } from "@fluent/react";
import { createElement, useMemo, type ReactNode } from "react";

// The same top-level files the server reads, not a copy.
import en from "../../locales/en.ftl?raw";
import ua from "../../locales/ua.ftl?raw";

const SOURCES: Record<string, string> = { en, ua };
const DEFAULT_LOCALE = "en";
// @fluent/bundle needs a valid BCP 47 tag for Ukrainian plural rules and number formatting;
// our own locale code stays `ua` everywhere else.
const RUNTIME_LOCALES: Record<string, string> = { en: "en", ua: "uk" };

function bundleFor(locale: string): FluentBundle {
  const code = locale in SOURCES ? locale : DEFAULT_LOCALE;
  // useIsolating off: no invisible bidi marks around interpolated values.
  const bundle = new FluentBundle(RUNTIME_LOCALES[code], { useIsolating: false });
  bundle.addResource(new FluentResource(SOURCES[code]));
  return bundle;
}

function makeLocalization(locale: string): ReactLocalization {
  return new ReactLocalization([bundleFor(locale)]);
}

export function L10nProvider({ locale, children }: { locale: string; children: ReactNode }) {
  const l10n = useMemo(() => makeLocalization(locale), [locale]);
  return createElement(LocalizationProvider, { l10n, children });
}

type Args = Record<string, string | number>;

/** Returns the translation function. A missing message throws instead of showing a raw key. */
export function useT(): (id: string, args?: Args) => string {
  const { l10n } = useLocalization();
  return (id, args) => {
    const text = l10n.getString(id, args);
    // getString falls back to the id when the message is missing.
    if (text === id && !l10n.getBundle(id)) {
      throw new Error(`missing message ${JSON.stringify(id)}`);
    }
    return text;
  };
}

/** Before anyone has said otherwise, the best guess at the person's language is the phone's. */
export function phoneLocale(): string {
  return navigator.language.toLowerCase().startsWith("uk") ? "ua" : "en";
}

/**
 * One message as plain text, for the place that must not fail: the screen shown when rendering
 * has already failed. Unlike `useT` it never throws and needs no provider: a missing id, an
 * unknown locale or a broken translation layer all give back `fallback`, the English text the
 * caller wrote beside it.
 */
export function safeText(locale: string, id: string, fallback: string): string {
  try {
    const bundle = bundleFor(locale);
    const message = bundle.getMessage(id);
    return message?.value ? bundle.formatPattern(message.value) : fallback;
  } catch {
    return fallback;
  }
}
