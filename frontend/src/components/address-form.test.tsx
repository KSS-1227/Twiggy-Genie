/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AddressForm } from "./address-form";

const approximate = vi.fn().mockResolvedValue({
  city: "Mumbai",
  latitude: 19.076,
  longitude: 72.8777,
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  approximate.mockClear();
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: undefined,
  });
});

it("asks for device location only after click and requires address confirmation", async () => {
  const getCurrentPosition = vi.fn((success: PositionCallback) =>
    success({ coords: { latitude: 19.076, longitude: 72.8777 } } as GeolocationPosition),
  );
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition },
  });
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<AddressForm city="Mumbai" onSave={onSave} onApproximate={approximate} />);
  expect(getCurrentPosition).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Use my current location" }));
  expect(getCurrentPosition).toHaveBeenCalledOnce();
  expect(screen.getByText(/device’s current position/)).toBeTruthy();
  expect(screen.getByLabelText(/matches the delivery address/)).toBeTruthy();
  expect(screen.queryByLabelText(/latitude|longitude/i)).toBeNull();
  fireEvent.change(screen.getByLabelText("Label (e.g. Home, Work)"), { target: { value: "Home" } });
  fireEvent.change(screen.getByLabelText("Address & landmark"), { target: { value: "Near station" } });
  fireEvent.click(screen.getByLabelText(/matches the delivery address/));
  fireEvent.click(screen.getByRole("button", { name: "Confirm & save address" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ latitude: 19.076, longitude: 72.8777 })));
});

it("offers and saves an approximate city location after permission is denied", async () => {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (_success: PositionCallback, failure: PositionErrorCallback) =>
        failure({ code: 1, message: "denied" } as GeolocationPositionError),
    },
  });
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<AddressForm city="Mumbai" onSave={onSave} onApproximate={approximate} />);
  fireEvent.click(screen.getByRole("button", { name: "Use my current location" }));
  expect(screen.getByRole("status").textContent).toMatch(/permission was denied/i);
  fireEvent.click(screen.getByRole("button", { name: "Use approximate city location" }));
  await waitFor(() => expect(screen.getByText(/approximate city location for Mumbai/)).toBeTruthy());
  expect(approximate).toHaveBeenCalledWith("Mumbai");
  expect(screen.getAllByText(/ETA will be estimated/).length).toBeGreaterThan(0);
  fireEvent.change(screen.getByLabelText("Label (e.g. Home, Work)"), { target: { value: "Home" } });
  fireEvent.change(screen.getByLabelText("Address & landmark"), { target: { value: "Near station" } });
  fireEvent.click(screen.getByLabelText(/confirm it represents the delivery city/));
  fireEvent.click(screen.getByRole("button", { name: "Confirm & save address" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ latitude: 19.076, longitude: 72.8777 })));
});

it("explains when approximate city coordinates are unavailable", async () => {
  approximate.mockRejectedValueOnce(new Error("not configured"));
  render(<AddressForm city="Mumbai" onSave={vi.fn()} onApproximate={approximate} />);
  fireEvent.click(screen.getByRole("button", { name: "Use my current location" }));
  fireEvent.click(screen.getByRole("button", { name: "Use approximate city location" }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toMatch(/not configured for Mumbai/));
});

it("keeps the address form stacked and controls touch-sized on narrow screens", () => {
  render(<AddressForm city="Mumbai" onSave={vi.fn()} onApproximate={approximate} />);
  const button = screen.getByRole("button", { name: "Use my current location" });
  expect(button.className).toContain("min-h-11");
  expect(screen.getByLabelText("City").parentElement?.parentElement?.className).toContain("sm:grid-cols-2");
  expect(screen.queryByLabelText(/latitude|longitude/i)).toBeNull();
});
