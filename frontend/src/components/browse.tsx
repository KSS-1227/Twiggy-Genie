import { useEffect, useState } from "react";
import { api, Dish, Order, money } from "../lib/commerce";
import { Food } from "./food";
export function Explore({ add }: { add: (d: Dish) => void }) {
  const [f, F] = useState<Record<string, string>>({}),
    [page, P] = useState(1),
    [rid, R] = useState(""),
    [rows, D] = useState<Dish[]>([]),
    [total, T] = useState(0),
    [msg, M] = useState("");
  useEffect(() => {
    const c = new AbortController(),
      t = setTimeout(async () => {
        try {
          const params = new URLSearchParams({
            ...Object.fromEntries(Object.entries(f).filter(([, v]) => v)),
            page: String(page),
            page_size: "9",
          });
          const path = rid ? "restaurants/" + rid + "/menu" : "restaurants";
          const data = await api<{
            items: (Dish | { recommended_dish: Dish })[];
            total_pages: number;
          }>(path + "?" + params, "GET", undefined, c.signal);
          D(
            data.items.map((x) =>
              "recommended_dish" in x ? x.recommended_dish : x,
            ),
          );
          T(data.total_pages);
          M("");
        } catch {
          if (!c.signal.aborted) M("Could not load these results.");
        }
      }, 250);
    return () => {
      clearTimeout(t);
      c.abort();
    };
  }, [f, page, rid]);
  return (
    <section>
      <h1>{rid ? "Restaurant menu" : "Explore food"}</h1>
      {rid && (
        <button
          onClick={() => {
            R("");
            P(1);
          }}
        >
          All restaurants
        </button>
      )}
      <div className="filters">
        {[
          ["q", "Search"],
          ["cuisine", "Cuisine"],
          ["max_price", "Maximum price"],
          ["min_rating", "Minimum rating"],
          ["max_eta_minutes", "Maximum minutes"],
        ].map(([k, l]) => (
          <label key={k}>
            {l}
            <input
              value={f[k] || ""}
              onChange={(e) => {
                F({ ...f, [k]: e.target.value });
                P(1);
              }}
            />
          </label>
        ))}
        {Object.entries({
          diet: ["veg", "nonveg", "jain", "eggetarian"],
          spice: ["mild", "medium", "spicy"],
          sort: ["recommended", "rating", "price_asc", "price_desc", "fastest"],
        }).map(([k, opts]) => (
          <label key={k}>
            {k}
            <select
              onChange={(e) => {
                F({ ...f, [k]: e.target.value });
                P(1);
              }}
            >
              <option value="">Any</option>
              {opts.map((x) => (
                <option key={x}>{x}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <p>{msg || (!rows.length ? "No matching dishes." : "")}</p>
      {rows.map((d) => (
        <div key={d.dish_id}>
          <Food dish={d} add={() => add(d)} />
          {!rid && (
            <button
              onClick={() => {
                R(d.restaurant_id);
                P(1);
              }}
            >
              View menu
            </button>
          )}
        </div>
      ))}
      <button disabled={page <= 1} onClick={() => P(page - 1)}>
        Previous
      </button>
      <button disabled={page >= total} onClick={() => P(page + 1)}>
        Next
      </button>
    </section>
  );
}
export function Orders() {
  const [rows, S] = useState<Order[]>([]),
    [msg, M] = useState(""),
    [idx, I] = useState(1),
    [tick, U] = useState(0),
    [pages, P] = useState(1);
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
          if (
            r.items.some((o) => !["CANCELLED", "DELIVERED"].includes(o.status))
          )
            timer = setTimeout(load, 10000);
        }
      } catch {
        if (live) M("Could not load orders.");
      }
    }
    void load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [idx, tick]);
  return (
    <section>
      <h1>My orders</h1>
      <p>{msg || (!rows.length ? "Your orders will appear here." : "")}</p>
      {rows.map((o) => (
        <article className="receipt" key={o.order_id}>
          <small>
            {o.reference} · {new Date(o.created_at).toLocaleString("en-IN")}
          </small>
          <h3>{o.restaurant.name}</h3>
          <strong>
            {o.status.replaceAll("_", " ")} · {money(o.total)}
          </strong>
          <details>
            <summary>Track order</summary>
            {o.items.map((x) => (
              <p key={x.dish_name}>
                {x.quantity} × {x.dish_name}
              </p>
            ))}
            {o.timeline.map((x) => (
              <p key={x.status}>
                {x.status} · {new Date(x.timestamp).toLocaleTimeString("en-IN")}
              </p>
            ))}
          </details>
          {o.can_cancel && (
            <button
              onClick={async () => {
                if (confirm("Cancel this simulated order?")) {
                  try {
                    await api("orders/" + o.order_id + "/cancel", "POST", {});
                    U(tick + 1);
                  } catch {
                    M("This order could not be cancelled.");
                  }
                }
              }}
            >
              Cancel order
            </button>
          )}
        </article>
      ))}
      <button disabled={idx === 1} onClick={() => I(idx - 1)}>
        Previous
      </button>
      <button disabled={idx >= pages} onClick={() => I(idx + 1)}>
        Next
      </button>
    </section>
  );
}
