import Image from "next/image";
import {
  AlertTriangle,
  Clock3,
  Minus,
  Plus,
  ShoppingBag,
  Trash2,
  X,
} from "lucide-react";
import { Cart, money } from "../lib/commerce";
import { getDishNamePhoto } from "../lib/food-media";

export function CartPanel({
  cart,
  busy,
  onClose,
  onUpdateQty,
  onRemove,
  onCheckout,
  onClear,
}: {
  cart: Cart | null;
  busy: boolean;
  onClose: () => void;
  onUpdateQty: (itemId: string, quantity: number) => void;
  onRemove: (itemId: string) => void;
  onCheckout: () => void;
  onClear: () => void;
}) {
  const budgetTotal = cart?.active_budget ? Number(cart.active_budget) : 0;
  const cartTotal = cart ? Number(cart.total) : 0;
  const budgetPct =
    budgetTotal > 0 ? Math.min(100, Math.round((cartTotal / budgetTotal) * 100)) : 0;
  const overBudget = budgetTotal > 0 && cartTotal > budgetTotal;

  return (
    <aside className="basket" aria-label="Shopping cart">
      <div className="mx-auto mb-2 h-1 w-10 rounded-full bg-[#ded2c2] min-[901px]:hidden" />

      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-lg font-extrabold text-[#1e1916]">Your cart</h2>
          <small className="block text-[10px] font-bold uppercase tracking-widest text-[#857a72]">
            SIMULATED ORDERING
          </small>
        </div>
        <button
          type="button"
          aria-label="Close cart"
          onClick={onClose}
          className="close min-h-[36px] rounded-xl border border-[#e7ddd0] bg-[#faf6f0] p-2 text-[#3f3732]"
        >
          <X size={18} />
        </button>
      </div>

      {cart && (
        <p className="mt-3 text-sm text-[#5b514a]">
          Delivery limit: {cart.max_eta_minutes == null ? "None" : `${cart.max_eta_minutes} min`}.
          {" "}Ask Genie to change it.
        </p>
      )}

      {!cart?.items.length ? (
        <div className="my-auto flex flex-col items-center py-12 text-center">
          <span className="inline-grid h-16 w-16 place-items-center rounded-2xl bg-[#fdf0e8] text-[#c94210]">
            <ShoppingBag size={30} />
          </span>
          <h3 className="mt-4 text-base font-extrabold text-[#1e1916]">
            Your cart is empty
          </h3>
          <p className="mt-1 max-w-[210px] text-xs leading-relaxed text-[#6c625b]">
            Add a dish to start your order.
          </p>
        </div>
      ) : (
        <div className="mt-4 flex flex-1 flex-col gap-4">
          {/* Restaurant & ETA Header */}
          <div className="rounded-2xl border border-[#efe7dc] bg-[#fcf9f4] p-3">
            <h3 className="truncate text-sm font-extrabold text-[#1e1916]">
              {cart.restaurant?.name}
            </h3>
            {cart.estimated_delivery_minutes && (
              <p className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-[#5b514a]">
                <Clock3 size={12} className="text-[#c94210]" />
                Estimated {cart.estimated_delivery_minutes} min
              </p>
            )}
          </div>

          {/* Cart Line Items */}
          <div className="flex-1 divide-y divide-[#f0e8dc]">
            {cart.items.map((line) => {
              const photo = getDishNamePhoto(line.dish_name);
              return (
                <div className="line" key={line.item_id}>
                  <div className="flex items-start gap-2.5">
                    <div className="relative h-12 w-12 shrink-0 overflow-hidden rounded-xl bg-[#f4e8d8]">
                      <Image
                        src={photo.src}
                        alt={photo.alt}
                        fill
                        sizes="48px"
                        className="object-cover"
                      />
                    </div>
                    <div className="min-w-0 flex-1">
                      <strong className="block truncate text-sm font-bold text-[#1e1916]">
                        {line.dish_name}
                      </strong>
                      {line.allocations?.map(a => <small key={a.participant} className="block">{a.participant} · {a.diet} × {a.quantity}</small>)}
                      <span className="tabular text-xs font-bold text-[#4a423d]">
                        {money(line.line_total)}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between gap-2">
                    <div className="inline-flex items-center gap-1 rounded-xl border border-[#e7ddd0] bg-[#faf6f0] p-0.5">
                      <button
                        type="button"
                        aria-label="Decrease quantity"
                        disabled={busy || !!line.allocations?.length || line.quantity - 1 < 1}
                        onClick={() => onUpdateQty(line.item_id, line.quantity - 1)}
                        className="min-h-[30px] rounded-lg px-2 py-1 text-[#3f3732] hover:bg-white"
                      >
                        <Minus size={13} />
                      </button>
                      <span className="tabular px-1.5 text-xs font-bold text-[#1e1916]">
                        × {line.quantity}
                      </span>
                      <button
                        type="button"
                        aria-label="Increase quantity"
                        disabled={busy || !!line.allocations?.length}
                        onClick={() => onUpdateQty(line.item_id, line.quantity + 1)}
                        className="min-h-[30px] rounded-lg px-2 py-1 text-[#3f3732] hover:bg-white"
                      >
                        <Plus size={13} />
                      </button>
                    </div>

                    <button
                      type="button"
                      disabled={busy || !!line.allocations?.length}
                      aria-label="Remove dish"
                      onClick={() => onRemove(line.item_id)}
                      className="min-h-[32px] rounded-lg px-2 py-1 text-[#756a62] hover:bg-[#fef2f2] hover:text-[#b91c1c]"
                    >
                      <Trash2 size={14} />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Budget Progress Indicator */}
          {cart.active_budget && (
            <div className="rounded-2xl border border-[#efe7dc] bg-[#fcf9f4] p-3">
              <div className="flex items-center justify-between text-xs font-semibold">
                <span className="text-[#5b514a]">Budget usage</span>
                <span
                  className={`tabular font-bold ${
                    overBudget ? "text-[#b91c1c]" : "text-[#15803d]"
                  }`}
                >
                  {budgetPct}% of {money(cart.active_budget)}
                </span>
              </div>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-[#e8dfd3]">
                <div
                  className={`h-full rounded-full transition-all duration-300 ${
                    overBudget
                      ? "bg-[#b91c1c]"
                      : budgetPct >= 85
                        ? "bg-[#d97706]"
                        : "bg-[#15803d]"
                  }`}
                  style={{ width: `${budgetPct}%` }}
                />
              </div>
              <p className="tabular mt-1.5 text-xs text-[#6c625b]">
                {overBudget
                  ? `Exceeds budget by ${money(cartTotal - budgetTotal)}`
                  : `${money(cart.remaining_budget || 0)} budget remaining`}
              </p>
            </div>
          )}

          {/* Validation Issues */}
          {cart.validation_issues.length > 0 && (
            <div className="space-y-1 rounded-xl border border-[#f5c2c7] bg-[#fef2f2] p-3 text-xs font-medium text-[#991b1b]">
              {cart.validation_issues.map((i) => (
                <p key={i.message} className="flex items-start gap-1.5">
                  <AlertTriangle size={13} className="mt-0.5 shrink-0" />
                  <span>{i.message}</span>
                </p>
              ))}
            </div>
          )}

          {/* Price Breakdown */}
          <div className="space-y-1.5 border-t border-[#e7ddd0] pt-3 text-sm">
            <div className="flex justify-between text-[#5b514a]">
              <span>Subtotal</span>
              <span className="tabular font-semibold">{money(cart.subtotal)}</span>
            </div>
            <div className="flex justify-between text-[#5b514a]">
              <span>Delivery</span>
              <span className="tabular font-semibold">
                {money(cart.delivery_fee)}
              </span>
            </div>
            <div className="flex justify-between border-t border-[#f0e8dc] pt-2 text-base font-extrabold text-[#1e1916]">
              <span>Total</span>
              <span className="tabular text-[#c94210]">{money(cart.total)}</span>
            </div>
          </div>

          <div className="space-y-2 pt-1">
            <button
              type="button"
              className="primary w-full py-3 text-sm font-bold"
              disabled={busy || !cart.eligible_for_checkout}
              onClick={onCheckout}
            >
              Review order
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={onClear}
              className="w-full border border-[#e7ddd0] bg-white py-2 text-xs font-semibold text-[#6c625b] hover:bg-[#fef2f2] hover:text-[#b91c1c]"
            >
              Clear cart
            </button>
          </div>
        </div>
      )}
    </aside>
  );
}
