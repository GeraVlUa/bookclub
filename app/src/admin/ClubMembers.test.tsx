import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { api } from "../api/client";
import { L10nProvider } from "../i18n";
import { SessionContext } from "../session";
import { readySession } from "../test-fixture";
import { ClubMembers } from "./ClubMembers";

const get = vi.hoisted(() => vi.fn());
const patch = vi.hoisted(() => vi.fn());
const post = vi.hoisted(() => vi.fn());
const del = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get, patch, post, del } }));

const OWNER = { user_id: 7, first_name: "Natalia", last_name: null, username: null, photo_url: null, role: "owner" };
const OLYA = { user_id: 8, first_name: "Оля", last_name: null, username: "olya", photo_url: null, role: "member" };

function renderMembers(over: Partial<ReturnType<typeof readySession>> = {}) {
  const refreshClubSession = vi.fn(async () => true);
  const value = readySession({ role: "owner", refreshClubSession, ...over });
  render(
    <L10nProvider locale="en">
      <SessionContext value={value}>
        <ClubMembers />
      </SessionContext>
    </L10nProvider>,
  );
  return { refreshClubSession };
}

beforeEach(() => {
  get.mockReset();
  patch.mockReset();
  post.mockReset();
  del.mockReset();
  get.mockResolvedValue({ data: [OWNER, OLYA], response: { status: 200 } });
});

it("renders nothing for a member without the permission", () => {
  const { container } = render(
    <L10nProvider locale="en">
      <SessionContext value={readySession({ role: "member" })}>
        <ClubMembers />
      </SessionContext>
    </L10nProvider>,
  );
  expect(container).toBeEmptyDOMElement();
  expect(get).not.toHaveBeenCalled();
});

it("lists the members with their roles, and gives the owner no actions on herself", async () => {
  renderMembers();
  expect(await screen.findByText("Natalia")).toBeInTheDocument();
  expect(screen.getByText("Оля")).toBeInTheDocument();
  expect(screen.getByText("@olya")).toBeInTheDocument();
  expect(screen.getAllByText("Owner")).toHaveLength(1);
  expect(screen.getByText("Member")).toBeInTheDocument();
  expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(1); // only Оля's
});

it("changes a role and shows the new one", async () => {
  patch.mockResolvedValue({ data: { ...OLYA, role: "moderator" }, response: { status: 200 } });
  renderMembers();
  await screen.findByText("Оля");
  fireEvent.click(screen.getByRole("button", { name: "Make moderator" }));

  expect(await screen.findByRole("button", { name: "Make member" })).toBeInTheDocument();
  expect(screen.queryByText("Member")).not.toBeInTheDocument();
  expect(patch).toHaveBeenCalledWith("/api/clubs/current/members/{user_id}", {
    params: { path: { user_id: 8 } },
    body: { role: "moderator" },
  });
});

it("removes a member after an explicit yes, and not after a no", async () => {
  del.mockResolvedValue({ data: undefined, response: { status: 204 } });
  renderMembers();
  await screen.findByText("Оля");

  fireEvent.click(screen.getByRole("button", { name: "Remove" }));
  expect(screen.getByText("Remove Оля from the club?")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(del).not.toHaveBeenCalled();
  expect(screen.getByText("Оля")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Remove" })); // the action…
  fireEvent.click(screen.getByRole("button", { name: "Remove" })); // …then the explicit yes
  await waitFor(() => expect(del).toHaveBeenCalledWith("/api/clubs/current/members/{user_id}", {
    params: { path: { user_id: 8 } },
  }));
  expect(screen.queryByText("Оля")).not.toBeInTheDocument();
});

it("hands the club over, then asks the server for the new rights", async () => {
  post.mockResolvedValue({ data: {}, response: { status: 200 } });
  const { refreshClubSession } = renderMembers();
  await screen.findByText("Оля");
  fireEvent.click(screen.getByRole("button", { name: "Make owner" }));
  expect(screen.getByText("Hand the club to Оля? You will become a moderator.")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Hand over" }));
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith("/api/clubs/current/ownership", {
      body: { user_id: 8 },
    }),
  );
  expect(refreshClubSession).toHaveBeenCalled();
  // The list is fetched again: the handover changed who owns the club.
  await waitFor(() => expect(get.mock.calls.filter(([path]) => path === "/api/clubs/current/members")).toHaveLength(2));
});

it("says so when a change is refused", async () => {
  patch.mockResolvedValue({ data: undefined, response: { status: 403 } });
  renderMembers();
  await screen.findByText("Оля");
  fireEvent.click(screen.getByRole("button", { name: "Make moderator" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Could not update the member. Try again.");
});

it("offers a retry when the list cannot be loaded", async () => {
  get.mockResolvedValue({ data: undefined, response: { status: 500 } });
  renderMembers();
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Could not load the members. Check your connection and try again.",
  );
  get.mockResolvedValue({ data: [OWNER, OLYA], response: { status: 200 } });
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Оля")).toBeInTheDocument();
});
