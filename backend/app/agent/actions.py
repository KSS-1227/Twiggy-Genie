from datetime import datetime
from decimal import ROUND_DOWN, Decimal
from difflib import get_close_matches
from uuid import UUID

from sqlalchemy import select

from app.agent.checkout import summary
from app.agent.policy import cart_line, choose, compatible, name_key
from app.agent.transport import ToolFailure, public
from app.agent.types import Intent
from app.models import Dish, Restaurant


def filters(p):
    return {
        "diet": p.diet,
        "excluded_allergens": p.allergens,
        "max_price": str(p.budget) if p.budget is not None else None,
        "max_eta_minutes": p.eta,
        "spice_level": p.spice,
        "cuisine": p.cuisine,
    }


def restaurant(m, i):
    if i.restaurant:
        rows = {d["restaurant_id"]: d for d in m.results}
        return choose(list(rows.values()), term=i.restaurant, field="restaurant_name")
    if i.same_restaurant and m.cart and m.cart["restaurant"]:
        return m.cart["restaurant"]
    if i.ordinal and i.action == "menu":
        return choose(m.results, i.ordinal)
    return m.selected or choose(
        list({d["restaurant_id"]: d for d in m.results}.values())
    )


async def corrected_query(turn, query, rid):
    stmt = (
        select(Dish.name)
        .join(Restaurant)
        .where(Restaurant.retired_at.is_(None))
        .distinct()
    )
    if rid:
        stmt = stmt.where(Restaurant.id == UUID(str(rid)))
    with turn.db.no_autoflush:
        names = (await turn.db.scalars(stmt)).all()
    keys = {name_key(name): name for name in sorted(names)}
    needle = name_key(query)
    if needle in keys:
        return keys[needle] if keys[needle].casefold() != query.casefold() else None
    close = get_close_matches(needle, keys, n=2, cutoff=0.84)
    if not close and len(needle.split()) > 1:
        by_words = {}
        for key in keys:
            by_words.setdefault(" ".join(sorted(key.split())), []).append(key)
        groups = get_close_matches(
            " ".join(sorted(needle.split())), by_words, n=2, cutoff=0.84
        )
        close = [key for group in groups for key in by_words[group]]
    return keys[close[0]] if len(close) == 1 else None


def offer_dishes(turn, m, i):
    m.resume = i
    m.dish_choice = True
    recommend(turn, m)
    options = (
        "Reply 'Swap' or 'Keep original'."
        if i.action == "replace" and len(m.results) == 1
        else "Which dish should I use? Reply with a listed number or 'Cancel'."
    )
    turn.ask(turn.answer.message + "\n" + options)


