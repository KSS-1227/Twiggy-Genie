export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  signal?: AbortSignal,
): Promise<T> {
  const r = await fetch("/api/genie/" + path, {
    method,
    signal,
    cache: "no-store",
    headers: {
      "Content-Type": "application/json",
      ...(method !== "GET" ? { "Idempotency-Key": crypto.randomUUID() } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = r.status === 204 ? null : await r.json();
  if (!r.ok)
    throw new Error(
      r.status === 401
        ? "Please sign in."
        : data?.error?.message || "Unable to complete this request.",
    );
  return data;
}
export const money = (n: string | number) =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
    minimumFractionDigits: 0,
  }).format(Number(n));
export type Dish = {
  jain?: boolean;
  restaurant_id: string;
  dish_id: string;
  dish_name: string;
  restaurant_name: string;
  price: string;
  diet: string;
  spice?: string;
  allergens?: string[];
  eta_minutes?: number;
  rating?: number;
  reason?: string;
};
export type Cart = {
  version: number;
  items: {
    item_id: string;
    dish_name: string;
    quantity: number;
    line_total: string;
    allocations?: {participant: string; diet: string | null; quantity: number}[];
  }[];
  restaurant?: { name: string };
  total: string;
  subtotal: string;
  delivery_fee: string;
  estimated_delivery_minutes?: number;
  max_eta_minutes?: number | null;
  active_budget?: string;
  remaining_budget?: string;
  eligible_for_checkout: boolean;
  validation_issues: { message: string }[];
};
export type Order = {
  estimated_delivery_at?: string;
  order_id: string;
  reference: string;
  status: string;
  total: string;
  restaurant: { name: string };
  created_at: string;
  can_cancel: boolean;
  items: Cart["items"];
  timeline: { status: string; timestamp: string }[];
};
export type Reply = {
  conversation_id: string;
  message: string;
  response_type: string;
  recommendations: Dish[];
  order_preview?: Cart & {
    expires_at: string;
    destination_label?: string;
    destination_city?: string;
  };
  order_status?: Order;
  pending_action?: string;
  tool_trace: { tool: string; success: boolean; duration_ms: number }[];
};
export type Profile = {
  display_name: string;
  city: string;
  diet: string;
  allergens: string[];
  default_budget: string;
};
