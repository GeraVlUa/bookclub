import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, it } from "vitest";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession, testUser } from "../test-fixture";
import { More } from "../tabs/More";

// Renders a screen under a chosen session, with no network. Presentation only: whether the
// server would honour the request is covered by the server's own tests.
function renderWithSession(ui: ReactNode, { role }: { role: "owner" | "moderator" | "member" }, locale = "ua") {
  const value = readySession({ role, user: testUser({ first_name: "Наталя" }) });
  return render(
    <L10nProvider locale={locale}>
      <SessionContext value={value}>{ui}</SessionContext>
    </L10nProvider>,
  );
}

it("renders the admin block for an owner", () => {
  renderWithSession(<More />, { role: "owner" });
  expect(screen.getByText(/нове читання/i)).toBeInTheDocument();
  expect(screen.getByText("тільки для вас")).toBeInTheDocument();
});

it("renders it for a moderator too: readings are theirs to manage", () => {
  renderWithSession(<More />, { role: "moderator" });
  expect(screen.getByText(/нове читання/i)).toBeInTheDocument();
});

it("renders nothing of it for a plain member", () => {
  renderWithSession(<More />, { role: "member" });
  expect(screen.getByText("Наталя")).toBeInTheDocument(); // the tab itself did render
  expect(screen.queryByText(/нове читання/i)).not.toBeInTheDocument();
  expect(screen.queryByText("тільки для вас")).not.toBeInTheDocument();
});

it("shows the admin block in English too, and the name exactly as entered", () => {
  renderWithSession(<More />, { role: "owner" }, "en");
  expect(screen.getByText("New reading")).toBeInTheDocument();
  expect(screen.getByText("Наталя")).toBeInTheDocument();
});

it("shows a whole emoji as the avatar initial, not half of it", () => {
  const value = readySession({
    user: testUser({ id: 8, first_name: "👩‍👩‍👧 Mum" }),
    role: "member",
  });
  const { container } = render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <More />
      </SessionContext>
    </L10nProvider>,
  );
  expect(container.querySelector(".av")).toHaveTextContent(/^👩‍👩‍👧$/);
});
