// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import { getJson } from "../lib/api";
import { Status } from "./status";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test("checks on mount and renders a verified response", async () => {
  const fetcher = vi.fn().mockResolvedValue(Response.json({status:"ok", service:"twiggy-genie", version:"0.1.0"}));
  vi.stubGlobal("fetch", fetcher);
  render(<Status />);
  expect(screen.getByRole("status").textContent).toContain("Checking");
  await screen.findByText("API connected");
  expect(fetcher.mock.calls[0][0]).toMatch(/\/api\/health$/);
});

test("network failure leaves a readable status", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("offline")));
  render(<Status />);
  await screen.findByText("API unavailable");
});

test("rejects malformed success", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({})));
  render(<Status />);
  await screen.findByText("API unavailable");
});

test("aborts a stalled request", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("fetch", (_: string, {signal}: RequestInit) => new Promise((_, reject) => {
    signal?.addEventListener("abort", () => reject(signal.reason));
  }));
  const result = expect(getJson("/api/health")).rejects.toMatchObject({ name: "AbortError" });
  await vi.advanceTimersByTimeAsync(4000);
  await result;
});
