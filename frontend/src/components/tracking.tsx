import { useEffect, useState } from "react";
import { api, Order } from "../lib/commerce";
import { readEvents } from "../lib/events";
export function Tracking({ initial }: { initial: Order }) {
  const [order, set] = useState(initial),
    [notice, N] = useState("");
  useEffect(() => {
    const c = new AbortController();
    let cursor = "",
      current = initial;
    const terminal = () => ["CANCELLED", "DELIVERED"].includes(current.status);
    const update = (o: Order) => {
      if (!c.signal.aborted) {
        current = o;
        set(o);
      }
    };
    async function watch() {
      for (let attempt = 0; !c.signal.aborted && !terminal(); attempt++) {
        try {
          if (attempt < 4) {
            const r = await fetch(
              "/api/genie/orders/" + initial.order_id + "/events",
              { signal: c.signal, headers: { "Last-Event-ID": cursor } },
            );
            if (r.status === 401) {
              N("Sign in to continue tracking.");
              return;
            }
            if (!r.ok || !r.body) throw Error();
            await readEvents(r.body, (f) => {
              if (f.event === "order_status") {
                cursor = f.id;
                update(f.data as Order);
              }
            });
          } else {
            update(
              await api<Order>(
                "orders/" + initial.order_id,
                "GET",
                undefined,
                c.signal,
              ),
            );
          }
        } catch {
          if (c.signal.aborted) return;
        }
        if (!terminal() && !c.signal.aborted)
          await new Promise((resolve) =>
            setTimeout(resolve, Math.min(1000 * 2 ** attempt, 10000)),
          );
      }
    }
    void watch();
    return () => c.abort();
  }, [initial]);
  return (
    <section className="receipt">
      <small>{order.reference}</small>
      <h3>{order.restaurant.name}</h3>
      <strong aria-live="polite">
        {
          (
            {
              PLACED: "Order placed",
              ACCEPTED: "Your order has been accepted.",
              PREPARING: "The restaurant is preparing your meal.",
              OUT_FOR_DELIVERY: "Your order is out for delivery.",
              DELIVERED: "Your order has been delivered.",
              CANCELLED: "Order cancelled.",
            } as Record<string, string>
          )[order.status]
        }
      </strong>
      <p>
        {order.can_cancel ? "Cancellation available" : "Cancellation closed"}
      </p>
      {order.estimated_delivery_at && (
        <p>
          Estimated delivery{" "}
          {new Date(order.estimated_delivery_at).toLocaleTimeString("en-IN")}
        </p>
      )}
      <details>
        <summary>Delivery timeline</summary>
        {order.timeline.map((e) => (
          <p key={e.status}>
            {e.status.replaceAll("_", " ")} ·{" "}
            {new Date(e.timestamp).toLocaleTimeString("en-IN")}
          </p>
        ))}
      </details>
      {notice}
    </section>
  );
}
