from collections import Counter
from datetime import datetime, timedelta, timezone

from app.agent.actions import filters, recommend
from app.agent.checkout import preview
from app.agent.policy import compatible
from app.agent.transport import public
from app.agent.weather import suggestions

IST = timezone(timedelta(hours=5, minutes=30))
REQUESTS = {
    "order my usual": "usual",
    "same as yesterday": "yesterday",
    "what did i order last time": "last",
    "recommend something based on my previous orders": "recommend",
    "find food for this time of day": "time",
    "food for today's weather": "weather",
    "suggest food based on the weather": "weather",
    "what should i eat in this weather": "weather",
    "mausam ke hisaab se kuch suggest karo": "weather",
    "aaj ke mausam mein kya khau": "weather",
}


def meal_queries(hour):
    if 5 <= hour < 11:
        return ("idli", "dosa")
    if 11 <= hour < 16:
        return ("thali", "rice")
    if 16 <= hour < 20:
        return ("chaat", "samosa")
    return ("biryani", "curry")


async def recall(turn, m, mode):
    args = filters(m.preferences)
    now = turn.arrived.astimezone(IST)
    if mode in ("time", "weather"):
        intro, queries = "", meal_queries(now.hour)
        if mode == "weather":
            intro, queries = await suggestions(turn)
            queries = (*queries, None)
            m.offset = 0
            m.selected = m.menu_id = None
            m.preferences.query = m.preferences.restaurant = None
        for query in queries:
            result = await turn.tools.call(
                "search_restaurants", query=query, limit=3, **args
            )
            m.results = [
                public(r["recommended_dish"])
                for r in result["items"]
                if compatible(r["recommended_dish"], m.preferences)
                and (
                    mode != "weather"
                    or not query
                    or query in r["recommended_dish"]["dish_name"].lower()
                )
            ]
            if m.results:
                if mode == "weather":
                    m.preferences.query = query
                recommend(turn, m)
                if intro:
                    if query is None:
                        intro += " Here are regular suggestions matching your filters."
                    turn.answer.message = intro + "\n" + turn.answer.message
                return
        if mode == "weather":
            return turn.say(
                "TEXT", intro + " No available dishes matched your filters."
            )
        return turn.say(
            "TEXT", "I couldn’t find an available match for this time of day."
        )
    rows = (await turn.tools.call("get_order_history", page_size=20))["items"]
    rows = [o for o in rows if o["status"] != "CANCELLED" and o["items"]]
    if mode == "yesterday":
        rows = [
            o
            for o in rows
            if datetime.fromisoformat(o["created_at"]).astimezone(IST).date()
            == now.date() - timedelta(days=1)
        ]
    if not rows:
        return turn.say("TEXT", "I couldn’t find a matching past order.")
    order = rows[0]
    if mode == "last":
        return turn.say(
            "TEXT",
            "Last time you ordered "
            + ", ".join(
                f"{i['quantity']} × {public(i['dish_name'])}" for i in order["items"]
            )
            + f" for ₹{order['total']}.",
        )
    popular = Counter(i["dish_id"] for o in rows for i in o["items"])
    if mode != "yesterday":
        order = max(rows, key=lambda o: sum(popular[i["dish_id"]] for i in o["items"]))
    if mode in {"usual", "yesterday"} and len(order["items"]) != 1:
        return turn.ask(
            "That order contained multiple dishes. Which dish would you like to order again?"
        )
    item = max(order["items"], key=lambda i: popular[i["dish_id"]])
    menu = await turn.tools.call(
        "get_menu",
        restaurant_id=order["restaurant"]["restaurant_id"],
        query=item["dish_name"],
        limit=20,
        **args,
    )
    dish = next(
        (
            d
            for d in menu["items"]
            if d["dish_id"] == item["dish_id"] and compatible(d, m.preferences)
        ),
        None,
    )
    if dish is None:
        return turn.say(
            "TEXT",
            "Your previous dish is unavailable or no longer matches your current preferences.",
        )
    m.results = [public(dish)]
    if mode == "recommend":
        totals = sorted(float(o["total"]) for o in rows)
        hours = Counter(
            datetime.fromisoformat(o["created_at"]).astimezone(IST).hour for o in rows
        )
        restaurants = Counter(o["restaurant"]["name"] for o in rows)
        m.results[0]["history_context"] = {
            "frequent_restaurant": public(restaurants.most_common(1)[0][0]),
            "observed_total_range": [totals[0], totals[-1]],
            "usual_order_hour_ist": hours.most_common(1)[0][0],
            "matched_current_cuisine": dish.get("cuisine"),
            "matched_current_spice": dish.get("spice"),
        }
        return recommend(turn, m)
    cart = await turn.tools.call("view_cart")
    if cart["items"]:
        return turn.ask(
            "Your cart already contains food. Would you like to review it before reordering?"
        )
    p = m.preferences
    await turn.tools.call(
        "add_to_cart",
        dish_id=dish["dish_id"],
        quantity=item["quantity"],
        expected_version=cart["version"],
        budget=str(p.budget) if p.budget is not None else None,
        max_eta_minutes=p.eta,
    )
    await preview(turn, m)
