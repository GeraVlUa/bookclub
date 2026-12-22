import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { Cover } from "./Cover";

const get = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ api: { get } }));

beforeEach(() => {
  get.mockReset();
  get.mockResolvedValue({ data: new Blob(["x"], { type: "image/jpeg" }), response: { status: 200 } });
  let n = 0;
  URL.createObjectURL = vi.fn(() => `blob:cover-${++n}`);
  URL.revokeObjectURL = vi.fn();
});

it("fetches the cover through the API client, which carries the session token", async () => {
  render(<Cover bookId={5} hasCover title="Твоя вина" />);
  const img = await screen.findByRole("img", { name: "Твоя вина" });
  expect(img.tagName).toBe("IMG");
  expect(img).toHaveAttribute("src", "blob:cover-1");
  expect(get).toHaveBeenCalledWith(
    "/api/books/{book_id}/cover",
    expect.objectContaining({ params: { path: { book_id: 5 } }, parseAs: "blob" }),
  );
});

it("shows a placeholder with the title while the cover loads", () => {
  get.mockReturnValue(new Promise(() => {}));
  render(<Cover bookId={5} hasCover title="Твоя вина" />);
  expect(screen.getByText("Твоя вина")).toBeInTheDocument();
  expect(document.querySelector("img")).toBeNull();
});

it("shows the placeholder and fetches nothing for a book without a cover", () => {
  render(<Cover bookId={5} hasCover={false} title="Без обкладинки" />);
  expect(screen.getByText("Без обкладинки")).toBeInTheDocument();
  expect(get).not.toHaveBeenCalled();
});

it("falls back to the placeholder when the cover cannot be fetched", async () => {
  get.mockResolvedValue({ error: { detail: "no" }, response: { status: 404 } });
  render(<Cover bookId={5} hasCover title="Твоя вина" />);
  await waitFor(() => expect(get).toHaveBeenCalled());
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByText("Твоя вина")).toBeInTheDocument();
});

it("falls back to the placeholder when the request itself fails", async () => {
  get.mockRejectedValue(new TypeError("Failed to fetch"));
  render(<Cover bookId={5} hasCover title="Твоя вина" />);
  await waitFor(() => expect(get).toHaveBeenCalled());
  expect(document.querySelector("img")).toBeNull();
});

it("revokes the object URL when it unmounts", async () => {
  const { unmount } = render(<Cover bookId={5} hasCover title="Твоя вина" />);
  await screen.findByRole("img");
  expect(URL.revokeObjectURL).not.toHaveBeenCalled();
  unmount();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:cover-1");
});

it("revokes the old URL and shows the new cover when the book changes", async () => {
  const { rerender } = render(<Cover bookId={5} hasCover title="Перша" />);
  await screen.findByRole("img", { name: "Перша" });
  rerender(<Cover bookId={6} hasCover title="Друга" />);
  expect(await screen.findByRole("img", { name: "Друга" })).toHaveAttribute("src", "blob:cover-2");
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:cover-1");
});

it("creates no object URL for a response that arrives after unmount", async () => {
  let respond: (value: unknown) => void = () => {};
  get.mockReturnValue(new Promise((resolve) => (respond = resolve)));
  const { unmount } = render(<Cover bookId={5} hasCover title="Твоя вина" />);
  unmount();
  respond({ data: new Blob(["x"]), response: { status: 200 } });
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(URL.createObjectURL).not.toHaveBeenCalled();
});

it("never shows a revoked URL when the book changes and then changes back", async () => {
  const { rerender } = render(<Cover bookId={5} hasCover title="Перша" />);
  await screen.findByRole("img", { name: "Перша" }); // blob:cover-1
  get.mockReturnValue(new Promise(() => {})); // the second book never answers in this test
  rerender(<Cover bookId={6} hasCover title="Друга" />);
  get.mockResolvedValue({ data: new Blob(["y"]), response: { status: 200 } });
  rerender(<Cover bookId={5} hasCover title="Перша" />);
  // blob:cover-1 is revoked. Whatever shows now must not be it.
  expect(document.querySelector("img[src='blob:cover-1']")).toBeNull();
  const img = await screen.findByRole("img", { name: "Перша" });
  expect(img).toHaveAttribute("src", "blob:cover-2");
});

it("falls back to the placeholder when the picture cannot be decoded", async () => {
  render(<Cover bookId={5} hasCover title="Твоя вина" />);
  fireEvent.error(await screen.findByRole("img"));
  expect(document.querySelector("img")).toBeNull();
  expect(screen.getByText("Твоя вина")).toBeInTheDocument();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:cover-1");
});
