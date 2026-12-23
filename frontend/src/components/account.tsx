import { useEffect, useState } from "react";
import Image from "next/image";
import {
  Check,
  Eye,
  EyeOff,
  MapPin,
  Pencil,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { api, Profile } from "../lib/commerce";
import { Brand } from "./food";

export function Login({ done }: { done: () => Promise<void> }) {
  const [signup, S] = useState(false);
  const [show, V] = useState(false);
  const [msg, M] = useState("");
  const [busy, B] = useState(false);

  return (
    <main className="login">
      <section className="poster">
        <Image
          src="/food/hero-feast.webp"
          alt="Warm Indian food feast with saffron biryani, curry, and naan"
          fill
          priority
          sizes="(max-width: 900px) 100vw, 55vw"
          className="posterMedia"
        />
        <div className="posterScrim" aria-hidden="true" />
        <div className="posterContent">
          <Brand inverted />
        </div>
        <div className="posterContent mt-auto max-w-lg pt-10">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold text-[#ffd8c4] backdrop-blur-sm">
            <Sparkles size={13} /> AI Food Concierge
          </span>
          <h1 className="mt-4 text-3xl font-extrabold leading-[1.08] tracking-tight text-white sm:text-5xl">
            Your next meal,
            <br />
            with Genie.
          </h1>
          <p className="mt-3 max-w-md text-sm leading-relaxed text-[#f2e4d8] sm:text-base">
            Describe what you crave in English or Hinglish, discover local
            dishes matched to your budget and allergens, and track simulated
            orders live.
          </p>
        </div>
      </section>

      <div className="flex items-center justify-center p-6 sm:p-10">
        <form
          className="w-full max-w-md rounded-3xl border border-[#e7ddd0] bg-white p-7 shadow-[var(--shadow-md)] sm:p-9"
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            B(true);
            M("");
            try {
              const r = await api<{ verification_required: boolean }>(
                "auth/" + (signup ? "signup" : "login"),
                "POST",
                Object.fromEntries(new FormData(e.currentTarget)),
              );
              if (r.verification_required)
                M("Check your email to verify your account, then sign in.");
              else await done();
            } catch {
              M(
                "Unable to sign in. Check your email and password or try again.",
              );
            } finally {
              B(false);
            }
          }}
        >
          <span className="text-xs font-bold uppercase tracking-widest text-[#c94210]">
            TWIGGY GENIE
          </span>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight text-[#1e1916]">
            {signup ? "Create an account" : "Welcome back"}
          </h1>
          <p className="mt-1 text-sm text-[#6c625b]">
            {signup
              ? "Set up your dining profile in seconds."
              : "Sign in to continue your meals and carts."}
          </p>

          <div className="mt-5 grid gap-4">
            <label>
              Email
              <input
                name="email"
                type="email"
                required
                autoComplete="email"
                placeholder="you@example.com"
              />
            </label>

            <label>
              Password
              <div className="relative">
                <input
                  name="password"
                  type={show ? "text" : "password"}
                  minLength={signup ? 8 : 1}
                  required
                  autoComplete={signup ? "new-password" : "current-password"}
                  placeholder={signup ? "At least 8 characters" : "••••••••"}
                  className="!pr-11"
                />
                <button
                  type="button"
                  aria-label="Toggle password visibility"
                  onClick={() => V(!show)}
                  className="absolute right-1.5 top-1/2 min-h-[32px] -translate-y-1/2 p-1.5 text-[#6c625b] hover:bg-[#f5efe6]"
                >
                  {show ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </label>

            <button className="primary mt-1 w-full py-3 text-base" disabled={busy}>
              {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}
            </button>

            <button
              type="button"
              onClick={() => {
                S(!signup);
                M("");
              }}
              className="w-full border border-[#e7ddd0] bg-[#faf6f0] py-2.5 text-sm font-semibold text-[#3f3732] hover:bg-[#f2e8da]"
            >
              {signup
                ? "Already registered? Sign in"
                : "New here? Create an account"}
            </button>

            {msg && (
              <p
                role="status"
                className="rounded-xl border border-[#f2cab6] bg-[#fdf0e8] p-3 text-xs font-medium text-[#9e3009]"
              >
                {msg}
              </p>
            )}
          </div>
        </form>
      </div>
    </main>
  );
}

type Address = {
  id: string;
  label: string;
  details: string;
  city: string;
  latitude: number;
  longitude: number;
  is_default: boolean;
};

const DIET_OPTIONS = [
  { value: "veg", label: "Vegetarian", desc: "Plant-based & dairy" },
  { value: "nonveg", label: "Non-vegetarian", desc: "All meats & seafood" },
  { value: "jain", label: "Jain", desc: "No onion, garlic, or root veg" },
  { value: "eggetarian", label: "Eggetarian", desc: "Veg + egg dishes" },
] as const;

export function Settings({
  profile,
  done,
}: {
  profile: Profile;
  done: () => Promise<void>;
}) {
  const [msg, M] = useState("");
  const [addresses, A] = useState<Address[]>([]);
  const [edit, E] = useState<Address | null>(null);
  const [diet, setDiet] = useState(profile.diet || "veg");
  const isOnboarding = !profile.city;

  const load = () => api<Address[]>("addresses").then(A);

  useEffect(() => {
    void api<Address[]>("addresses")
      .then(A)
      .catch(() => {});
  }, []);

  return (
    <section className="mx-auto max-w-4xl space-y-6">
      {isOnboarding && (
        <div className="rounded-2xl border border-[#f2cab6] bg-[#fdf0e8] p-5">
          <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#c94210]">
            <Sparkles size={14} /> Complete your setup
          </span>
          <h2 className="mt-1 text-lg font-extrabold text-[#1e1916]">
            Tell Genie where you eat and what you prefer
          </h2>
          <p className="mt-1 text-sm text-[#5b514a]">
            Save your delivery city, dietary profile, and default budget to
            unlock personalized recommendations.
          </p>
        </div>
      )}

      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-[#1e1916] sm:text-3xl">
          Your preferences
        </h1>
        <p className="mt-1 text-sm text-[#6c625b]">
          Genie applies these defaults automatically across chat and Explore.
        </p>
      </div>

      {msg && (
        <p
          role="status"
          className="rounded-xl border border-[#bbf7d0] bg-[#f0fdf4] px-4 py-3 text-sm font-semibold text-[#166534]"
        >
          {msg}
        </p>
      )}

      <form
        className="grid gap-5 rounded-2xl border border-[#e7ddd0] bg-white p-5 shadow-[var(--shadow-sm)] sm:p-6"
        onSubmit={async (e) => {
          e.preventDefault();
          const d = Object.fromEntries(new FormData(e.currentTarget));
          try {
            await api("profile", "PATCH", {
              ...d,
              allergens: String(d.allergens)
                .split(",")
                .map((x) => x.trim())
                .filter(Boolean),
              default_budget: d.default_budget || null,
            });
            await done();
            M("Preferences saved.");
          } catch {
            M("Unable to save preferences.");
          }
        }}
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <label>
            Name
            <input
              name="display_name"
              required
              defaultValue={profile.display_name || ""}
              placeholder="Your name"
            />
          </label>
          <label>
            Delivery city
            <input
              name="city"
              required
              defaultValue={profile.city || ""}
              placeholder="Mumbai, Pune, Bengaluru…"
            />
          </label>
          <label>
            Budget in rupees
            <input
              name="default_budget"
              type="number"
              min={50}
              defaultValue={String(profile.default_budget || "")}
              placeholder="500"
            />
          </label>
          <label>
            Allergens (comma separated)
            <input
              name="allergens"
              defaultValue={(profile.allergens || []).join(", ")}
              placeholder="peanuts, dairy, shellfish"
            />
          </label>
        </div>

        <div>
          <span className="mb-2 block text-sm font-semibold text-[#3a322d]">
            Diet
          </span>
          <input type="hidden" name="diet" value={diet} />
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
            {DIET_OPTIONS.map((opt) => {
              const active = diet === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setDiet(opt.value)}
                  className={`flex flex-col items-start gap-1 rounded-xl border p-3 text-left ${
                    active
                      ? "border-[#c94210] bg-[#fdf0e8] text-[#9e3009]"
                      : "border-[#e7ddd0] bg-[#faf6f0] text-[#3f3732] hover:bg-[#f2e8da]"
                  }`}
                >
                  <span className="flex w-full items-center justify-between text-sm font-bold">
                    {opt.label}
                    {active && <Check size={14} />}
                  </span>
                  <span className="text-[11px] font-normal text-[#6c625b]">
                    {opt.desc}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-[#efe7dc] pt-4">
          <span className="inline-flex items-center gap-1.5 text-xs text-[#6c625b]">
            <ShieldCheck size={15} className="text-[#15803d]" />
            Allergen filters are strictly enforced on recommendations.
          </span>
          <button className="primary px-6">Save preferences</button>
        </div>
      </form>

      {/* Delivery Addresses */}
      <div className="space-y-4 rounded-2xl border border-[#e7ddd0] bg-white p-5 shadow-[var(--shadow-sm)] sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-xl font-extrabold text-[#1e1916]">
              Delivery addresses
            </h2>
            <p className="text-xs text-[#6c625b]">
              Manage saved locations for accurate delivery ETAs.
            </p>
          </div>
          <button
            type="button"
            onClick={() => load().catch(() => M("Could not load addresses"))}
            className="border border-[#e7ddd0] bg-[#faf6f0] px-3.5 py-2 text-xs font-semibold text-[#3f3732]"
          >
            View addresses
          </button>
        </div>

        {!!addresses.length && (
          <div className="grid gap-3 sm:grid-cols-2">
            {addresses.map((a) => (
              <div
                key={a.id}
                className="flex flex-col justify-between gap-3 rounded-xl border border-[#e7ddd0] bg-[#fcf9f4] p-4"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <MapPin size={15} className="text-[#c94210]" />
                    <strong className="text-sm font-bold text-[#1e1916]">
                      {a.label}
                    </strong>
                    {a.is_default && (
                      <span className="rounded-full bg-[#fdf0e8] px-2 py-0.5 text-[11px] font-bold text-[#c94210]">
                        Default
                      </span>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-[#5b514a]">
                    {a.details}, {a.city}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => E(a)}
                    className="border border-[#e7ddd0] bg-white px-3 py-1.5 text-xs font-semibold text-[#3f3732]"
                  >
                    <Pencil size={12} /> Edit
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      if (confirm("Delete this address?")) {
                        await api("addresses/" + a.id, "DELETE");
                        await load();
                      }
                    }}
                    className="border border-[#f5c2c7] bg-white px-3 py-1.5 text-xs font-semibold text-[#b91c1c]"
                  >
                    <Trash2 size={12} /> Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <form
          key={edit?.id || "new"}
          className="grid gap-3 border-t border-[#efe7dc] pt-4"
          onSubmit={async (e) => {
            e.preventDefault();
            const d = Object.fromEntries(new FormData(e.currentTarget));
            try {
              await api(
                "addresses" + (edit ? "/" + edit.id : ""),
                edit ? "PATCH" : "POST",
                { ...d, is_default: d.is_default === "on" },
              );
              E(null);
              await load();
              M("Address saved.");
            } catch {
              M("Check the address and coordinates.");
            }
          }}
        >
          <h3 className="text-sm font-bold text-[#1e1916]">
            {edit ? `Edit "${edit.label}"` : "Add a new address"}
          </h3>
          <div className="grid gap-3 sm:grid-cols-2">
            {[
              ["label", "Label (e.g. Home, Work)"],
              ["details", "Street & landmark"],
              ["city", "City"],
              ["latitude", "Latitude"],
              ["longitude", "Longitude"],
            ].map(([k, text]) => (
              <label key={k}>
                {text}
                <input
                  required
                  name={k}
                  defaultValue={String(
                    edit?.[k as keyof Address] ??
                      (k === "city" ? profile.city : "") ??
                      "",
                  )}
                />
              </label>
            ))}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <label className="!flex items-center gap-2 font-medium">
              <input
                type="checkbox"
                name="is_default"
                defaultChecked={edit?.is_default}
              />
              Default address
            </label>
            <div className="flex gap-2">
              {edit && (
                <button
                  type="button"
                  onClick={() => E(null)}
                  className="border border-[#e7ddd0] bg-white px-4"
                >
                  Cancel edit
                </button>
              )}
              <button className="primary px-5">Save address</button>
            </div>
          </div>
        </form>
      </div>
    </section>
  );
}
