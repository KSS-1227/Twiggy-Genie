import Image from "next/image";
import {
  Clock3,
  Flame,
  Plus,
  ShieldAlert,
  Sparkles,
  Star,
  UtensilsCrossed,
  ChevronDown,
} from "lucide-react";
import { Dish, money } from "../lib/commerce";
import { getDishPhoto } from "../lib/food-media";

export type ExtendedDish = Dish & {
  category?: string;
  cuisine?: string | null;
  prep_minutes?: number;
  restaurant_open?: boolean;
  match_details?: {
    diet_compatible?: boolean;
    allergen_conflict?: boolean;
    within_budget?: boolean | null;
    within_eta?: boolean | null;
  };
};

export function Brand({ inverted = false }: { inverted?: boolean }) {
  return (
    <span className={inverted ? "brand !text-white" : "brand"}>
      <span className="brandIcon" aria-hidden="true">
        <UtensilsCrossed size={19} strokeWidth={2.4} />
      </span>
      twiggy
      <span className={inverted ? "brandWordmark !text-[#ff9c73]" : "brandWordmark"}>
        genie
      </span>
    </span>
  );
}

export function DietBadge({ diet, jain }: { diet: string; jain?: boolean | null }) {
  const isVeg = diet === "veg" || diet === "jain";
  const isEgg = diet === "egg" || diet === "eggetarian";
  const label =
    (
      {
        veg: "Vegetarian",
        nonveg: "Non-veg",
        egg: "Eggetarian",
        eggetarian: "Eggetarian",
        jain: "Jain",
      } as Record<string, string>
    )[diet] || diet;

  const boxColor = isVeg
    ? "border-[#15803d]"
    : isEgg
      ? "border-[#b45309]"
      : "border-[#b91c1c]";
  const dotColor = isVeg
    ? "bg-[#15803d]"
    : isEgg
      ? "bg-[#b45309]"
      : "bg-[#b91c1c]";

  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#4a423d]">
      <span
        aria-hidden="true"
        className={`inline-flex h-4 w-4 items-center justify-center rounded-[4px] border-[1.5px] bg-white ${boxColor}`}
      >
        <span className={`h-2 w-2 rounded-full ${dotColor}`} />
      </span>
      <span>{label}</span>
      {jain && diet !== "jain" && (
        <span className="rounded-full bg-[#fef3c7] px-2 py-0.5 text-[11px] font-semibold text-[#92400e]">
          Jain
        </span>
      )}
    </span>
  );
}

export function Food({
  dish,
  add,
  disabled = false,
  onViewMenu,
  featured = false,
}: {
  dish: ExtendedDish;
  add: () => void;
  disabled?: boolean;
  onViewMenu?: () => void;
  featured?: boolean;
}) {
  const photo = getDishPhoto(dish);
  const allergenConflict = dish.match_details?.allergen_conflict;

  return (
    <article
      className={
        featured
          ? "food flex flex-col sm:col-span-2 sm:flex-row"
          : "food flex flex-col"
      }
    >
      <div
        className={
          featured
            ? "relative aspect-[16/10] w-full shrink-0 overflow-hidden bg-[#f5ede0] sm:aspect-auto sm:min-h-[210px] sm:w-[44%]"
            : "relative aspect-[16/10] w-full overflow-hidden bg-[#f5ede0]"
        }
      >
        {photo ? (
          <>
            <Image
              src={photo.src}
              alt={photo.alt}
              fill
              sizes="(max-width: 640px) 100vw, (max-width: 1100px) 50vw, 340px"
              className="object-cover transition-transform duration-300 hover:scale-[1.03]"
            />
            {photo.representative && (
              <span className="absolute bottom-2.5 left-2.5 rounded-full bg-[#1e1916]/75 px-2.5 py-0.5 text-[11px] font-medium text-[#fff9f2] backdrop-blur-sm">
                Representative photo
              </span>
            )}
          </>
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center gap-2 bg-gradient-to-br from-[#fdf0e8] to-[#f4e5d2] text-[#b44318]">
            <Sparkles size={28} strokeWidth={1.8} />
            <span className="text-xs font-semibold uppercase tracking-wider text-[#8c4322]">
              {dish.category || "Chef special"}
            </span>
          </div>
        )}
        {dish.rating != null && (
          <span className="tabular absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-full bg-white/95 px-2.5 py-1 text-xs font-bold text-[#1e1916] shadow-sm">
            <Star size={12} className="fill-[#e08b1a] text-[#e08b1a]" />
            {Number(dish.rating).toFixed(1)}
          </span>
        )}
      </div>

      <div className="flex flex-1 flex-col gap-2.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <DietBadge diet={dish.diet} jain={dish.jain} />
          {dish.eta_minutes != null && (
            <span className="tabular inline-flex items-center gap-1 rounded-full bg-[#f5efe6] px-2.5 py-0.5 text-xs font-semibold text-[#5a5049]">
              <Clock3 size={12} className="text-[#c94210]" />
              {dish.eta_minutes} min
            </span>
          )}
        </div>

        <div>
          <p className="truncate text-xs font-semibold uppercase tracking-wide text-[#7a6f67]">
            {dish.restaurant_name}
          </p>
          <h3 className="mt-0.5 text-base font-bold leading-snug text-[#1e1916]">
            {dish.dish_name}
          </h3>
        </div>

        {dish.reason && (
          <p className="text-xs leading-relaxed text-[#62574f]">{dish.reason}</p>
        )}

        <details className="group rounded-xl border border-[#efe7dc] bg-[#fcf9f4] px-3 py-2 text-xs text-[#5d534c]">
          <summary className="flex list-none items-center justify-between font-semibold text-[#4a423d]">
            <span className="inline-flex items-center gap-1.5">
              {allergenConflict && (
                <ShieldAlert size={13} className="text-[#b91c1c]" />
              )}
              Allergens &amp; spice info
            </span>
            <ChevronDown
              size={14}
              className="transition-transform group-open:rotate-180"
            />
          </summary>
          <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-[#efe7dc] pt-2">
            {dish.spice && (
              <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 font-medium capitalize text-[#5d534c] ring-1 ring-[#e7ddd0]">
                <Flame size={11} className="text-[#c94210]" />
                {dish.spice}
              </span>
            )}
            <span>
              {dish.allergens == null
                ? "Allergen information unavailable"
                : dish.allergens.length > 0
                  ? `Contains: ${dish.allergens.join(", ")}`
                  : "No declared allergens"}
            </span>
          </div>
        </details>

        <div className="mt-auto flex items-center justify-between gap-2 pt-1">
          <div className="tabular text-lg font-extrabold text-[#1e1916]">
            {money(dish.price)}
          </div>
          <div className="flex items-center gap-2">
            {onViewMenu && (
              <button
                type="button"
                onClick={onViewMenu}
                className="border border-[#e7ddd0] bg-[#faf6f0] px-3 py-2 text-xs font-semibold text-[#3f3732] hover:bg-[#f1e7da]"
              >
                Menu
              </button>
            )}
            <button
              type="button"
              disabled={disabled}
              onClick={add}
              className="primary px-4 py-2 text-sm font-bold"
            >
              <Plus size={15} strokeWidth={2.5} /> Add
            </button>
          </div>
        </div>
      </div>
    </article>
  );
}
