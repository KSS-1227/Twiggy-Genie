from decimal import ROUND_DOWN, Decimal

from app.agent.checkout import summary
from app.agent.policy import choose, compatible
from app.agent.transport import ToolFailure, public
from app.agent.types import Intent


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


async def discover(turn, m, i, rid=None):
    p = m.preferences
    if i.more:
        rid = rid or m.menu_id
    args = filters(p)
    if i.faster:
        args["sort_by"] = "fastest"
    if i.cheaper:
        if not m.results:
            return turn.ask("Which dish should I compare prices with?")
        ceiling = min(Decimal(d["price"]) for d in m.results) - Decimal(".01")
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
            turn.say(
                "RECOMMENDATIONS",
                f"I found no eligible dishes within your {p.eta}-minute limit "
                "at your saved location. Your limit remains unchanged."
                if p.eta
                else "I found no matching dishes. Try a different cuisine or spice level.",
            )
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


async def change(turn, m, i):
    action = i.action
    p = m.preferences
    cart = m.cart
    if not cart and action != "add":
        cart = await cart_view(turn, m)
    rows = cart["items"] if cart else []
    line = None
    if action not in ("add", "clear"):
        term = i.target or (i.query if action != "replace" else None)
        if "previous" in turn.text or "last item" in turn.text:
            line = next((r for r in rows if r["item_id"] == m.last_item), None)
        else:
            line = choose(
                rows, None if action == "replace" and i.target else i.ordinal, term
            )
        if not line:
            turn.answer.cart = cart
            return request_choice(
                turn,
                m,
                i,
                "Which cart item do you mean?"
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
            dish = choose(candidates, term=i.query) or choose(candidates)
        if not dish:
            recommend(turn, m)
            return request_choice(turn, m, i, "Which listed dish should I use?")
        if not compatible(dish, p):
            raise ToolFailure("DIET_CONFLICT")
        if p.spice and dish["spice"] != p.spice:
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
            action="search", cheaper=bool(m.results), target=line["item_id"]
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
