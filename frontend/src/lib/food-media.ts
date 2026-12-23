import type { Dish } from "./commerce";

export type FoodPhoto = {
  src: string;
  alt: string;
  representative: boolean;
};

export function getDishPhoto(dish: Pick<Dish, "dish_name" | "diet"> & { category?: string; cuisine?: string | null }): FoodPhoto | null {
  const name = dish.dish_name.toLowerCase();
  const cat = (dish.category || "").toLowerCase();
  const cuisine = (dish.cuisine || "").toLowerCase();

  if (/(biryani|pulao|rice|khichdi)/.test(name) || cat === "rice") {
    if (dish.diet === "veg" || /veg|paneer|jeera|curd|dal/.test(name)) {
      return {
        src: "/food/vegetable-biryani.webp",
        alt: `${dish.dish_name} representative rice dish`,
        representative: true,
      };
    }
    return {
      src: "/food/nonveg-biryani.webp",
      alt: `${dish.dish_name} representative biryani dish`,
      representative: true,
    };
  }

  if (/(dosa|uttapam|idli|vada)/.test(name) || cuisine.includes("south indian") || cuisine.includes("tamil")) {
    return {
      src: "/food/dosa-south.webp",
      alt: `${dish.dish_name} representative South Indian dish`,
      representative: true,
    };
  }

  if (/(noodles|manchurian|hakka)/.test(name) || cat === "noodles" || cuisine.includes("indo-chinese")) {
    return {
      src: "/food/noodles-indo.webp",
      alt: `${dish.dish_name} representative Indo-Chinese dish`,
      representative: true,
    };
  }

  if (/(pav|bhaji|misal|poha|dhokla|bhature|paratha|chaat)/.test(name) || cat === "snacks" || cat === "breakfast" || cuisine.includes("mumbai street")) {
    return {
      src: "/food/street-pavbhaji.webp",
      alt: `${dish.dish_name} representative street food dish`,
      representative: true,
    };
  }

  if (/(paneer|dal|makhani|korma|mushroom|rajma|curry|chettinad|fish|tikka|tandoori|prawns)/.test(name) || cat === "curry" || cat === "starters") {
    if (dish.diet === "nonveg" && /(chicken|mutton|fish|prawns)/.test(name)) {
      return {
        src: "/food/nonveg-biryani.webp",
        alt: `${dish.dish_name} representative spiced dish`,
        representative: true,
      };
    }
    return {
      src: "/food/curry-paneer.webp",
      alt: `${dish.dish_name} representative curry dish`,
      representative: true,
    };
  }

  if (/(thali|platter|feast)/.test(name) || cat === "thali" || cat === "platters") {
    return {
      src: "/food/hero-feast.webp",
      alt: `${dish.dish_name} representative feast platter`,
      representative: true,
    };
  }

  return null;
}

export function getDishNamePhoto(dishName: string): FoodPhoto {
  return (
    getDishPhoto({ dish_name: dishName, diet: "veg" }) || {
      src: "/food/hero-feast.webp",
      alt: `${dishName} representative dish`,
      representative: true,
    }
  );
}

export type QuickCategory = {
  id: string;
  label: string;
  subtitle: string;
  image: string;
  query: string;
  prompt: string;
};

export const HOME_CATEGORIES: QuickCategory[] = [
  {
    id: "biryani",
    label: "Biryani & Rice",
    subtitle: "Fragrant handi & pulao",
    image: "/food/nonveg-biryani.webp",
    query: "Biryani",
    prompt: "Show me the best biryani and rice bowls nearby",
  },
  {
    id: "south",
    label: "South Indian",
    subtitle: "Crisp dosa, idli & sambar",
    image: "/food/dosa-south.webp",
    query: "Dosa",
    prompt: "Find crispy dosa or South Indian meals nearby",
  },
  {
    id: "curries",
    label: "Curries & Paneer",
    subtitle: "Rich gravies & warm breads",
    image: "/food/curry-paneer.webp",
    query: "Paneer",
    prompt: "Recommend creamy paneer curries or dal makhani",
  },
  {
    id: "street",
    label: "Street & Pav",
    subtitle: "Mumbai pav bhaji & chaat",
    image: "/food/street-pavbhaji.webp",
    query: "Pav",
    prompt: "Find hot pav bhaji or quick street food snacks",
  },
  {
    id: "indo-chinese",
    label: "Indo-Chinese",
    subtitle: "Hakka noodles & manchurian",
    image: "/food/noodles-indo.webp",
    query: "Noodles",
    prompt: "Show me spicy hakka noodles and manchurian",
  },
  {
    id: "desserts",
    label: "Thalis & Sweets",
    subtitle: "Complete meals & kulfi",
    image: "/food/hero-feast.webp",
    query: "Kulfi",
    prompt: "Find a special thali or kulfi dessert",
  },
];

export const CUISINE_FILTERS = [
  "All",
  "North Indian",
  "South Indian",
  "Mumbai Street",
  "Hyderabadi",
  "Punjabi",
  "Indo-Chinese",
  "Coastal",
  "Maharashtrian",
  "Gujarati",
  "Kerala",
  "Tamil",
] as const;