async def discover(turn, m, i, rid=None):
    p = m.preferences
    if i.more:
        rid = rid or m.menu_id
    args = filters(p)
    if i.faster:
        args["sort_by"] = "fastest"
    if i.cheaper:
        source = next(
            (
                r
                for r in (m.cart or {}).get("items", [])
                if i.target and r["item_id"] == i.target
            ),
            None,
        )
        if not source and not m.results:
            return turn.ask("Which dish should I compare prices with?")
        reference = (
            Decimal(source["unit_price"])
            if source
            else min(Decimal(d["price"]) for d in m.results)
        )
        ceiling = reference - Decimal(".01")
        if p.budget is not None:
            per_portion = (p.budget / max(p.quantity, 1)).quantize(
                Decimal(".01"), rounding=ROUND_DOWN
            )
            ceiling = min(ceiling, per_portion)
        args.update(
            max_price=str(ceiling),
            sort_by="price_asc",
        )
    if not rid and (i.same_restaurant or i.action == "menu" or p.restaurant):
        r = restaurant(m, i)
        rid = r["restaurant_id"] if r else None
        if not rid and not p.restaurant:
            return request_choice(turn, m, i, "Which restaurant’s menu would you like?")
    offset = m.offset + len(m.results) if i.more else 0
    query = p.query if i.action != "menu" else i.query
    if not rid:
        found = await turn.tools.call(
            "search_restaurants",
            query=p.restaurant or query,
            limit=3,
            offset=offset,
            **args,
        )
        rows = found["items"]
        if p.restaurant:
            match = choose(rows, term=p.restaurant, field="name")
            if not match:
                return turn.ask("Which open restaurant should I look in?")
            rid = match["restaurant_id"]
        elif found["total"] == 1 and rows and not offset:
            rid = rows[0]["restaurant_id"]
        dishes = [r["recommended_dish"] for r in rows]
    if rid:
        found = await turn.tools.call(
            "get_menu", restaurant_id=rid, query=query, limit=3, offset=offset, **args
        )
        dishes = found["items"]
    if (
        not dishes
        and query
        and i.action in {"search", "add", "replace"}
        and not offset
        and not i.cheaper
        and hasattr(turn, "db")
    ):
        corrected = await corrected_query(turn, query, rid)
        if corrected:
            tool = "get_menu" if rid else "search_restaurants"
            scope = {"restaurant_id": rid} if rid else {}
            found = await turn.tools.call(
                tool, **scope, query=corrected, limit=3, offset=0, **args
            )
            dishes = (
                found["items"]
                if rid
                else [r["recommended_dish"] for r in found["items"]]
            )
            if i.action in {"add", "replace"}:
                m.results = [public(d) for d in dishes if compatible(d, p)]
                if m.results:
                    offer_dishes(turn, m, i)
                    return None
    m.offset = offset
    m.menu_id = rid
    m.results = [public(d) for d in dishes if compatible(d, p)]
    m.last_results["matches"] = found["total"]
    if not m.results:
        if i.cheaper:
            quantity = max(p.quantity, 1)
            per_portion = (
                (p.budget / quantity).quantize(Decimal(".01"), rounding=ROUND_DOWN)
                if p.budget is not None
                else None
            )
            budget = (
                f" under ₹{per_portion} each"
                if per_portion is not None
                else " below the current dish price"
            )
            eta = f", within {p.eta} minutes" if p.eta else ""
            allergies = f", avoiding {', '.join(p.allergens)}" if p.allergens else ""
            turn.say(
                "RECOMMENDATIONS",
                f"I couldn’t find a cheaper eligible dish for {quantity} "
                f"portion{'s' if quantity != 1 else ''}{budget}{eta}{allergies}. "
                "Your cart is unchanged.",
            )
        elif p.eta and p.eta < 1440 and "increase_eta" in found["suggestions"]:
            proposed_limit = min(1440, p.eta + 30)

            async def search_at(limit, sort_by=None):
                proposed_args = {**args, "max_eta_minutes": limit}
                if sort_by:
                    proposed_args["sort_by"] = sort_by
                if rid:
                    return await turn.tools.call(
                        "get_menu",
                        restaurant_id=rid,
                        query=query,
                        limit=50,
                        offset=0,
                        **proposed_args,
                    )
                return await turn.tools.call(
                    "search_restaurants",
                    query=p.restaurant or query,
                    limit=50,
                    offset=0,
                    **proposed_args,
                )

            proposed = await search_at(proposed_limit)
            if not proposed["total"]:
                broad = await search_at(1440, "fastest")
                fastest = [
                    row["eta_minutes"]
                    for row in broad["items"]
                    if row.get("eta_minutes") is not None
                ]
                if fastest:
                    proposed_limit = min(fastest)
                    proposed = await search_at(proposed_limit, "fastest")
            if proposed["total"]:
                m.resume = Intent(action="search", eta=proposed_limit)
                m.search_offer = True
                turn.ask(
                    f"No eligible dishes were found within {p.eta} minutes. "
                    f"I found eligible options within {proposed_limit} minutes. "
                    f"Reply 'Yeah' to continue with a {proposed_limit}-minute delivery limit, "
                    "or 'No' to keep your current limit."
                )
        if not m.resume and not i.cheaper:
            message = (
                f"I found no eligible dishes within your {p.eta}-minute limit at your saved location."
                if p.eta
                else "No eligible dish matched this search."
            )
            if query:
                m.resume = Intent(action="search")
                m.search_offer = True
                message += " Reply 'Show similar dishes' to broaden the dish search or 'Search another dish'."
            turn.say("RECOMMENDATIONS", message)
        return None
    return m.results


