import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { L10nProvider, useT } from "./i18n";

function BooksCount({ n }: { n: number }) {
  const t = useT();
  return <p>{t("books-count", { count: n })}</p>;
}

it("renders Ukrainian plural categories", () => {
  render(
    <L10nProvider locale="uk">
      <BooksCount n={5} />
    </L10nProvider>,
  );
  expect(screen.getByText("5 книжок")).toBeInTheDocument();
});

it.each([
  [1, "1 книжка"],
  [3, "3 книжки"],
  [21, "21 книжка"],
  [0, "0 книжок"],
])("uk: %i -> %s", (n, expected) => {
  render(
    <L10nProvider locale="uk">
      <BooksCount n={n} />
    </L10nProvider>,
  );
  expect(screen.getByText(expected)).toBeInTheDocument();
});

it("renders English", () => {
  render(
    <L10nProvider locale="en">
      <BooksCount n={1} />
    </L10nProvider>,
  );
  expect(screen.getByText("1 book")).toBeInTheDocument();
});

it("falls back to English for an unsupported locale", () => {
  render(
    <L10nProvider locale="xx">
      <BooksCount n={2} />
    </L10nProvider>,
  );
  expect(screen.getByText("2 books")).toBeInTheDocument();
});

it("throws for a missing message instead of showing a raw key", () => {
  function Missing() {
    return <p>{useT()("no-such-message")}</p>;
  }
  const quiet = vi.spyOn(console, "error").mockImplementation(() => {});
  expect(() =>
    render(
      <L10nProvider locale="en">
        <Missing />
      </L10nProvider>,
    ),
  ).toThrow(/no-such-message/);
  quiet.mockRestore();
});
