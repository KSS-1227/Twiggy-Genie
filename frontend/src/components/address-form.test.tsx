/** @vitest-environment jsdom */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { AddressForm } from "./address-form";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: undefined,
  });
});

it("requests location only after click and requires confirmation before saving", async () => {
  const getCurrentPosition = vi.fn((success: PositionCallback) =>
    success({ coords: { latitude: 19.076, longitude: 72.8777 } } as GeolocationPosition),
  );
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition },
  });
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<AddressForm city="Mumbai" onSave={onSave} />);
  expect(getCurrentPosition).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Use my current location" }));
  expect(getCurrentPosition).toHaveBeenCalledOnce();
  expect(screen.getByText(/may differ from the delivery address/)).toBeTruthy();
  expect(screen.getByText(/19.076000, 72.877700/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Confirm & save address" })).toHaveProperty("disabled", true);
  fireEvent.click(screen.getByLabelText(/I confirm these are the coordinates/));
  expect(screen.getByRole("button", { name: "Confirm & save address" })).toHaveProperty("disabled", false);
  fireEvent.change(screen.getByLabelText("Label (e.g. Home, Work)"), { target: { value: "Home" } });
  fireEvent.change(screen.getByLabelText("Address & landmark"), { target: { value: "Near station" } });
  fireEvent.click(screen.getByRole("button", { name: "Confirm & save address" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ latitude: 19.076, longitude: 72.8777 })));
});

it("shows permission-denied guidance with a manual fallback", () => {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (_success: PositionCallback, failure: PositionErrorCallback) =>
        failure({ code: 1, message: "denied" } as GeolocationPositionError),
    },
  });
  render(<AddressForm city="Mumbai" onSave={vi.fn()} />);
  fireEvent.click(screen.getByRole("button", { name: "Use my current location" }));
  expect(screen.getByText(/permission was denied/)).toBeTruthy();
  expect(screen.getByText(/enter coordinates in Advanced location details/)).toBeTruthy();
});

it("explains unavailable location and lets users save confirmed approximate coordinates", async () => {
  const onSave = vi.fn().mockResolvedValue(undefined);
  render(<AddressForm city="Mumbai" onSave={onSave} />);
  fireEvent.click(screen.getByRole("button", { name: "Use my current location" }));
  expect(screen.getByRole("status").textContent).toMatch(/location is unavailable/);
  fireEvent.click(screen.getByText("Advanced location details"));
  expect(screen.getByText(/City-center coordinates are approximate/)).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Label (e.g. Home, Work)"), { target: { value: "Home" } });
  fireEvent.change(screen.getByLabelText("Address & landmark"), { target: { value: "Near station" } });
  fireEvent.change(screen.getByLabelText("City"), { target: { value: "Mumbai" } });
  fireEvent.change(screen.getByLabelText("Latitude"), { target: { value: "19.076" } });
  fireEvent.change(screen.getByLabelText("Longitude"), { target: { value: "72.8777" } });
  fireEvent.click(screen.getByLabelText(/I checked these coordinates/));
  fireEvent.click(screen.getByRole("button", { name: "Confirm & save address" }));
  await waitFor(() => expect(onSave).toHaveBeenCalledWith(expect.objectContaining({ latitude: 19.076, longitude: 72.8777 })));
});

it("keeps the address form stacked and controls touch-sized on narrow screens", () => {
  const { container } = render(<AddressForm city="Mumbai" onSave={vi.fn()} />);
  const locationButton = screen.getByRole("button", { name: "Use my current location" });
  expect(locationButton.className).toContain("min-h-11");
  expect(container.querySelector("details .grid")?.className).toContain("sm:grid-cols-2");
  expect(container.querySelector("details .grid")?.className).toContain("grid gap-3");
});