def recommend(turn, m):
    for dish in m.results:
        if m.language == "hinglish":
            reason = f"{dish['restaurant_name']} ka {dish['dish_name']} ₹{dish['price']} ka hai"
            if dish["eta_minutes"] is not None:
                reason += (
                    f", delivery mein lagbhag {dish['eta_minutes']} minute lagenge"
                )
            turn.answer.recommendations.append({**dish, "reason": reason + "."})
            continue
        reason = (
            f"{dish['dish_name']} at {dish['restaurant_name']} costs ₹{dish['price']}"
        )
        if dish["eta_minutes"] is not None:
            reason += f", estimated delivery in {dish['eta_minutes']} minutes"
        turn.answer.recommendations.append({**dish, "reason": reason + "."})
    turn.say(
        "RECOMMENDATIONS",
        "\n".join(
            f"{n}. {r['reason']}" for n, r in enumerate(turn.answer.recommendations, 1)
        ),
    )


async def cart_view(turn, m):
    m.cart = public(await turn.tools.call("view_cart"))
    return m.cart


async def keep_cart_portion(turn, m, item_id):
    cart = await cart_view(turn, m)
    if item_id is None and len(cart["items"]) == 1:
        item_id = cart["items"][0]["item_id"]
    line = next((row for row in cart["items"] if row["item_id"] == item_id), None)
    if not line:
        turn.answer.cart = cart
        return turn.ask("Which current cart item should I keep at one portion?")
    if line["quantity"] != 1:
        cart = public(
            await turn.tools.call(
                "update_cart_item",
                item_id=item_id,
                quantity=1,
                expected_version=cart["version"],
            )
        )
    m.cart = turn.answer.cart = cart
    m.resume = Intent(action="checkout")
    turn.ask(f"{summary(cart)}. Would you like to proceed to checkout?")


def request_choice(turn, m, i, question):
    m.resume = i
    turn.ask(question)


async def comparative_options(turn, m, i, cart, line, selected=None):
    p = m.preferences
    rid = cart["restaurant"]["restaurant_id"]
    heat = await turn.db.scalar(
        select(Dish.spice).where(Dish.id == UUID(line["dish_id"]))
    )
    m.source_spice = heat
    levels = ("mild", "medium", "spicy")
    quantity = i.quantity or line["quantity"]
    criteria = filters(p)
    other_prep = max(
        (
            r["preparation_minutes"]
            for r in cart["items"]
            if r["item_id"] != line["item_id"]
        ),
        default=0,
    )
    deadlines = [v for v in (p.eta, cart["max_eta_minutes"]) if v is not None]
    if cart["deliver_by"]:
        deadlines.append(
            (datetime.fromisoformat(cart["deliver_by"]) - turn.arrived).total_seconds()
            / 60
        )
    caps = (cart.get("active_budget"), p.budget)
    budget = min((Decimal(str(v)) for v in caps if v is not None), default=None)
    if budget is not None:
        cap = (budget - Decimal(cart["total"]) + Decimal(line["line_total"])) / quantity
        if cap < 0:
            return turn.ask(
                "The other items already exceed your budget. Which one should we change?"
            )
        criteria["max_price"] = str(cap.quantize(Decimal(".01"), rounding=ROUND_DOWN))
    if i.milder or i.hotter:
        criteria["spice_level"] = None
    eligible = []
    offset = 0
    while True:
        page = await turn.tools.call(
            "get_menu", restaurant_id=rid, limit=50, offset=offset, **criteria
        )
        for d in page["items"]:
            if d["dish_id"] == line["dish_id"] or not compatible(d, p):
                continue
            if selected and d["dish_id"] != selected:
                continue
            if i.milder or i.hotter:
                if heat not in levels or d["spice"] not in levels:
                    continue
                delta = levels.index(d["spice"]) - levels.index(heat)
                if (i.milder and delta >= 0) or (i.hotter and delta <= 0):
                    continue
            if i.cheaper and Decimal(d["price"]) >= Decimal(line["unit_price"]):
                continue
            if i.faster or deadlines:
                travel = d["travel_minutes"]
                if travel is None:
                    continue
                resulting_eta = max(other_prep, d["prep_minutes"]) + travel
                if deadlines and resulting_eta > min(deadlines):
                    continue
                if (
                    i.faster
                    and resulting_eta
                    >= max(other_prep, line["preparation_minutes"]) + travel
                ):
                    continue
            eligible.append(public(d))
        offset += len(page["items"])
        if len(eligible) >= 3 or not page["items"] or offset >= page["total"]:
            break
    if selected:
        return eligible[0] if eligible else None
    m.results = eligible[:3]
    m.resume = i.model_copy(
        update={
            "target": line["item_id"],
            "quantity": quantity,
            "query": None,
            "ordinal": None,
        }
    )
    m.dish_choice = True
    if not m.results:
        return turn.ask(
            "No verified replacement meets that change and your current requirements. Your cart is unchanged. Reply 'Keep original' or 'Explore alternatives'."
        )
    turn.answer.recommendations = m.results
    options = (
        "Reply 'Swap' or 'Keep original'."
        if len(m.results) == 1
        else "Reply with a dish number or 'Keep original'."
    )
    choices = "\n".join(
        f"{n}. {d['dish_name']} — ₹{d['price']}, {d['spice'] or 'unknown'} spice"
        for n, d in enumerate(m.results, 1)
    )
    return turn.ask(
        f"Replacement options for {line['dish_name']}:\n{choices}\n{options}"
    )


