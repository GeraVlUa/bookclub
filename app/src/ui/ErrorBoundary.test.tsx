import { fireEvent, render, screen } from "@testing-library/react";
import { FluentBundle } from "@fluent/bundle";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { L10nProvider, safeText, useT } from "../i18n";
import { ErrorBoundary } from "./ErrorBoundary";

// A message id that exists in no locale: what a forgotten key looks like at runtime.
function MissingKey() {
  const t = useT();
  return <p>{t("this-key-was-never-written")}</p>;
}

function setPhoneLanguage(language: string) {
  vi.spyOn(navigator, "language", "get").mockReturnValue(language);
}

beforeEach(() => {
  // React logs every caught render error; that noise is expected here.
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  vi.restoreAllMocks();
});

it("shows a way back instead of a white screen when a translation key is missing", () => {
  setPhoneLanguage("en-US");
  render(
    <ErrorBoundary>
      <L10nProvider locale="en">
        <MissingKey />
      </L10nProvider>
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
  expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
});

it("speaks the phone's language when it can: the session's locale is not known out here", () => {
  setPhoneLanguage("uk-UA");
  render(
    <ErrorBoundary>
      <L10nProvider locale="ua">
        <MissingKey />
      </L10nProvider>
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Щось пішло не так");
  expect(screen.getByRole("button", { name: "Перезавантажити" })).toBeInTheDocument();
});

it("renders its children untouched when nothing is wrong", () => {
  render(
    <ErrorBoundary>
      <p>all well</p>
    </ErrorBoundary>,
  );
  expect(screen.getByText("all well")).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});

it("reloads the page from the button", () => {
  setPhoneLanguage("en");
  const reload = vi.fn();
  vi.spyOn(window, "location", "get").mockReturnValue({ ...window.location, reload } as Location);
  render(
    <ErrorBoundary>
      <L10nProvider locale="en">
        <MissingKey />
      </L10nProvider>
    </ErrorBoundary>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Reload" }));
  expect(reload).toHaveBeenCalledTimes(1);
});

it("cannot fail for the very reason it was called: with the translation layer itself broken, it still shows plain English", () => {
  // The trap: a fallback built on useT would throw on the same missing key and unmount everything.
  setPhoneLanguage("ua");
  vi.spyOn(FluentBundle.prototype, "getMessage").mockImplementation(() => {
    throw new Error("the translation layer is down");
  });
  render(
    <ErrorBoundary>
      <MissingKeyWithoutProvider />
    </ErrorBoundary>,
  );
  expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong");
  expect(screen.getByRole("button", { name: "Reload" })).toBeInTheDocument();
});

function MissingKeyWithoutProvider(): never {
  throw new Error("no provider");
}

it("safeText never throws: a missing id or an unknown locale gives the plain text it was handed", () => {
  expect(safeText("ua", "app-crashed-title", "plain")).toBe("Щось пішло не так");
  expect(safeText("en", "app-crashed-title", "plain")).toBe("Something went wrong");
  expect(safeText("xx", "app-crashed-title", "plain")).toBe("Something went wrong");
  expect(safeText("en", "no-such-id", "plain")).toBe("plain");
});
