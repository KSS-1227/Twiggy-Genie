"use client";

import { useState } from "react";
import { MapPin } from "lucide-react";

export type AddressInput = {
  id?: string;
  label: string;
  details: string;
  city: string;
  latitude: number;
  longitude: number;
  is_default: boolean;
};

export function AddressForm({
  initial,
  city,
  onSave,
  onCancel,
}: {
  initial?: AddressInput | null;
  city?: string | null;
  onSave: (value: Omit<AddressInput, "id">) => Promise<void>;
  onCancel?: () => void;
}) {
  const [latitude, setLatitude] = useState(
    initial ? String(initial.latitude) : "",
  );
  const [longitude, setLongitude] = useState(
    initial ? String(initial.longitude) : "",
  );
  const [locationState, setLocationState] = useState<
    "idle" | "loading" | "success" | "denied" | "unavailable"
  >("idle");
  const [confirmed, setConfirmed] = useState(Boolean(initial));
  const [saving, setSaving] = useState(false);

  function locate() {
    if (!navigator.geolocation) {
      setLocationState("unavailable");
      return;
    }
    setLocationState("loading");
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        setLatitude(coords.latitude.toFixed(6));
        setLongitude(coords.longitude.toFixed(6));
        setConfirmed(false);
        setLocationState("success");
      },
      (error) => setLocationState(error.code === 1 ? "denied" : "unavailable"),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  }

  return (
    <form
      className="grid gap-3 border-t border-[#efe7dc] pt-4"
      onSubmit={async (event) => {
        event.preventDefault();
        if (!confirmed || !Number.isFinite(Number(latitude)) || !Number.isFinite(Number(longitude))) return;
        const data = new FormData(event.currentTarget);
        setSaving(true);
        try {
          await onSave({
            label: String(data.get("label")),
            details: String(data.get("details")),
            city: String(data.get("city")),
            latitude: Number(latitude),
            longitude: Number(longitude),
            is_default: data.get("is_default") === "on",
          });
        } finally {
          setSaving(false);
        }
      }}
    >
      <h3 className="text-sm font-bold text-[#1e1916]">
        {initial ? `Edit “${initial.label}”` : "Add a new address"}
      </h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <label>
          Label (e.g. Home, Work)
          <input name="label" required defaultValue={initial?.label || ""} />
        </label>
        <label>
          Address & landmark
          <input name="details" required defaultValue={initial?.details || ""} />
        </label>
        <label>
          City
          <input name="city" required defaultValue={initial?.city || city || ""} />
        </label>
      </div>

      <div className="rounded-xl border border-[#e7ddd0] bg-[#fcf9f4] p-3">
        <button
          type="button"
          onClick={locate}
          disabled={locationState === "loading"}
          className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-[#e7ddd0] bg-white px-3.5 text-sm font-semibold text-[#3f3732] disabled:opacity-60"
          aria-label="Use my current location"
        >
          <MapPin size={16} />
          {locationState === "loading" ? "Finding your location…" : "Use my current location"}
        </button>
        <p className="mt-2 text-xs leading-5 text-[#6c625b]" role="status" aria-live="polite">
          {locationState === "success"
            ? "Location detected. These coordinates are your device’s current position and may differ from the delivery address above. Confirm they are suitable before saving."
            : locationState === "denied"
              ? "Location permission was denied. You can still enter coordinates in Advanced location details, or try again after changing browser permissions."
              : locationState === "unavailable"
                ? "Your location is unavailable. Enter coordinates in Advanced location details to continue."
                : "Your browser asks for location permission only after you click this button."}
        </p>
        {locationState === "success" && (
          <>
            <p className="mt-2 text-xs font-semibold text-[#3f3732]">
              Current device coordinates: {latitude}, {longitude}
            </p>
            <label className="mt-3 flex items-start gap-2 text-xs font-medium text-[#3f3732]">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(event) => setConfirmed(event.target.checked)}
                className="mt-0.5"
              />
              I confirm these are the coordinates to use for delivery estimates.
            </label>
          </>
        )}
      </div>

      <details className="rounded-xl border border-[#e7ddd0] px-3 py-2.5">
        <summary className="cursor-pointer text-sm font-semibold text-[#3f3732]">
          Advanced location details
        </summary>
        <p className="mt-2 text-xs leading-5 text-[#6c625b]">
          Enter a map pin if browser location is unavailable. City-center coordinates are approximate, so delivery ETAs based on them are estimates; they are not treated as your typed street address.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label>
            Latitude
            <input
              inputMode="decimal"
              name="latitude"
              type="number"
              min="-90"
              max="90"
              step="any"
              required
              value={latitude}
              onChange={(event) => {
                setLatitude(event.target.value);
                setConfirmed(false);
              }}
            />
          </label>
          <label>
            Longitude
            <input
              inputMode="decimal"
              name="longitude"
              type="number"
              min="-180"
              max="180"
              step="any"
              required
              value={longitude}
              onChange={(event) => {
                setLongitude(event.target.value);
                setConfirmed(false);
              }}
            />
          </label>
        </div>
        {locationState !== "success" && (
          <label className="mt-3 flex items-start gap-2 text-xs font-medium text-[#3f3732]">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
              className="mt-0.5"
            />
            I checked these coordinates and confirm they are suitable for this delivery address.
          </label>
        )}
      </details>

      <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
        <label className="!flex items-center gap-2 font-medium">
          <input type="checkbox" name="is_default" defaultChecked={initial?.is_default} />
          Default address
        </label>
        <div className="flex gap-2">
          {onCancel && (
            <button type="button" onClick={onCancel} className="border border-[#e7ddd0] bg-white px-4">
              Cancel edit
            </button>
          )}
          <button className="primary px-5" disabled={saving || !confirmed || !latitude || !longitude}>
            {saving ? "Saving…" : "Confirm & save address"}
          </button>
        </div>
      </div>
    </form>
  );
}
