import Image from "next/image";
import {
  ArrowUpRight,
  Clock3,
  CloudSun,
  Flame,
  History,
  MapPin,
  SlidersHorizontal,
  Sparkles,
  Utensils,
  Volume2,
} from "lucide-react";
import { Order, Profile, money } from "../lib/commerce";
import { HOME_CATEGORIES, getDishNamePhoto } from "../lib/food-media";

const DIET_LABELS: Record<string, string> = {
  veg: "Vegetarian",
  nonveg: "Non-vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
};

export function WelcomeHome({
  profile,
  recentOrders,
  busy,
  onChat,
  onExplore,
  onProfile,
  voiceLang,
  setVoiceLang,
  autoVoice,
  setAutoVoice,
}: {
  profile: Profile;
  recentOrders: Order[];
  busy: boolean;
  onChat: (prompt: string) => void;
  onExplore: (query?: string, cuisine?: string) => void;
  onProfile: () => void;
  voiceLang: string;
  setVoiceLang: (l: string) => void;
  autoVoice: boolean;
  setAutoVoice: (v: boolean) => void;
}) {
  const hour = new Date().getHours();
  const greeting =
    hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  const deliveredOrders = recentOrders.filter((o) => o.status === "DELIVERED");
  const budget = Number(profile.default_budget || 300);

  const quickSuggestions = [
    {
      title: "Find food for this time of day",
      subtitle: "Curated for the current meal window",
      image: "/food/hero-feast.webp",
      prompt: "Find food for this time of day",
    },
    {
      title: `Something spicy under ₹${budget}`,
      subtitle: "Bold flavours within your budget",
      image: "/food/curry-paneer.webp",
      prompt: `Something spicy under ₹${budget}`,
    },
    {
      title: "Quick bites in 20 minutes",
      subtitle: "Fastest kitchens near you",
      image: "/food/street-pavbhaji.webp",
      prompt: "Quick bites in 20 minutes",
    },
    {
      title: "Find vegetarian meals nearby",
      subtitle: "Fresh local veg favourites",
      image: "/food/dosa-south.webp",
      prompt: "Find vegetarian meals nearby",
    },
  ];

  return (
    <div className="mx-auto max-w-4xl space-y-6 pb-4">
      {/* Hero Banner */}
      <section className="overflow-hidden rounded-3xl border border-[#e7ddd0] bg-white shadow-[var(--shadow-md)]">
        <div className="grid md:grid-cols-[1.15fr_0.85fr]">
          <div className="flex flex-col justify-between p-5 sm:p-7">
            <div>
              <div className="inline-flex items-center gap-1.5 rounded-full bg-[#fdf0e8] px-3 py-1 text-xs font-bold text-[#c94210]">
                <Sparkles size={13} />
                <span>
                  {greeting}
                  {profile.display_name ? `, ${profile.display_name}` : ""}
                </span>
              </div>

              <h1 className="mt-3 text-3xl font-extrabold leading-[1.1] tracking-tight text-[#1e1916] sm:text-4xl">
                What are you craving today?
              </h1>

              <p className="mt-2.5 max-w-md text-sm leading-relaxed text-[#62574f]">
                Ask Genie in plain English or Hinglish to discover dishes,
                check allergens, compare delivery times, and build your cart.
              </p>
            </div>

            {/* Active Dietary & Budget Preference Indicators */}
            <div className="mt-5 flex flex-wrap items-center gap-2">
              {profile.city && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#faf6f0] px-3 py-1 text-xs font-semibold text-[#3f3732] ring-1 ring-[#e7ddd0]">
                  <MapPin size={12} className="text-[#c94210]" />
                  {profile.city}
                </span>
              )}
              {profile.diet && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#ecfdf5] px-3 py-1 text-xs font-semibold text-[#15803d] ring-1 ring-[#bbf7d0]">
                  <Utensils size={12} />
                  {DIET_LABELS[profile.diet] || profile.diet}
                </span>
              )}
              {profile.default_budget && (
                <span className="tabular inline-flex items-center gap-1 rounded-full bg-[#fdf0e8] px-3 py-1 text-xs font-semibold text-[#9e3009] ring-1 ring-[#f2cab6]">
                  Budget {money(profile.default_budget)}
                </span>
              )}
              {profile.allergens?.length > 0 && (
                <span className="inline-flex items-center gap-1 rounded-full bg-[#fef2f2] px-3 py-1 text-xs font-semibold text-[#b91c1c] ring-1 ring-[#fecaca]">
                  No {profile.allergens.join(", ")}
                </span>
              )}
              <button
                type="button"
                onClick={onProfile}
                className="min-h-[28px] rounded-full border border-[#e7ddd0] bg-white px-2.5 py-1 text-xs font-semibold text-[#5b514a] hover:bg-[#faf6f0]"
              >
                <SlidersHorizontal size={11} /> Preferences
              </button>
            </div>
          </div>

          <div className="relative min-h-[190px] bg-[#f4e8d8] md:min-h-[260px]">
            <Image
              src="/food/hero-feast.webp"
              alt="Freshly prepared Indian biryani, paneer curry, and garlic naan"
              fill
              priority
              sizes="(max-width: 768px) 100vw, 380px"
              className="object-cover"
            />
          </div>
        </div>
      </section>

      {/* Quick Ordering Suggestions with Food Imagery */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-extrabold text-[#1e1916]">
            Quick suggestions
          </h2>
          <button
            type="button"
            disabled={busy}
            onClick={() => onChat("Food for today's weather")}
            className="inline-flex items-center gap-1.5 rounded-full border border-[#f2cab6] bg-[#fdf0e8] px-3 py-2 text-xs font-bold text-[#9e3009] hover:bg-[#fae2d2] disabled:opacity-50"
          >
            <CloudSun size={16} /> Food for today’s weather
          </button>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {quickSuggestions.map((item) => (
            <button
              key={item.title}
              type="button"
              disabled={busy}
              onClick={() => onChat(item.prompt)}
              className="group flex items-center gap-3.5 rounded-2xl border border-[#e7ddd0] bg-white p-3 text-left shadow-[var(--shadow-sm)] hover:border-[#d6673b] hover:shadow-[var(--shadow-md)]"
            >
              <div className="relative h-16 w-16 shrink-0 overflow-hidden rounded-xl bg-[#f4e8d8]">
                <Image
                  src={item.image}
                  alt={item.title}
                  fill
                  sizes="64px"
                  className="object-cover transition-transform duration-300 group-hover:scale-105"
                />
              </div>
              <div className="min-w-0 flex-1">
                <span className="block truncate text-sm font-bold text-[#1e1916]">
                  {item.title}
                </span>
                <span className="mt-0.5 block truncate text-xs font-normal text-[#6c625b]">
                  {item.subtitle}
                </span>
              </div>
              <ArrowUpRight
                size={17}
                className="shrink-0 text-[#c94210] transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5"
              />
            </button>
          ))}
        </div>
      </section>

      {/* Personalized Recommendations from Actual Order History */}
      {deliveredOrders.length > 0 && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="inline-flex items-center gap-2 text-base font-extrabold text-[#1e1916]">
              <History size={17} className="text-[#c94210]" />
              From your order history
            </h2>
            <button
              type="button"
              disabled={busy}
              onClick={() =>
                onChat("Recommend something based on my previous orders")
              }
              className="border border-[#f2cab6] bg-[#fdf0e8] px-3 py-1.5 text-xs font-bold text-[#9e3009] hover:bg-[#fae2d2]"
            >
              Based on past orders <ArrowUpRight size={13} />
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {deliveredOrders.slice(0, 2).map((order) => {
              const firstDish = order.items[0]?.dish_name || order.restaurant.name;
              const photo = getDishNamePhoto(firstDish);
              return (
                <button
                  key={order.order_id}
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    onChat(
                      `Recommend something similar to ${firstDish} from ${order.restaurant.name}`,
                    )
                  }
                  className="group flex items-center gap-3.5 rounded-2xl border border-[#e7ddd0] bg-white p-3 text-left shadow-[var(--shadow-sm)] hover:border-[#d6673b]"
                >
                  <div className="relative h-14 w-14 shrink-0 overflow-hidden rounded-xl bg-[#f4e8d8]">
                    <Image
                      src={photo.src}
                      alt={photo.alt}
                      fill
                      sizes="56px"
                      className="object-cover"
                    />
                  </div>
                  <div className="min-w-0 flex-1">
                    <span className="block truncate text-xs font-semibold text-[#756a62]">
                      {order.restaurant.name}
                    </span>
                    <span className="block truncate text-sm font-bold text-[#1e1916]">
                      {firstDish}
                      {order.items.length > 1
                        ? ` + ${order.items.length - 1} more`
                        : ""}
                    </span>
                    <span className="tabular text-xs font-semibold text-[#c94210]">
                      Last ordered {money(order.total)}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Food Categories Connected to Explore Catalogue */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-extrabold text-[#1e1916]">
            Browse by craving
          </h2>
          <button
            type="button"
            onClick={() => onExplore()}
            className="min-h-[30px] px-2 text-xs font-bold text-[#c94210] hover:bg-[#fdf0e8]"
          >
            View full catalogue <ArrowUpRight size={13} />
          </button>
        </div>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {HOME_CATEGORIES.map((cat) => (
            <button
              key={cat.id}
              type="button"
              onClick={() => onExplore(cat.query)}
              className="group flex flex-col items-start overflow-hidden rounded-2xl border border-[#e7ddd0] bg-white p-0 text-left shadow-[var(--shadow-sm)] hover:border-[#d6673b]"
            >
              <div className="relative aspect-[4/3] w-full overflow-hidden bg-[#f4e8d8]">
                <Image
                  src={cat.image}
                  alt={cat.label}
                  fill
                  sizes="(max-width: 640px) 50vw, 150px"
                  className="object-cover transition-transform duration-300 group-hover:scale-105"
                />
              </div>
              <div className="w-full p-2.5">
                <span className="block truncate text-xs font-bold text-[#1e1916]">
                  {cat.label}
                </span>
                <span className="block truncate text-[11px] font-normal text-[#6c625b]">
                  {cat.subtitle}
                </span>
              </div>
            </button>
          ))}
        </div>
      </section>

      {/* Compact Voice Playback Settings */}
      <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#e7ddd0] bg-white px-4 py-3 text-xs text-[#4a423d]">
        <div className="flex items-center gap-2 font-semibold">
          <Volume2 size={15} className="text-[#c94210]" />
          <span>Voice playback</span>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <label className="!flex items-center gap-2 text-xs font-semibold">
            <span>Playback language</span>
            <select
              value={voiceLang}
              onChange={(e) => setVoiceLang(e.target.value)}
              className="!w-auto min-h-[34px] rounded-xl bg-[#faf6f0] !py-1 !px-2.5 text-xs font-semibold"
            >
              <option value="en-IN">English</option>
              <option value="hi-IN">Hindi</option>
            </select>
          </label>
          <label className="!flex items-center gap-2 text-xs font-semibold">
            <input
              type="checkbox"
              checked={autoVoice}
              onChange={(e) => setAutoVoice(e.target.checked)}
            />
            <span>Read new replies aloud</span>
          </label>
        </div>
      </section>

      <div className="flex flex-wrap items-center justify-center gap-4 pt-1 text-xs text-[#857a72]">
        <span className="inline-flex items-center gap-1">
          <Clock3 size={12} /> Live delivery estimates
        </span>
        <span className="inline-flex items-center gap-1">
          <Flame size={12} /> Allergen-checked picks
        </span>
      </div>
    </div>
  );
}
