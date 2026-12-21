from dataclasses import dataclass

from sqlalchemy import and_, case, func, or_, select

from app.core.money import to_paise
from app.core.normalization import canonical_allergens, key
from app.models import Dish, Profile
from app.schemas.catalogue import BudgetSource, Search

CATEGORIES = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


@dataclass(frozen=True)
class FoodPolicy:
    categories: frozenset[str]
    require_jain: bool
    excluded: tuple[str, ...]

    @classmethod
    def resolve(cls, profile: Profile, request: Search | None = None):
        prefs = request or Search()
        allowed = (
            CATEGORIES[profile.diet or "nonveg"] & CATEGORIES[prefs.diet or "nonveg"]
        )
        if prefs.vegetarian is not None:
            allowed = {k for k in allowed if (k == "veg") == prefs.vegetarian}
        if prefs.egg is not None:
            allowed = {k for k in allowed if (k == "egg") == prefs.egg}
        jain = "jain" in (profile.diet, prefs.diet) or prefs.jain is True
        if jain:
            allowed &= {"veg"}
        allergens = canonical_allergens(
            [key(v) for v in (profile.allergens or [])] + prefs.exclude_allergens
        )
        if prefs.egg is False:
            allergens.append("egg")
        return cls(frozenset(allowed), jain, tuple(allergens))

    def checks(self):
        # Use this same predicate for a cart lookup by dish ID. NULL never passes.
        # Reject noncanonical catalogue labels rather than letting an unnormalized
        # value bypass the array overlap check.
        labels = func.unnest(Dish.allergens).table_valued("label").render_derived()
        label = labels.c.label
        ambiguous = (
            select(1)
            .select_from(labels)
            .where(
                or_(
                    label.is_(None),
                    label
                    != func.lower(
                        func.regexp_replace(func.trim(label), r"\s+", " ", "g")
                    ),
                    label.in_(
                        [
                            "unknown",
                            "none",
                            "n/a",
                            "null",
                            "-",
                            "",
                            "free",
                            "allergen-free",
                            "peanut",
                            "milk",
                            "eggs",
                        ]
                    ),
                    label.op("~")(r"[,;|]"),
                )
            )
            .correlate(Dish)
            .exists()
        )
        yield "DISH_UNAVAILABLE", Dish.available
        yield "DIET_CONFLICT", Dish.diet.in_(sorted(self.categories))
        if self.require_jain:
            yield "DIET_CONFLICT", Dish.jain.is_(True)
        yield (
            "ALLERGEN_DATA_UNKNOWN",
            and_(
                Dish.allergens.is_not(None),
                ~ambiguous,
                ~and_(Dish.diet == "egg", ~Dish.allergens.overlap(["egg"])),
            ),
        )
        yield (
            "DIET_CONFLICT",
            and_(
                ~and_(Dish.diet == "veg", Dish.allergens.overlap(["egg"])),
                ~and_(
                    Dish.diet.in_(["veg", "egg"]),
                    Dish.allergens.overlap(["fish", "shellfish", "meat"]),
                ),
            ),
        )
        if self.excluded:
            yield "ALLERGEN_CONFLICT", ~Dish.allergens.overlap(list(self.excluded))

    def eligible(self):
        return and_(*(valid for _, valid in self.checks()))

    def violation(self):
        return case(*((valid.is_not(True), code) for code, valid in self.checks()))


@dataclass(frozen=True)
class Spending:
    limit: int | None
    source: BudgetSource

    @classmethod
    def resolve(cls, profile: Profile, query: Search):
        bounds = [to_paise(v) for v in (query.budget, query.max_price) if v is not None]
        if bounds:
            return cls(min(bounds), "explicit")
        if profile.default_budget_paise is not None:
            return cls(profile.default_budget_paise, "profile")
        return cls(None, "none")
