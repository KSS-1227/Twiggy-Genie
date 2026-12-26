import { useEffect, useState } from "react";
import Image from "next/image";
import {
  ArrowLeft,
  ChevronLeft,
  ChevronRight,
  Clock3,
  MapPin,
  Plus,
  RotateCcw,
  Search,
  SlidersHorizontal,
  Star,
  Store,
  Utensils,
  X,
} from "lucide-react";
import { api, Dish, Order, money } from "../lib/commerce";
import { CUISINE_FILTERS, getDishPhoto } from "../lib/food-media";
import { DietBadge, ExtendedDish, Food } from "./food";
import { Tracking } from "./tracking";

type RestaurantRow = {
  restaurant_id: string;
  name: string;
  city: string;
  cuisines: string[];
  rating?: number | null;
  available: boolean;
  distance_km?: number | null;
  eta_minutes?: number | null;
  matching_dish_count: number;
  recommended_dish: ExtendedDish;
};

export function Explore({
  add,
  restaurant,
  initialQuery = "",
  initialCuisine = "",
}: {
  add: (d: Dish) => void;
  restaurant?: {id: string; name: string};
  initialQuery?: string;
  initialCuisine?: string;
}) {
  const [f, F] = useState<Record<string, string>>(() => ({
    ...(initialQuery ? { q: initialQuery } : {}),
    ...(initialCuisine ? { cuisine: initialCuisine } : {}),
  }));
  const [page, P] = useState(1);
  const [rid, R] = useState(restaurant?.id || "");
  const [selectedRestaurant, setSelectedRestaurant] = useState<string>(restaurant?.name || "");
  const [restaurants, setRestaurants] = useState<RestaurantRow[]>([]);
  const [dishes, setDishes] = useState<ExtendedDish[]>([]);
  const [total, T] = useState(0);
  const [loading, setLoading] = useState(true);
  const [msg, M] = useState("");
  const [retryKey, setRetryKey] = useState(0);
  const [showFilters, setShowFilters] = useState(false);

  useEffect(() => {
    const c = new AbortController();
    const t = setTimeout(async () => {
      setLoading(true);
      try {
        const params = new URLSearchParams({
          ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)),
          page: String(page),
          page_size: "9",
        });
        const path = rid ? "restaurants/" + rid + "/menu" : "restaurants";
        const data = await api<{
          items: (ExtendedDish | RestaurantRow)[];
          total_pages: number;
        }>(path + "?" + params, "GET", undefined, c.signal);

        if (rid) {
          setDishes(data.items as ExtendedDish[]);
          setRestaurants([]);
        } else {
          setRestaurants(data.items as RestaurantRow[]);
          setDishes([]);
        }
        T(data.total_pages);
        M("");
      } catch {
        if (!c.signal.aborted) M("Could not load these results.");
      } finally {
        if (!c.signal.aborted) setLoading(false);
      }
    }, 220);
    return () => {
      clearTimeout(t);
      c.abort();
    };
  }, [f, page, rid, retryKey]);

  const activeFilterCount = Object.entries(f).filter(
    ([k, v]) => v && k !== "q",
  ).length;

  const resetFilters = () => {
    F({});
    P(1);
  };

  return (
    <section className="mx-auto max-w-6xl space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          {rid && !restaurant && (
            <button
              type="button"
              onClick={() => {
                R("");
                setSelectedRestaurant("");
                P(1);
              }}
              className="mb-2 border border-[#e7ddd0] bg-white px-3 py-1.5 text-xs font-semibold text-[#3f3732] hover:bg-[#f5efe6]"
            >
              <ArrowLeft size={14} /> All restaurants
            </button>
          )}
          <h1 className="text-2xl font-extrabold tracking-tight text-[#1e1916] sm:text-3xl">
            {rid ? selectedRestaurant || "Restaurant menu" : "Explore food"}
          </h1>
          <p className="mt-1 text-sm text-[#6c625b]">
            {rid
              ? "Browse available dishes, check allergens, and add directly to your cart."
              : "Discover local kitchens matched to your city, diet, and delivery preferences."}
          </p>
        </div>

        {activeFilterCount > 0 && (
          <button
            type="button"
            onClick={resetFilters}
            className="border border-[#e7ddd0] bg-white px-3 py-2 text-xs font-semibold text-[#c94210] hover:bg-[#fdf0e8]"
          >
            <RotateCcw size={13} /> Reset filters ({activeFilterCount})
          </button>
        )}
      </div>

      {/* Search & Filter Toggle Bar */}
      <div className="rounded-2xl border border-[#e7ddd0] bg-white p-3.5 shadow-[var(--shadow-sm)]">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative min-w-[200px] flex-1">
            <Search
              size={17}
              aria-hidden="true"
              className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-[#857a72]"
            />
            <input
              aria-label="Search"
              placeholder="Search biryani, dosa, paneer, restaurant…"
              value={f.q || ""}
              onChange={(e) => {
                F({ ...f, q: e.target.value });
                P(1);
              }}
              className="!pl-10 !pr-9"
            />
            {f.q && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => {
                  F({ ...f, q: "" });
                  P(1);
                }}
                className="absolute right-1.5 top-1/2 min-h-[28px] -translate-y-1/2 p-1 text-[#756a62] hover:bg-[#f5efe6]"
              >
                <X size={14} />
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={() => setShowFilters(!showFilters)}
            aria-expanded={showFilters}
            className={`border px-3.5 py-2.5 text-sm ${
              showFilters || activeFilterCount > 0
                ? "border-[#f2cab6] bg-[#fdf0e8] text-[#9e3009]"
                : "border-[#e7ddd0] bg-[#faf6f0] text-[#3f3732] hover:bg-[#f2e8da]"
            }`}
          >
            <SlidersHorizontal size={15} />
            <span>Filters</span>
            {activeFilterCount > 0 && (
              <span className="rounded-full bg-[#c94210] px-1.5 py-0.5 text-[11px] font-bold text-white">
                {activeFilterCount}
              </span>
            )}
          </button>

          <select
            aria-label="sort"
            value={f.sort || ""}
            onChange={(e) => {
              F({ ...f, sort: e.target.value });
              P(1);
            }}
            className="!w-auto min-w-[155px] bg-[#faf6f0] text-sm font-semibold"
          >
            <option value="">Sort: Recommended</option>
            <option value="rating">Top rated</option>
            <option value="fastest">Fastest delivery</option>
            <option value="price_asc">Price: Low to high</option>
            <option value="price_desc">Price: High to low</option>
          </select>
        </div>

        {/* Cuisine Carousel */}
        {!rid && (
          <div
            aria-label="Cuisine categories"
            className="mt-3 flex gap-2 overflow-x-auto pb-1"
          >
            {CUISINE_FILTERS.map((c) => {
              const value = c === "All" ? "" : c;
              const selected = (f.cuisine || "").toLowerCase() === value.toLowerCase();
              return (
                <button
                  key={c}
                  type="button"
                  onClick={() => {
                    F({ ...f, cuisine: value });
                    P(1);
                  }}
                  className={`shrink-0 rounded-full border px-3.5 py-1.5 text-xs font-semibold ${
                    selected
                      ? "border-[#c94210] bg-[#c94210] text-white"
                      : "border-[#e7ddd0] bg-[#faf6f0] text-[#4a423d] hover:bg-[#f2e8da]"
                  }`}
                >
                  {c}
                </button>
              );
            })}
          </div>
        )}

        {/* Expandable Advanced Filters */}
        {showFilters && (
          <div className="mt-3.5 grid grid-cols-2 gap-3 border-t border-[#efe7dc] pt-3.5 sm:grid-cols-3 lg:grid-cols-6">
            <label>
              Cuisine
              <input
                placeholder="e.g. Punjabi"
                value={f.cuisine || ""}
                onChange={(e) => {
                  F({ ...f, cuisine: e.target.value });
                  P(1);
                }}
              />
            </label>
            <label>
              Diet
              <select
                value={f.diet || ""}
                onChange={(e) => {
                  F({ ...f, diet: e.target.value });
                  P(1);
                }}
              >
                <option value="">Any</option>
                <option value="veg">Vegetarian</option>
                <option value="nonveg">Non-vegetarian</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
              </select>
            </label>
            <label>
              Spice
              <select
                value={f.spice || ""}
                onChange={(e) => {
                  F({ ...f, spice: e.target.value });
                  P(1);
                }}
              >
                <option value="">Any</option>
                <option value="mild">Mild</option>
                <option value="medium">Medium</option>
                <option value="spicy">Spicy</option>
              </select>
            </label>
            <label>
              Maximum price (₹)
              <input
                type="number"
                min={1}
                placeholder="500"
                value={f.max_price || ""}
                onChange={(e) => {
                  F({ ...f, max_price: e.target.value });
                  P(1);
                }}
              />
            </label>
            <label>
              Minimum rating
              <input
                type="number"
                min={1}
                max={5}
                step={0.5}
                placeholder="4.0"
                value={f.min_rating || ""}
                onChange={(e) => {
                  F({ ...f, min_rating: e.target.value });
                  P(1);
                }}
              />
            </label>
            <label>
              Max delivery (min)
              <input
                type="number"
                min={5}
                placeholder="35"
                value={f.max_eta_minutes || ""}
                onChange={(e) => {
                  F({ ...f, max_eta_minutes: e.target.value });
                  P(1);
                }}
              />
            </label>
          </div>
        )}
      </div>

      {/* Loading / Error / Empty states */}
      {msg ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#f5c2c7] bg-[#fef2f2] p-5 text-sm text-[#991b1b]"
        >
          <span>{msg}</span>
          <button
            type="button"
            onClick={() => setRetryKey((k) => k + 1)}
            className="border border-[#f5c2c7] bg-white px-3.5 py-2 text-xs font-bold text-[#991b1b]"
          >
            Try again
          </button>
        </div>
      ) : loading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2, 3, 4, 5].map((n) => (
            <div
              key={n}
              className="h-80 animate-pulse rounded-2xl border border-[#e7ddd0] bg-white p-4"
            >
              <div className="h-40 rounded-xl bg-[#f3ece1]" />
              <div className="mt-4 h-4 w-2/3 rounded bg-[#f3ece1]" />
              <div className="mt-2 h-3 w-1/2 rounded bg-[#f3ece1]" />
            </div>
          ))}
        </div>
      ) : !rid && !restaurants.length ? (
        <div className="rounded-2xl border border-[#e7ddd0] bg-white p-10 text-center">
          <Utensils size={32} className="mx-auto text-[#c94210]" />
          <h2 className="mt-3 text-lg font-bold">No matching restaurants</h2>
          <p className="mt-1 text-sm text-[#6c625b]">
            No matching dishes found with your current filters.
          </p>
          <button
            type="button"
            onClick={resetFilters}
            className="primary mt-4"
          >
            Clear all filters
          </button>
        </div>
      ) : rid && !dishes.length ? (
        <div className="rounded-2xl border border-[#e7ddd0] bg-white p-10 text-center">
          <Utensils size={32} className="mx-auto text-[#c94210]" />
          <h2 className="mt-3 text-lg font-bold">No matching dishes</h2>
          <p className="mt-1 text-sm text-[#6c625b]">
            Try adjusting your diet, spice, or price filters.
          </p>
          <button
            type="button"
            onClick={resetFilters}
            className="primary mt-4"
          >
            Reset menu filters
          </button>
        </div>
      ) : rid ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {dishes.map((d) => (
            <Food key={d.dish_id} dish={d} add={() => add(d)} />
          ))}
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {restaurants.map((rest) => {
            const dish = rest.recommended_dish;
            const photo = getDishPhoto(dish);
            return (
              <article
                key={rest.restaurant_id}
                className="food flex flex-col"
              >
                <div className="relative aspect-[16/10] w-full overflow-hidden bg-[#f5ede0]">
                  {photo ? (
                    <>
                      <Image
                        src={photo.src}
                        alt={photo.alt}
                        fill
                        sizes="(max-width: 640px) 100vw, (max-width: 1100px) 50vw, 360px"
                        className="object-cover transition-transform duration-300 hover:scale-[1.03]"
                      />
                      {photo.representative && (
                        <span className="absolute bottom-2.5 left-2.5 rounded-full bg-[#1e1916]/75 px-2.5 py-0.5 text-[11px] font-medium text-[#fff9f2] backdrop-blur-sm">
                          Representative photo
                        </span>
                      )}
                    </>
                  ) : (
                    <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-gradient-to-br from-[#fdf0e8] via-[#faf2e6] to-[#f2e2ce] px-4 text-center text-[#9e3009]">
                      <div className="inline-grid h-11 w-11 place-items-center rounded-2xl bg-white/80 text-[#c94210] shadow-sm">
                        <Store size={22} />
                      </div>
                      <span className="text-xs font-bold tracking-wide text-[#7a3316]">
                        {dish.category || rest.cuisines?.[0] || "Kitchen special"}
                      </span>
                    </div>
                  )}

                  <div className="absolute left-2.5 top-2.5 flex items-center gap-1.5">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold shadow-sm ${
                        rest.available
                          ? "bg-[#ecfdf5]/95 text-[#15803d]"
                          : "bg-[#f3f4f6]/95 text-[#4b5563]"
                      }`}
                    >
                      {rest.available ? "Open now" : "Closed"}
                    </span>
                  </div>

                  {rest.rating != null && (
                    <span className="tabular absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-full bg-white/95 px-2.5 py-1 text-xs font-bold text-[#1e1916] shadow-sm">
                      <Star
                        size={12}
                        className="fill-[#e08b1a] text-[#e08b1a]"
                      />
                      {Number(rest.rating).toFixed(1)}
                    </span>
                  )}
                </div>

                <div className="flex flex-1 flex-col gap-3 p-4">
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <h2 className="text-lg font-extrabold leading-tight text-[#1e1916]">
                        {rest.name}
                      </h2>
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs font-medium text-[#6c625b]">
                      {rest.eta_minutes != null && (
                        <span className="tabular inline-flex items-center gap-1">
                          <Clock3 size={12} className="text-[#c94210]" />
                          {rest.eta_minutes} min
                        </span>
                      )}
                      {rest.distance_km != null && (
                        <span className="tabular inline-flex items-center gap-1">
                          <MapPin size={12} />
                          {rest.distance_km.toFixed(1)} km
                        </span>
                      )}
                      <span className="tabular">
                        {rest.matching_dish_count} dishes
                      </span>
                    </div>
                  </div>

                  {!!rest.cuisines?.length && (
                    <div className="flex flex-wrap gap-1.5">
                      {rest.cuisines.slice(0, 3).map((c) => (
                        <span
                          key={c}
                          className="rounded-full bg-[#faf6f0] px-2.5 py-0.5 text-[11px] font-medium capitalize text-[#5b514a] ring-1 ring-[#ebe1d3]"
                        >
                          {c}
                        </span>
                      ))}
                      {rest.cuisines.length > 3 && (
                        <span className="rounded-full bg-[#faf6f0] px-2 py-0.5 text-[11px] font-medium text-[#756a62]">
                          +{rest.cuisines.length - 3}
                        </span>
                      )}
                    </div>
                  )}

                  {/* Highlighted Recommended Dish */}
                  <div className="mt-auto rounded-xl border border-[#efe7dc] bg-[#fcf9f4] p-3">
                    <div className="flex items-center justify-between gap-2">
                      <DietBadge diet={dish.diet} jain={dish.jain} />
                      <span className="tabular text-sm font-extrabold text-[#1e1916]">
                        {money(dish.price)}
                      </span>
                    </div>
                    <p className="mt-1 truncate text-sm font-bold text-[#1e1916]">
                      {dish.dish_name}
                    </p>
                    <div className="mt-2.5 flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() => add(dish)}
                        className="primary flex-1 py-2 text-xs font-bold"
                      >
                        <Plus size={14} strokeWidth={2.5} /> Add
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          R(rest.restaurant_id);
                          setSelectedRestaurant(rest.name);
                          P(1);
                        }}
                        className="flex-1 border border-[#e7ddd0] bg-white py-2 text-xs font-semibold text-[#3f3732] hover:bg-[#f2e8da]"
                      >
                        View menu
                      </button>
                    </div>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      {total > 1 && (
        <div className="flex items-center justify-between border-t border-[#e7ddd0] pt-4">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => P(page - 1)}
            className="border border-[#e7ddd0] bg-white px-4 py-2 text-sm text-[#3f3732] hover:bg-[#f5efe6]"
          >
            <ChevronLeft size={15} /> Previous
          </button>
          <span className="tabular text-xs font-semibold text-[#6c625b]">
            Page {page} of {total}
          </span>
          <button
            type="button"
            disabled={page >= total}
            onClick={() => P(page + 1)}
            className="border border-[#e7ddd0] bg-white px-4 py-2 text-sm text-[#3f3732] hover:bg-[#f5efe6]"
          >
            Next <ChevronRight size={15} />
          </button>
        </div>
      )}
    </section>
  );
}

export function Orders() {
  const [rows, S] = useState<Order[]>([]);
  const [msg, M] = useState("");
  const [idx, I] = useState(1);
  const [tick, U] = useState(0);
  const [pages, P] = useState(1);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const r = await api<{ items: Order[]; total_pages: number }>(
          "orders?page=" + idx,
        );
        if (live) {
          S(r.items);
          P(r.total_pages);
          M("");
          if (
            r.items.some((o) => !["CANCELLED", "DELIVERED"].includes(o.status))
          )
            timer = setTimeout(load, 10000);
        }
      } catch {
        if (live) M("Could not load orders.");
      } finally {
        if (live) setLoading(false);
      }
    }
    void load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [idx, tick]);

  return (
    <section className="mx-auto max-w-4xl space-y-5">
      <div>
        <h1 className="text-2xl font-extrabold tracking-tight text-[#1e1916] sm:text-3xl">
          My orders
        </h1>
        <p className="mt-1 text-sm text-[#6c625b]">
          Track active simulated deliveries and review your past orders.
        </p>
      </div>

      {msg && (
        <p
          role="alert"
          className="rounded-xl border border-[#f5c2c7] bg-[#fef2f2] p-4 text-sm text-[#991b1b]"
        >
          {msg}
        </p>
      )}

      {loading ? (
        <div className="space-y-3">
          {[0, 1].map((n) => (
            <div
              key={n}
              className="h-36 animate-pulse rounded-2xl border border-[#e7ddd0] bg-white p-5"
            />
          ))}
        </div>
      ) : !rows.length && !msg ? (
        <div className="rounded-2xl border border-[#e7ddd0] bg-white p-10 text-center">
          <p className="text-sm font-medium text-[#6c625b]">
            Your orders will appear here.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {rows.map((o) => {
            const active = !["CANCELLED", "DELIVERED"].includes(o.status);
            return (
              <article className="receipt space-y-3" key={o.order_id}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <small className="tabular text-xs font-semibold text-[#7a6f67]">
                      {o.reference} ·{" "}
                      {new Date(o.created_at).toLocaleString("en-IN")}
                    </small>
                    <h2 className="mt-0.5 text-lg font-extrabold text-[#1e1916]">
                      {o.restaurant.name}
                    </h2>
                  </div>
                  <div className="text-right">
                    <span
                      className={`inline-block rounded-full px-3 py-1 text-xs font-bold ${
                        o.status === "CANCELLED"
                          ? "bg-[#fef2f2] text-[#b91c1c]"
                          : o.status === "DELIVERED"
                            ? "bg-[#ecfdf5] text-[#15803d]"
                            : "bg-[#fdf0e8] text-[#c94210]"
                      }`}
                    >
                      {o.status.replaceAll("_", " ")}
                    </span>
                    <div className="tabular mt-1 text-base font-extrabold text-[#1e1916]">
                      {money(o.total)}
                    </div>
                  </div>
                </div>

                <div className="flex flex-wrap gap-2 border-y border-[#f0e8dc] py-2.5 text-sm text-[#3f3732]">
                  {o.items.map((x) => (
                    <span
                      key={x.dish_name}
                      className="rounded-lg bg-[#faf6f0] px-2.5 py-1 text-xs font-medium"
                    >
                      {x.quantity} × {x.dish_name}
                    </span>
                  ))}
                </div>

                <details open={active} className="group">
                  <summary className="text-xs font-bold text-[#c94210]">
                    {active ? "Live delivery tracker" : "Track order & timeline"}
                  </summary>
                  <div className="mt-2">
                    <Tracking initial={o} />
                  </div>
                </details>

                {o.can_cancel && (
                  <div className="pt-1">
                    <button
                      type="button"
                      onClick={async () => {
                        if (confirm("Cancel this simulated order?")) {
                          try {
                            await api(
                              "orders/" + o.order_id + "/cancel",
                              "POST",
                              {},
                            );
                            U(tick + 1);
                          } catch {
                            M("This order could not be cancelled.");
                          }
                        }
                      }}
                      className="border border-[#f5c2c7] bg-[#fef2f2] px-3.5 py-2 text-xs font-bold text-[#b91c1c] hover:bg-[#fee2e2]"
                    >
                      Cancel order
                    </button>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {pages > 1 && (
        <div className="flex items-center justify-between pt-2">
          <button
            type="button"
            disabled={idx === 1}
            onClick={() => I(idx - 1)}
            className="border border-[#e7ddd0] bg-white px-4 py-2 text-sm text-[#3f3732]"
          >
            <ChevronLeft size={15} /> Previous
          </button>
          <span className="tabular text-xs font-semibold text-[#6c625b]">
            Page {idx} of {pages}
          </span>
          <button
            type="button"
            disabled={idx >= pages}
            onClick={() => I(idx + 1)}
            className="border border-[#e7ddd0] bg-white px-4 py-2 text-sm text-[#3f3732]"
          >
            Next <ChevronRight size={15} />
          </button>
        </div>
      )}
    </section>
  );
}
