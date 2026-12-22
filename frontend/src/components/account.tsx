import { useState } from "react";
import { Eye, EyeOff } from "lucide-react";
import { api, Profile } from "../lib/commerce";
import { Brand, Illustration } from "./food";
export function Login({ done }: { done: () => Promise<void> }) {
  const [signup, S] = useState(false),
    [show, V] = useState(false),
    [msg, M] = useState(""),
    [busy, B] = useState(false);
  return (
    <main className="login">
      <section className="poster">
        <Brand />
        <div>
          <Illustration large />
          <h1>
            Your next meal,
            <br />
            with Genie.
          </h1>
        </div>
      </section>
      <form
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
            M("Unable to sign in. Check your email and password or try again.");
          } finally {
            B(false);
          }
        }}
      >
        <small>TWIGGY GENIE</small>
        <h1>{signup ? "Create an account" : "Welcome back"}</h1>
        <label>
          Email
          <input name="email" type="email" required autoComplete="email" />
        </label>
        <label>
          Password
          <input
            name="password"
            type={show ? "text" : "password"}
            minLength={signup ? 8 : 1}
            required
            autoComplete={signup ? "new-password" : "current-password"}
          />
        </label>
        <button
          type="button"
          aria-label="Toggle password visibility"
          onClick={() => V(!show)}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
        <button className="primary" disabled={busy}>
          {busy ? "Please wait…" : signup ? "Create account" : "Sign in"}
        </button>
        <button
          type="button"
          onClick={() => {
            S(!signup);
            M("");
          }}
        >
          {signup
            ? "Already registered? Sign in"
            : "New here? Create an account"}
        </button>
        <p role="status">{msg}</p>
      </form>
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
export function Settings({
  profile,
  done,
}: {
  profile: Profile;
  done: () => Promise<void>;
}) {
  const [msg, M] = useState(""),
    [addresses, A] = useState<Address[]>([]),
    [edit, E] = useState<Address | null>(null);
  const load = () => api<Address[]>("addresses").then(A);
  return (
    <section>
      <h1>Your preferences</h1>
      <form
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
        {[
          ["display_name", "Name"],
          ["city", "Delivery city"],
          ["allergens", "Allergens (comma separated)"],
          ["default_budget", "Budget in rupees"],
        ].map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              name={key}
              required={key === "city" || key === "display_name"}
              defaultValue={String(profile[key as keyof Profile] || "")}
            />
          </label>
        ))}
        <label>
          Diet
          <select name="diet" defaultValue={profile.diet || "veg"}>
            {Object.entries({
              veg: "Vegetarian",
              nonveg: "Non-vegetarian",
              jain: "Jain",
              eggetarian: "Eggetarian",
            }).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <button className="primary">Save preferences</button>
      </form>
      <h2>Delivery addresses</h2>
      <button onClick={() => load().catch(() => M("Could not load addresses"))}>
        View addresses
      </button>
      {addresses.map((a) => (
        <div key={a.id}>
          {a.label} · {a.details} {a.is_default && " · Default"}
          <button onClick={() => E(a)}>Edit</button>
          <button
            onClick={async () => {
              if (confirm("Delete this address?")) {
                await api("addresses/" + a.id, "DELETE");
                await load();
              }
            }}
          >
            Delete
          </button>
        </div>
      ))}
      <form
        key={edit?.id || "new"}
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
        {["label", "details", "city", "latitude", "longitude"].map((k) => (
          <label key={k}>
            {k}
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
        <label>
          <input
            type="checkbox"
            name="is_default"
            defaultChecked={edit?.is_default}
          />{" "}
          Default address
        </label>
        <button>Save address</button>
      </form>
      <p role="status">{msg}</p>
    </section>
  );
}
