import { useEffect, useState } from "react";
import {
  CheckCircle2,
  ChefHat,
  Clock3,
  PackageCheck,
  Receipt,
  Truck,
  XCircle,
} from "lucide-react";
import { api, Order } from "../lib/commerce";
import { readEvents } from "../lib/events";

const STEPS = [
  { key: "PLACED", label: "Placed", Icon: Receipt },
  { key: "ACCEPTED", label: "Accepted", Icon: CheckCircle2 },
  { key: "PREPARING", label: "Preparing", Icon: ChefHat },
  { key: "OUT_FOR_DELIVERY", label: "On the way", Icon: Truck },
  { key: "DELIVERED", label: "Delivered", Icon: PackageCheck },
] as const;

const STATUS_COPY: Record<string, string> = {
  PLACED: "Order placed",
  ACCEPTED: "Your order has been accepted.",
  PREPARING: "The restaurant is preparing your meal.",
  OUT_FOR_DELIVERY: "Your order is out for delivery.",
  DELIVERED: "Your order has been delivered.",
  CANCELLED: "Order cancelled.",
};

export function Tracking({ initial }: { initial: Order }) {
  const [order, set] = useState(initial);
  const [notice, N] = useState("");

  useEffect(() => {
    const c = new AbortController();
    let cursor = "";
    let current = initial;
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

  const timelineMap = new Map(order.timeline.map((e) => [e.status, e.timestamp]));
  const currentIndex = STEPS.findIndex((s) => s.key === order.status);
  const isCancelled = order.status === "CANCELLED";
  const isDelivered = order.status === "DELIVERED";

  return (
    <section className="receipt mt-3 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <span className="tabular text-xs font-semibold uppercase tracking-wider text-[#7a6f67]">
            {order.reference}
          </span>
          <h3 className="mt-0.5 text-lg font-bold text-[#1e1916]">
            {order.restaurant.name}
          </h3>
        </div>
        <span
          className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-bold ${
            isCancelled
              ? "bg-[#fef2f2] text-[#b91c1c]"
              : isDelivered
                ? "bg-[#ecfdf5] text-[#15803d]"
                : "bg-[#fdf0e8] text-[#c94210]"
          }`}
        >
          {isCancelled ? (
            <XCircle size={13} />
          ) : (
            <span className="h-2 w-2 rounded-full bg-current" />
          )}
          {order.status.replaceAll("_", " ")}
        </span>
      </div>

      <div className="rounded-xl border border-[#efe7dc] bg-[#fcf9f4] p-3.5">
        <p aria-live="polite" className="text-sm font-bold text-[#1e1916]">
          {STATUS_COPY[order.status] || order.status}
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-3 text-xs text-[#6c625b]">
          {order.estimated_delivery_at && !isCancelled && !isDelivered && (
            <span className="tabular inline-flex items-center gap-1 font-medium text-[#3f3732]">
              <Clock3 size={13} className="text-[#c94210]" />
              Estimated delivery{" "}
              {new Date(order.estimated_delivery_at).toLocaleTimeString("en-IN", {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
          )}
          <span>
            {order.can_cancel ? "Cancellation available" : "Cancellation closed"}
          </span>
        </div>
      </div>

      {!isCancelled && (
        <ol
          aria-label="Delivery progress"
          className="grid grid-cols-5 gap-1.5 pt-1"
        >
          {STEPS.map((step, idx) => {
            const reached = timelineMap.has(step.key) || (currentIndex >= 0 && idx <= currentIndex);
            const active = order.status === step.key && !isDelivered;
            const Icon = step.Icon;
            const ts = timelineMap.get(step.key);
            return (
              <li
                key={step.key}
                className="flex flex-col items-center text-center"
              >
                <div
                  className={`flex h-9 w-9 items-center justify-center rounded-full border transition-colors ${
                    reached
                      ? active
                        ? "border-[#c94210] bg-[#c94210] text-white ring-4 ring-[#fdf0e8]"
                        : "border-[#15803d] bg-[#ecfdf5] text-[#15803d]"
                      : "border-[#e7ddd0] bg-[#faf6f0] text-[#9b8f86]"
                  }`}
                >
                  <Icon size={16} />
                </div>
                <span
                  className={`mt-1.5 text-[11px] font-semibold leading-tight ${
                    reached ? "text-[#1e1916]" : "text-[#8e8279]"
                  }`}
                >
                  {step.label}
                </span>
                {ts && (
                  <span className="tabular mt-0.5 text-[10px] text-[#756a62]">
                    {new Date(ts).toLocaleTimeString("en-IN", {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      )}

      <details className="rounded-xl border border-[#efe7dc] px-3.5 py-2.5 text-xs">
        <summary className="font-semibold text-[#5b514a]">
          Delivery timeline ({order.timeline.length} events)
        </summary>
        <div className="mt-2.5 space-y-1.5 border-t border-[#efe7dc] pt-2.5">
          {order.timeline.map((e) => (
            <div
              key={e.status}
              className="flex items-center justify-between gap-2 text-[#4a423d]"
            >
              <span className="font-medium capitalize">
                {e.status.replaceAll("_", " ").toLowerCase()}
              </span>
              <span className="tabular text-[#756a62]">
                {new Date(e.timestamp).toLocaleTimeString("en-IN")}
              </span>
            </div>
          ))}
        </div>
      </details>

      {notice && (
        <p role="alert" className="text-xs font-medium text-[#b91c1c]">
          {notice}
        </p>
      )}
    </section>
  );
}