async def change(turn, m, i):
    action = i.action
    p = m.preferences
    cart = m.cart
    if action == "replace" or (
        not cart and (action != "add" or getattr(turn, "cart_id", None))
    ):
        cart = await cart_view(turn, m)
        if (
            action == "replace"
            and turn.selected_proposed_dish
            and cart["version"] != m.proposal_version
        ):
            return turn.ask(
                "Your cart changed after those options were shown. Which item would you like to replace?"
            )
    rows = cart["items"] if cart else []
    line = None
    if action not in ("add", "clear"):
        term = i.target or (i.query if action != "replace" else None)
        line = cart_line(
            rows,
            term,
            None if action == "replace" and i.target else i.ordinal,
            m.last_item,
        )
        if not line:
            m.source_choices = [r["item_id"] for r in rows]
            turn.answer.cart = cart
            return request_choice(
                turn,
                m,
                i,
                "Which cart item do you mean? "
                + ", ".join(f"{idx}. {r['dish_name']}" for idx, r in enumerate(rows, 1))
                if rows
                else "Your cart is empty. What would you like to find?",
            )
    args = {"expected_version": cart["version"] if cart else None}
    if line:
        args["item_id"] = line["item_id"]
    dish = None
    if action in ("add", "replace"):
        candidates = m.results
        rid = (
            cart["restaurant"]["restaurant_id"] if cart and cart["restaurant"] else None
        )
        comparative = action == "replace" and (
            i.milder or i.hotter or i.cheaper or i.faster
        )
        if comparative and not turn.selected_proposed_dish:
            return await comparative_options(turn, m, i, cart, line)
        dish = choose(candidates, i.ordinal, i.query)
        if i.ordinal and not dish:
            return request_choice(
                turn, m, i, "Which of the listed dishes should I use?"
            )
        if not i.ordinal and (
            (action == "replace" and not turn.resuming)
            or (i.query and not dish)
            or not candidates
        ):
            if not i.query and action == "add":
                return request_choice(turn, m, i, "Which dish would you like to add?")
            candidates = await discover(turn, m, i, rid)
            if not candidates:
                return
            dish = choose(candidates, term=i.query) if i.query else choose(candidates)
        if not dish:
            return offer_dishes(turn, m, i)
        if comparative and not await comparative_options(
            turn, m, i, cart, line, dish["dish_id"]
        ):
            return turn.ask(
                "That replacement no longer meets your requirements. Your cart is unchanged."
            )
        if not compatible(dish, p):
            raise ToolFailure("DIET_CONFLICT")
        if (
            p.spice
            and dish["spice"] != p.spice
            and not (
                action == "replace"
                and (i.milder or i.hotter)
                and turn.selected_proposed_dish
            )
        ):
            return turn.ask(
                "That dish doesn’t match your spice preference. Should I look for another?"
            )
        args.update(
            dish_id=dish["dish_id"],
            quantity=i.quantity or (1 if action == "add" else None),
        )
    elif action in ("set", "increase", "decrease"):
        if not i.quantity and action == "set":
            return request_choice(turn, m, i, "What quantity would you like?")
        q = i.quantity or 1
        if action != "set":
            q = line["quantity"] + (q if action == "increase" else -q)
        if q < 0:
            return turn.ask(
                "That’s more than the current quantity. How many should remain?"
            )
        if q == 0:
            action = "remove"
        else:
            args["quantity"] = q
    if action not in ("remove", "clear"):
        if any(not compatible(r, p) for r in rows if action != "replace" or r != line):
            return turn.ask(
                "An existing item conflicts with your preferences. Which item should we remove?"
            )
        if p.budget is not None:
            args["budget"] = str(p.budget)
    name = {
        "add": "add_to_cart",
        "replace": "replace_cart_item",
        "clear": "clear_cart",
        "remove": "remove_from_cart",
    }.get(action, "update_cart_item")
    try:
        updated = public(await turn.tools.call(name, **args))
    except ToolFailure as err:
        if err.code != "BUDGET_EXCEEDED" or name != "update_cart_item":
            raise
        m.resume = Intent(
            action="search",
            cheaper=True,
            target=line["item_id"],
            quantity=args["quantity"],
        )
        m.search_offer = True
        amount = err.details["amount_exceeded"]
        count = args["quantity"]
        requested = "Two portions" if count == 2 else f"{count} portions"
        remaining = (
            "one portion" if line["quantity"] == 1 else f"{line['quantity']} portions"
        )
        turn.ask(
            f"{requested} would exceed your budget by ₹{amount}. "
            f"Your cart still contains {remaining} of {line['dish_name']}. "
            "Reply 'Keep one' to continue or 'Find cheaper' for alternative options."
        )
        return
    if dish:
        m.selected = dish
    did = dish["dish_id"] if dish else line["dish_id"] if line else None
    m.last_item = next(
        (r["item_id"] for r in updated["items"] if r["dish_id"] == did), None
    )
    m.cart = turn.answer.cart = updated
    turn.say(
        "CART_UPDATED", summary(updated) if updated["items"] else "Your cart is empty."
    )


