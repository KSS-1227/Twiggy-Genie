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
  onApproximate,
  onCancel,
}: {
  initial?: AddressInput | null;
  city?: string | null;
  onSave: (value: Omit<AddressInput, "id">) => Promise<void>;
  onApproximate: (city: string) => Promise<{ city: string; latitude: number; longitude: number }>;
  onCancel?: () => void;
}) {
  const [cityValue, setCityValue] = useState(initial?.city || city || "");
  const [details, setDetails] = useState(initial?.details || "");
  const [latitude, setLatitude] = useState(
    initial ? String(initial.latitude) : "",
  );
  const [longitude, setLongitude] = useState(
    initial ? String(initial.longitude) : "",
  );
  const [locationState, setLocationState] = useState<
    "idle" | "loading" | "success" | "denied" | "unavailable" | "approximate-loading" | "approximate"
  >("idle");
  const [confirmed, setConfirmed] = useState(Boolean(initial));
  const [saving, setSaving] = useState(false);
  const [fallbackError, setFallbackError] = useState("");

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
        setFallbackError("");
        setConfirmed(false);
        setLocationState("success");
      },
      (error) => setLocationState(error.code === 1 ? "denied" : "unavailable"),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 0 },
    );
  }

  async function fetchApproximateCity() {
    setLocationState("approximate-loading");
    setFallbackError("");
    try {
      const result = await onApproximate(cityValue.trim());
      setLatitude(String(result.latitude));
      setLongitude(String(result.longitude));
      setConfirmed(false);
      setLocationState("approximate");
    } catch {
      setLocationState("unavailable");
      setFallbackError(
        `An approximate city location is not configured for ${cityValue.trim() || "this city"}.`,
      );
    }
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
          <input
            name="details"
            required
            value={details}
            onChange={(event) => {
              setDetails(event.target.value);
              setConfirmed(false);
            }}
          />
        </label>
        <label>
          City
          <input
            name="city"
            required
            value={cityValue}
            onChange={(event) => {
              setCityValue(event.target.value);
              setLatitude("");
              setLongitude("");
              setLocationState("idle");
              setConfirmed(false);
            }}
          />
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
            ? "Your device’s current position was detected. It may differ from the delivery address above. Confirm that it matches the delivery address before saving."
            : locationState === "approximate-loading"
              ? "Finding an approximate city location…"
              : locationState === "approximate"
                ? `Using an approximate city location for ${cityValue}. Delivery ETA will be estimated.`
            : locationState === "denied"
              ? `Location permission was denied. ${fallbackError || "You can use an approximate city location if one is configured."}`
              : locationState === "unavailable"
                ? `Your location is unavailable. ${fallbackError || "You can use an approximate city location if one is configured."}`
                : "Your browser asks for location permission only after you click this button."}
        </p>
        {locationState === "success" && (
          <label className="mt-3 flex items-start gap-2 text-xs font-medium text-[#3f3732]">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(event) => setConfirmed(event.target.checked)}
              className="mt-0.5"
            />
            I confirm this device location matches the delivery address above.
          </label>
        )}
      </div>

      {(locationState === "denied" || locationState === "unavailable") && (
        <button
          type="button"
          disabled={!cityValue.trim()}
          onClick={() => void fetchApproximateCity()}
          className="min-h-11 w-full rounded-lg border border-[#e7ddd0] bg-white px-3.5 text-left text-sm font-semibold text-[#3f3732] disabled:opacity-60"
        >
          Use approximate city location
        </button>
      )}
      {locationState === "approximate" && (
        <label className="flex items-start gap-2 rounded-xl border border-[#e7ddd0] bg-[#fcf9f4] p-3 text-xs font-medium text-[#3f3732]">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
            className="mt-0.5"
          />
          I understand this is approximate and confirm it represents the delivery city. The ETA will be estimated.
        </label>
      )}
      {initial && locationState === "idle" && latitude && longitude && !confirmed && (
        <label className="flex items-start gap-2 rounded-xl border border-[#e7ddd0] bg-[#fcf9f4] p-3 text-xs font-medium text-[#3f3732]">
          <input
            type="checkbox"
            checked={confirmed}
            onChange={(event) => setConfirmed(event.target.checked)}
            className="mt-0.5"
          />
          I confirm the saved location still matches this delivery address.
        </label>
      )}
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
