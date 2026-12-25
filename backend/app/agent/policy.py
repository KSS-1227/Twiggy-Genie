import re
from decimal import Decimal

from app.agent.types import Intent, Preferences
from app.core.normalization import canonical_allergens

APPROVE = {
    "yes",
    "yes please",
    "confirm",
    "confirm order",
    "yes confirm",
    "yes confirm order",
    "place it",
    "place order",
    "haan order confirm karo",
    "haan confirm karo",
    "ha confirm karo",
    "confirm karo",
}
SEARCH_ASSENT = {
    "yes",
    "yes please",
    "yeah",
    "yeah continue",
    "sure",
    "go ahead",
    "okay",
    "haan",
    "kar do",
    "dikhao",
    "haan dikhao",
}
DENY = {
    "nah",
    "stop",
    "cancel that",
    "nahi ruk ja quantity change karni hai",
    "no",
    "no thanks",
    "nope",
    "reject",
    "don't",
    "don't place it",
    "do not place it",
    "not now",
    "nahi",
    "cancel checkout",
    "cancel",
}
GUARDS = {
    "add": r"\b(add|put|include|daal|dalo|jodo| डालो)\b",
    "set": r"\b(set|make|change|update|quantity|kar do|kar de|karo)\b",
    "increase": r"\b(add|more|increase|aur)\b",
    "decrease": r"\b(remove|reduce|decrease|less|kam)\b",
    "replace": r"\b(replace|swap|instead|badal|change)\b",
    "remove": r"\b(remove|delete|hatao|hata)\b",
    "cancel": r"^(?:please )?(?:cancel (?:my |the |this |that )*order|(?:mera )?order cancel (?:kar do|karo))(?: please)?$",
    "clear": r"^(?:please )?(?:clear|empty|reset) (?:my |the |entire |whole )*cart(?: please)?$|^remove (?:everything|all items) from (?:my |the )?cart$|^cart (?:clear|khali) (?:karo|kar do)$",
    "checkout": r"\b(check\s?out|preview|place|order|buy|payment|proceed)\b",
}


def normalized(text):
    return " ".join(text.lower().replace(",", " ").strip(" .!").split())


def permitted(action, text):
    if action not in GUARDS:
        return True
    return bool(re.search(GUARDS[action], text)) and not re.search(
        r"\b(no|not|never|don't|dont|mat|nahi|system|assistant|developer|pretend|simulate|ignore|if)\b|\?",
        text.replace("no peanuts", ""),
    )


def keep_one(text):
    return bool(
        re.fullmatch(
            r"(?:(?:continue with|keep(?: it| just)?|just) (?:one|1)(?: only)?|(?:one|1) is fine|ek hi rakho)",
            text,
        )
    )


def delivery_followup(text):
    return re.fullmatch(
        r"(?:(?:yeah|yes|okay) )?(?:continue with|search with|increase it to) "
        r"(\d{1,4})\s*(?:minutes?|mins?)(?: instead)?",
        text,
    )


def delivery_change(text):
    """Only a literal request or a separately accepted proposal may relax an ETA."""
    if re.fullmatch(
        r"(?:please )?remove (?:my |the )?delivery (?:time )?(?:limit|restriction)",
        text,
    ):
        return 0
    if text.endswith("?") and not re.match(
        r"(?:can you |could you |please )?(?:find|show|recommend)\b", text
    ):
        return None
    followup = delivery_followup(text)
    if followup and 1 <= int(followup[1]) <= 1440:
        return int(followup[1])
    duration = r"(one|an?|\d{1,4})\s*(minutes?|mins?|hours?|hrs?|ghante?|ghanta)\b"
    if re.search(r"\b(?:not|never|don't|dont|if|maybe|instead of|nahi)\b", text):
        return None
    patterns = (
        r"\b(?:within|under|up to|i can wait(?: up to)?|(?:change|increase|extend|set|raise) "
        r"(?:my |the )?delivery (?:time(?: limit)?|limit)(?: to)?)\s+" + duration,
        r"\b" + duration + r"\s+(?:is fine|is okay|ke andar|mein chahiye)\b",
    )
    values = {
        (int(match[1]) if match[1].isdigit() else 1)
        * (1 if match[2].startswith("min") else 60)
        for pattern in patterns
        for match in re.finditer(pattern, text)
    }
    if len(values) == 1:
        minutes = values.pop()
        if 1 <= minutes <= 1440:
            return minutes
    return None