async def execute(turn, m, i):
    if i.action in ("search", "menu"):
        if await discover(turn, m, i):
            if turn.choosing_cuisine_dish:
                return offer_dishes(turn, m, Intent(action="add", language=i.language))
            recommend(turn, m)
    elif i.action == "cart":
        data = await cart_view(turn, m)
        turn.answer.cart = data
        turn.say("TEXT", summary(data) if data["items"] else "Your cart is empty.")
    elif i.action in ("history", "track", "cancel"):
        if i.action == "history" or not m.order and not m.orders:
            m.orders = public(
                (await turn.tools.call("get_order_history", page_size=5))["items"]
            )
        if i.action == "history":
            turn.answer.order_status = {"items": m.orders}
            turn.say(
                "ORDER_TRACKING",
                ", ".join(f"{o['reference']} · {o['status']}" for o in m.orders)
                or "No orders yet.",
            )
            return
        order = (
            choose(m.orders, i.ordinal) if i.ordinal else m.order or choose(m.orders)
        )
        if not order:
            return turn.ask("Which order from your history do you mean?")
        name = "cancel_order" if i.action == "cancel" else "track_order"
        m.order = public(await turn.tools.call(name, order_id=order["order_id"]))
        turn.answer.order_status = m.order
        turn.say(
            "ORDER_TRACKING", f"Order {m.order['reference']} · {m.order['status']}"
        )
    else:
        await change(turn, m, i)
