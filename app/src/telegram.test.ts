import { afterEach, expect, it, vi } from "vitest";
import { getInitData, getStartParam, haptic, initTelegram } from "./telegram";

function telegramStub(overrides: Record<string, unknown> = {}) {
  const stub = {
    expand: vi.fn(),
    setHeaderColor: vi.fn(),
    setBackgroundColor: vi.fn(),
    setBottomBarColor: vi.fn(),
    initData: "query_id=abc&hash=def",
    themeParams: {},
    ...overrides,
  };
  (window as any).Telegram = { WebApp: stub };
  return stub;
}

afterEach(() => {
  delete (window as any).Telegram;
});

it("expands and paints the chrome in club colours, never the Telegram theme", () => {
  const stub = telegramStub({ themeParams: { bg_color: "#000000" } });
  initTelegram();
  expect(stub.expand).toHaveBeenCalled();
  expect(stub.setHeaderColor).toHaveBeenCalledWith("#FDF2F4");
  expect(stub.setBackgroundColor).toHaveBeenCalledWith("#FDF2F4");
  expect(stub.setBottomBarColor).toHaveBeenCalledWith("#FDF2F4");
});

it("throws outside Telegram rather than rendering a broken app", () => {
  delete (window as any).Telegram;
  expect(() => initTelegram()).toThrow(/Telegram/);
});

it("does not throw when a chrome call does: an old client only has default colours", () => {
  // Below Bot API 6.9 setHeaderColor throws WebAppHeaderColorKeyInvalid for a hex colour.
  const stub = telegramStub({
    setHeaderColor: vi.fn(() => {
      throw new Error("WebAppHeaderColorKeyInvalid");
    }),
  });
  expect(() => initTelegram()).not.toThrow();
  // One failing call must not stop the ones after it.
  expect(stub.setBackgroundColor).toHaveBeenCalledWith("#FDF2F4");
  expect(stub.setBottomBarColor).toHaveBeenCalledWith("#FDF2F4");
});

it("survives every chrome call throwing, and an SDK that lacks them", () => {
  const boom = () => {
    throw new Error("unsupported");
  };
  telegramStub({ expand: boom, setHeaderColor: boom, setBackgroundColor: boom, setBottomBarColor: boom });
  expect(() => initTelegram()).not.toThrow();
  (window as any).Telegram = { WebApp: { initData: "x" } };
  expect(() => initTelegram()).not.toThrow();
});

it("returns the raw initData string for the server to validate", () => {
  telegramStub();
  expect(getInitData()).toBe("query_id=abc&hash=def");
});

it("returns the startapp payload, or an empty string when the app was opened plainly", () => {
  telegramStub({ initDataUnsafe: { start_param: "join_abc123" } });
  expect(getStartParam()).toBe("join_abc123");
  telegramStub();
  expect(getStartParam()).toBe("");
  telegramStub({ initDataUnsafe: {} });
  expect(getStartParam()).toBe("");
});

it("taps the haptic engine when Telegram has one", () => {
  const impactOccurred = vi.fn();
  telegramStub({ HapticFeedback: { impactOccurred } });
  haptic();
  expect(impactOccurred).toHaveBeenCalledWith("light");
});

it("does nothing, and does not throw, when there is no haptic engine", () => {
  telegramStub(); // an older client or a plain browser: the SDK loads but has no HapticFeedback
  expect(() => haptic()).not.toThrow();
  delete (window as any).Telegram;
  expect(() => haptic()).not.toThrow();
});
