import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext, type SessionValue } from "../session";
import { AuthGate } from "./Auth";

const post = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { post, get: vi.fn(), patch: vi.fn(), del: vi.fn() } }));

const OPENED = {
  user: { id: 7, first_name: "Natalia", last_name: null, username: null, photo_url: null },
  clubs: [],
  token: "jwt.value",
};

function answer(status: number, data?: unknown) {
  return { data, response: { status } };
}

function renderAuth() {
  const signedIn = vi.fn();
  const value: SessionValue = {
    status: "auth",
    user: null,
    club: null,
    clubs: [],
    error: null,
    locale: "en",
    retry: () => {},
    signedIn,
  };
  render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <AuthGate />
      </SessionContext>
    </L10nProvider>,
  );
  return { signedIn };
}

function fillLogin(email = "nat@example.com", password = "long-enough") {
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: email } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: password } });
}

beforeEach(() => {
  post.mockReset();
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("sign in", () => {
  it("opens the session the server answered with", async () => {
    post.mockResolvedValue(answer(200, OPENED));
    const { signedIn } = renderAuth();
    fillLogin();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    await waitFor(() => expect(signedIn).toHaveBeenCalledWith(OPENED));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // no error on success
    expect(post).toHaveBeenCalledWith("/api/auth/login", {
      body: { email: "nat@example.com", password: "long-enough" },
    });
  });

  it("says wrong email or password for a 401", async () => {
    post.mockResolvedValue(answer(401));
    renderAuth();
    fillLogin();
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
  });

  it("points at the unconfirmed email for a 403, and can send a new confirmation", async () => {
    post.mockResolvedValue(answer(403));
    renderAuth();
    fillLogin("new@example.com");
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Your email is not confirmed yet. Confirm it first.")).toBeInTheDocument();
    post.mockResolvedValue(answer(202, { message: "on its way" }));
    fireEvent.click(screen.getByRole("button", { name: "Send a new confirmation email" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      "If this address needs confirmation, a new email is on its way.",
    );
    expect(post).toHaveBeenLastCalledWith("/api/auth/resend-verification", {
      body: { email: "new@example.com" },
    });
  });

  it("leads to the register and forgot screens", async () => {
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    expect(screen.getByRole("heading", { name: "Create account" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Back" }));

    fireEvent.click(screen.getByRole("button", { name: "Forgot your password?" }));
    expect(screen.getByRole("heading", { name: "Forgot your password?" })).toBeInTheDocument();
  });
});

describe("register", () => {
  it("creates the account, then offers the confirmation step with the address kept", async () => {
    post.mockResolvedValue(answer(201, { message: "registered" }));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Nat" } });
    fireEvent.change(screen.getByLabelText("Last name"), { target: { value: "K" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText("Almost there")).toBeInTheDocument();
    expect(
      screen.getByText("We sent a confirmation email to nat@example.com. Open the link from it or enter the code."),
    ).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/auth/register", {
      body: {
        email: "nat@example.com",
        password: "long-enough",
        first_name: "Nat",
        last_name: "K",
      },
    });

    fireEvent.click(screen.getByRole("button", { name: "Confirm email" }));
    expect(screen.getByRole("heading", { name: "Confirm your email" })).toBeInTheDocument();
  });

  it("sends an empty last name as null", async () => {
    post.mockResolvedValue(answer(201, { message: "registered" }));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Nat" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByText("Almost there");
    expect(post).toHaveBeenCalledWith("/api/auth/register", {
      body: {
        email: "nat@example.com",
        password: "long-enough",
        first_name: "Nat",
        last_name: null,
      },
    });
  });

  it("says so when the email is already registered", async () => {
    post.mockResolvedValue(answer(409));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Nat" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "taken@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This email is already registered.");
  });

  it("says so when the confirmation email could not be sent", async () => {
    post.mockResolvedValue(answer(503));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Nat" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Could not send the confirmation email. Try again later.",
    );
  });
});

describe("confirm an email", () => {
  it("confirms by code and offers the way to sign in", async () => {
    post.mockResolvedValue(answer(200, { message: "email verified" }));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Nat" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByText("Almost there");
    fireEvent.click(screen.getByRole("button", { name: "Confirm email" }));

    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "123456" } });
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));

    expect(await screen.findByRole("heading", { name: "Email confirmed. You can sign in now." })).toBeInTheDocument();
    expect(post).toHaveBeenLastCalledWith("/api/auth/verify-email", {
      body: { email: "nat@example.com", code: "123456" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Already have an account? Sign in" }));
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("says so when the code is wrong", async () => {
    post.mockResolvedValue(answer(400));
    renderAuth();
    // Straight to the code screen via the login 403 path is covered above; here the code is
    // entered on the verify screen reached from register-done. Instead, test the invalid code:
    fireEvent.click(screen.getByRole("button", { name: "No account yet? Create one" }));
    fireEvent.change(screen.getByLabelText("First name"), { target: { value: "Nat" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-enough" } });
    post.mockResolvedValue(answer(201, { message: "registered" }));
    fireEvent.click(screen.getByRole("button", { name: "Create account" }));
    await screen.findByText("Almost there");
    fireEvent.click(screen.getByRole("button", { name: "Confirm email" }));

    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "000000" } });
    post.mockResolvedValue(answer(400));
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This code is invalid or has expired.");
  });

  it("consumes the emailed link by itself and cleans the address bar", async () => {
    window.history.replaceState(null, "", "/?verify_email=one-time-raw");
    post.mockResolvedValue(answer(200, { message: "email verified" }));
    renderAuth();

    expect(await screen.findByRole("heading", { name: "Email confirmed. You can sign in now." })).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/auth/verify-email", { body: { token: "one-time-raw" } });
    await waitFor(() => expect(window.location.search).toBe(""));
  });

  it("says so when the emailed link is dead", async () => {
    window.history.replaceState(null, "", "/?link_email=used-up");
    post.mockResolvedValue(answer(400));
    renderAuth();
    expect(await screen.findByRole("heading", { name: "This link is invalid or has expired." })).toBeInTheDocument();
  });
});

describe("forgot and reset a password", () => {
  it("sends the reset email without claiming whether the address exists", async () => {
    post.mockResolvedValue(answer(202, { message: "on its way" }));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "Forgot your password?" }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reset email" }));

    expect(await screen.findByRole("heading", { name: "If this address has an account, a reset email is on its way." })).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/auth/forgot-password", {
      body: { email: "nat@example.com" },
    });
  });

  it("lets someone with the emailed code set a new password right away", async () => {
    post.mockResolvedValue(answer(200, { message: "password changed" }));
    renderAuth();
    fireEvent.click(screen.getByRole("button", { name: "Forgot your password?" }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Send reset email" }));
    await screen.findByRole("heading", { name: "If this address has an account, a reset email is on its way." });

    fireEvent.click(screen.getByRole("button", { name: "Enter the code from the email" }));
    expect(screen.getByRole("heading", { name: "New password" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "nat@example.com" } });
    fireEvent.change(screen.getByLabelText("Code"), { target: { value: "654321" } });
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "new-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Set new password" }));

    expect(await screen.findByRole("heading", { name: "Password changed. Sign in with the new password." })).toBeInTheDocument();
    expect(post).toHaveBeenLastCalledWith("/api/auth/reset-password", {
      body: { email: "nat@example.com", code: "654321", new_password: "new-enough" },
    });
  });

  it("resets by the emailed link: a new password, then sign in again", async () => {
    window.history.replaceState(null, "", "/?reset_password=one-time-raw");
    post.mockResolvedValue(answer(200, { message: "password changed" }));
    renderAuth();

    await waitFor(() => expect(window.location.search).toBe(""));
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "new-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Set new password" }));

    expect(await screen.findByRole("heading", { name: "Password changed. Sign in with the new password." })).toBeInTheDocument();
    expect(post).toHaveBeenCalledWith("/api/auth/reset-password", {
      body: { token: "one-time-raw", new_password: "new-enough" },
    });
  });

  it("says so when the reset link is dead", async () => {
    window.history.replaceState(null, "", "/?reset_password=used-up");
    post.mockResolvedValue(answer(400));
    renderAuth();
    await screen.findByRole("heading", { name: "New password" });
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "new-enough" } });
    fireEvent.click(screen.getByRole("button", { name: "Set new password" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This link is invalid or has expired.");
  });
});
