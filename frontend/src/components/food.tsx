import Image from "next/image";
import { Soup, Plus, Clock3 } from "lucide-react";
import { Dish, money } from "../lib/commerce";
export function Illustration({ large = false }: { large?: boolean }) {
  return (
    <svg
      viewBox="0 0 320 210"
      className={large ? "illustration large" : "illustration"}
      aria-label="Illustration of a bowl of noodles"
      role="img"
    >
      <ellipse cx="153" cy="176" rx="102" ry="10" fill="#d1b68c" />
      <path d="M43 105Q48 172 146 178Q234 174 250 105" fill="#bd4023" />
      <ellipse
        cx="146"
        cy="105"
        rx="104"
        ry="37"
        fill="#fbebc7"
        stroke="#ce6c3d"
        strokeWidth="6"
      />
      {[0, 1, 2, 3, 4].map((n) => (
        <path
          key={n}
          d={`M${65 + n * 7} 108q18 -43 55 -15t60 9t45 -8`}
          fill="none"
          stroke="#d99c30"
          strokeWidth="5"
        />
      ))}
      <ellipse
        cx="176"
        cy="100"
        rx="26"
        ry="19"
        fill="#fff6da"
        transform="rotate(-22 176 100)"
      />
      <circle cx="177" cy="99" r="10" fill="#eea328" />
      <path d="M86 95q-31 -42 9 -35q15 -31 31 -6q15 22 -40 41" fill="#548450" />
      <path
        d="m188 80 75 -61m-66 67 78 -58"
        stroke="#754130"
        strokeWidth="6"
        strokeLinecap="round"
      />
      <path
        d="M90 147q40 24 89 15"
        fill="none"
        stroke="#e78f67"
        strokeWidth="4"
      />
    </svg>
  );
}
export function Food({ dish, add }: { dish: Dish; add: () => void }) {
  return (
    <article className="food">
      {dish.diet === "veg" &&
      /(?:veg(?:etable)?|paneer) biryani/i.test(dish.dish_name) ? (
        <figure className="foodPhoto">
          <Image
            src="/food/vegetable-biryani.webp"
            width={154}
            height={104}
            alt="Representative vegetable biryani"
          />
          <figcaption>Representative photo</figcaption>
        </figure>
      ) : (
        <Soup className="foodIcon" aria-hidden="true" />
      )}
      <div>
        <small>{dish.restaurant_name}</small>
        <h3>{dish.dish_name}</h3>
        <p>
          {(
            {
              veg: "Vegetarian",
              nonveg: "Non-vegetarian",
              egg: "Contains egg",
            } as Record<string, string>
          )[dish.diet] || dish.diet}
          {dish.jain ? " · Jain" : ""} · <strong>{money(dish.price)}</strong>{" "}
          {dish.rating ? " · ★ " + dish.rating : ""}
        </p>
        {dish.eta_minutes && (
          <small>
            <Clock3 size={13} /> {dish.eta_minutes} min
          </small>
        )}
        <details>
          <summary>Dietary details</summary>
          {dish.spice} ·{" "}
          {dish.allergens == null
            ? "Allergen information unavailable"
            : dish.allergens.join(", ") || "No declared allergens"}
        </details>
        <button onClick={add}>
          <Plus size={15} /> Add
        </button>
      </div>
    </article>
  );
}
export function Brand() {
  return (
    <strong className="brand">
      <Soup /> twiggy<span>genie</span>
    </strong>
  );
}