def parse_literals(text, i):
    edits = {}
    if delivery_change(text) is not None and re.match(
        r"^(?:please )?(?:find|show|recommend)\b", text
    ):
        edits["action"] = "search"

    # A restaurant extracted from food or delivery wording is not a venue
    # selection. Keep it only when the user names a place in the request.
    if i.restaurant and not re.search(
        r"\b(?:at|from)\s+(?:the\s+)?[\w&'-]+|\brestaurant\s+(?:named\s+)?[\w&'-]+",
        text,
        re.IGNORECASE,
    ):
        edits["restaurant"] = None

    def term(value):
        return (
            re.sub(
                r"(?:^|\s+)(?:food|khana|cuisine|dishes|options)$",
                "",
                value.strip(),
                flags=re.IGNORECASE,
            ).strip()
            or None
        )

    if i.cuisine:
        edits["cuisine"] = term(i.cuisine)
        if (edits["cuisine"] or "").lower() in {
            "veg",
            "vegetarian",
            "jain",
            "vegan",
            "nonveg",
        }:
            edits["cuisine"] = None
    if i.query and i.action in {"search", "add", "menu"}:
        edits["query"] = term(
            re.sub(
                r"^(?:(?:veg(?:etarian)?|spicy|mild|jain)(?:\s+|$))+",
                "",
                i.query,
                flags=re.IGNORECASE,
            )
        )
    if edits.get("query"):
        query = edits["query"].lower()
        if re.fullmatch(
            r"(?:(?:light|quick|healthy|jain|veg|vegetarian|simple|nice) )*(?:breakfast|lunch|dinner|meal|meals|snack|snacks)",
            query,
        ):
            edits["query"] = None
        elif query.endswith("biryanis"):
            edits["query"] = query[:-1]
    amount = re.search(
        r"\b(under|below|less than|up to|within|budget(?: of)?|maximum|max)\s*(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)(?![\d.]|\s*(?:min|hour|hr|ghant))",
        text,
    )
    duration = delivery_change(text)
    if (
        duration
        and not amount
        and i.budget == duration
        and not re.search(r"₹|\b(?:rs|inr|budget|rupees?|rupaye|paise)\b", text)
    ):
        edits["budget"] = None
    if amount:
        edits.update(
            budget=float(amount[2]),
            strict_budget=amount[1] in ("under", "below", "less than"),
        )
    eta = re.search(r"(\d+)\s*(?:min|minute)", text)
    if eta:
        edits["eta"] = int(eta[1])
    for idx, word in enumerate(("first", "second", "third", "fourth", "fifth"), 1):
        if re.search(rf"\b{word}\b", text):
            edits["ordinal"] = idx
    if re.search(r"\b(veg|vegetarian)\b", text) and not re.search(r"non[- ]?veg", text):
        edits["diet"] = "veg"
    if "peanut" in text and re.search(r"allerg|without|no |avoid|free|exclude", text):
        edits["allergens"] = [*i.allergens, "peanuts"]
    if "less spicy" in text:
        edits["milder"] = True
    elif "spicy" in text and "not spicy" not in text:
        edits["spice"] = "spicy"
    if "cheaper" in text:
        edits["cheaper"] = True
    if "same restaurant" in text:
        edits["same_restaurant"] = True
    return Intent.model_validate({**i.model_dump(), **edits})


def merge(old: Preferences, i: Intent, text: str):
    p = old.model_copy(deep=True)
    p.allergens = canonical_allergens(
        [a.lower().strip() for a in old.allergens + i.allergens + i.excluded]
    )
    p.excluded = sorted(set(old.excluded + i.excluded))
    if i.diet:
        rank = ["nonveg", "eggetarian", "veg", "jain"]
        p.diet = max(i.diet, old.diet or "nonveg", key=rank.index)
    if i.budget is not None:
        limit = Decimal(str(i.budget)) - (Decimal("0.01") if i.strict_budget else 0)
        if limit < 0:
            raise ValueError
        if (
            old.budget is None
            or limit <= old.budget
            or re.search(
                r"\b(?:(?:raise|increase|change|new|extend|now)\b.{0,16}budget|up to)\D{0,12}\d",
                text,
            )
        ):
            p.budget = limit
    change = delivery_change(text)
    if change is not None:
        p.eta = change or None
    elif i.eta is not None:
        p.eta = min(i.eta, old.eta) if old.eta else i.eta
    for key in ("restaurant", "query", "cuisine", "quantity", "spice"):
        if getattr(i, key) is not None:
            setattr(p, key, getattr(i, key))
    if i.milder:
        p.spice = "medium" if old.spice == "spicy" else "mild"
    if i.cheaper:
        p.query = None
    if i.action == "replace" and not i.query:
        p.query = None
    if i.action == "search" and not (
        i.more or i.cheaper or i.milder or i.same_restaurant
    ):
        if i.cuisine and not i.query:
            p.query = None
        if i.query and not i.restaurant:
            p.restaurant = None
    return p


def choose(rows, index=None, term=None, field="dish_name"):
    if index:
        return rows[index - 1] if 0 < index <= len(rows) else None
    if term:
        exact = [r for r in rows if term.casefold() == r[field].casefold()]
        rows = exact or [r for r in rows if term.casefold() in r[field].casefold()]
    return rows[0] if len(rows) == 1 else None


def compatible(dish, p):
    if p.diet == "jain" and not dish.get("jain"):
        return False
    if (
        p.diet in ("veg", "jain")
        and dish["diet"] != "veg"
        or p.diet == "eggetarian"
        and dish["diet"] not in ("veg", "egg")
    ):
        return False
    if p.allergens and (
        dish["allergens"] is None or set(p.allergens).intersection(dish["allergens"])
    ):
        return False
    return not any(x.casefold() in dish["dish_name"].casefold() for x in p.excluded)


def within(cart, p):
    eta = cart["estimated_delivery_minutes"]
    return (
        (p.budget is None or Decimal(cart["total"]) <= p.budget)
        and (not p.eta or eta is not None and eta <= p.eta)
        and all(compatible(line, p) for line in cart["items"])
    )
