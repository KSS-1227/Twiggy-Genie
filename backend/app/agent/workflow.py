import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from time import perf_counter
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from pydantic import ValidationError
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import actions, checkout, policy
from app.agent.memory import REQUESTS, recall
from app.agent.provider import ModelFailure, sanitize
from app.agent.transport import ToolFailure, Tools
from app.agent.types import Answer, Intent, Memory
from app.core.money import to_rupees
from app.models import Cart, Message, Profile, Restaurant
from app.schemas.cart import Constraints
from app.services.cart import cart_operation
from app.services.cart_rules import CartError
from app.services.delivery import clock


class State(TypedDict, total=False):
    memory: Memory
    intent: Intent
    route: str


async def cuisine_add(db, text):
    match = re.fullmatch(
        r"(?:please )?(?:add (.+?)|(.+?) add (?:kro|karo|kar do|kar de))(?: please)?",
        text,
    )
    if not match:
        return None
    term = re.sub(r" (?:dishes|food|khana|cuisine)$", "", match[1] or match[2])
    cuisines = (
        select(func.unnest(Restaurant.cuisines).label("name"))
        .where(Restaurant.retired_at.is_(None))
        .subquery()
    )
    name = await db.scalar(
        select(cuisines.c.name).where(func.lower(cuisines.c.name) == term).limit(1)
    )
    if name:
        return Intent(
            action="search", cuisine=name, language="hinglish" if match[2] else "en"
        )
    return None


def literal(text):
    budget = policy.explicit_budget(text)
    if budget is not None:
        return Intent(action="cart", budget=float(budget))
    command = policy.contextual_command(text)
    if command:
        return command
    if policy.delivery_followup(text) and policy.delivery_change(text) is not None:
        return Intent(action="search")
    if text == "show me faster options":
        return Intent(action="search", faster=True)
    if (
        policy.delivery_change(text) is not None
        and re.fullmatch(
            r"(?:(?:please )?(?:change|increase|set|remove|raise|extend) (?:my |the )?delivery [\w ]+|"
            r"i can wait [\w ]+|(?:within |under )?(?:\d+|an?|one) (?:min|hour|hr|ghant)[\w ]*)",
            text,
        )
        and " and " not in text
    ):
        return Intent(action="search")
    selection = re.fullmatch(r"add (?:the )?(first|second|third)(?: one)?", text)
    if selection:
        return Intent(
            action="add", ordinal=["first", "second", "third"].index(selection[1]) + 1
        )
    variants = {
        "peanuts bilkul nahi hona chahiye": Intent(
            action="search", allergens=["peanuts"], language="hinglish"
        ),
        "paneer ki jagah kuch kam spicy bata": Intent(
            action="search", milder=True, language="hinglish"
        ),
        "mera order kahan hai": Intent(action="track", language="hinglish"),
    }
    if text.rstrip("?") in variants:
        return variants[text.rstrip("?")]
    budget = re.fullmatch(r"(?:bhai )?kuch spicy veg manga de (\d+) ke andar", text)
    if budget:
        return Intent(
            action="search",
            diet="veg",
            spice="spicy",
            budget=float(budget[1]),
            language="hinglish",
        )
    match = re.fullmatch(
        r"(?:(?:yes|haan) (?:but )?)?(make it|add|remove) (one|two|three|four|five|\d+)( more)?",
        text,
    )
    if match:
        quantity = (
            int(match[2])
            if match[2].isdigit()
            else ["", "one", "two", "three", "four", "five"].index(match[2])
        )
        return Intent(
            action={
                "make it": "set",
                "add": "increase" if match[3] else "add",
                "remove": "decrease",
            }[match[1]],
            quantity=quantity,
        )
    simple = {
        "show my cart": "cart",
        "view cart": "cart",
        "checkout": "checkout",
        "proceed to checkout": "checkout",
        "clear cart": "clear",
        "clear my cart": "clear",
        "track my order": "track",
        "cancel my order": "cancel",
        "show my orders": "history",
        "show more": "search",
    }
    if text in simple:
        return Intent(action=simple[text], more=text == "show more")
    return None


class Turn:
    def __init__(self, request, row, user, bearer, key, payload, db, arrived):
        self.settings = request.app.state.settings
        self.model = request.app.state.intent_provider
        self.row, self.user, self.key, self.db = row, user, key, db
        self.uid = user.user_id
        self.arrived = arrived
        self.start = perf_counter()
        self.raw = sanitize(payload.message)
        self.text = policy.normalized(self.raw)
        self.answer = Answer(conversation_id=row.id, message="")
        self.tools = Tools(self.settings, bearer, key, self.answer)
        self.resuming = False
        self.choosing_cuisine_dish = False
        self.selected_proposed_dish = False
        self.accepting_resume = False
        self.edit = False
        self.recovery_offer = None

    def say(self, kind, message):
        self.answer.response_type = kind
        self.answer.message = message

    def ask(self, question):
        self.answer.clarification = question
        self.say("CLARIFICATION", question)

    async def load(self, state):
        memory = Memory.model_validate(self.row.state or {})
        with self.db.no_autoflush:
            active = (
                await self.db.execute(
                    select(
                        Cart.id,
                        Cart.version,
                        Cart.max_eta_minutes,
                        func.coalesce(
                            Cart.budget_paise, Profile.default_budget_paise
                        ).label("budget"),
                    )
                    .select_from(Profile)
                    .outerjoin(
                        Cart,
                        and_(Cart.user_id == Profile.user_id, Cart.status == "active"),
                    )
                    .where(Profile.user_id == self.user.user_id)
                )
            ).one_or_none()
        self.version = active.version if active and active.id else 0
        self.cart_id = str(active.id) if active and active.id else None
        self.active_budget = (
            to_rupees(active.budget) if active and active.budget is not None else None
        )
        self.active_eta = active.max_eta_minutes if active else None
        if memory.cart and (memory.cart.get("cart_id"), memory.cart.get("version")) != (
            self.cart_id,
            self.version,
        ):
            memory.cart = None
        if (
            memory.resume
            and (memory.resume.eta or memory.dish_choice or memory.source_choices)
            and (
                memory.proposal_version != self.version
                or memory.proposal_cart != self.cart_id
            )
        ):
            memory.resume = None
        # Earlier checkpoints stored accepted search proposals without a discriminator.
        if memory.resume and "search_offer" not in (self.row.state or {}):
            memory.search_offer = memory.resume.action == "search" and bool(
                memory.resume.eta or memory.resume.cheaper
            )
            memory.offer_expires = self.row.updated_at + timedelta(minutes=10)
        memory.preferences.eta = self.active_eta
        return {"memory": memory}

    async def understand(self, state):
        from app.api.events import emit

        emit("thinking_started", {})
        m = state["memory"]
        if m.resume and m.offer_expires and self.arrived >= m.offer_expires:
            m.resume = None
        if m.resume and (m.dish_choice or m.source_choices) and not m.pending:
            if self.text == "explore alternatives" and m.dish_choice and not m.results:
                return {
                    "route": "merge",
                    "intent": Intent(action="search", same_restaurant=True),
                }
            reply = {"pehla wala": "first", "pehli wali": "first"}.get(
                self.text, self.text
            )
            match = re.fullmatch(
                r"(?:the |option )?(first|second|third|one|two|three|[1-3])(?: one| dish| option)?",
                reply,
            )
            ordinal = None
            if match:
                ordinal = {
                    "first": 1,
                    "second": 2,
                    "third": 3,
                    "one": 1,
                    "two": 2,
                    "three": 3,
                }.get(match[1]) or int(match[1])
            elif (
                self.text in policy.SEARCH_ASSENT
                or (
                    m.resume.action == "replace"
                    and self.text in {"swap", "swap it", "replace it"}
                )
            ) and len(m.source_choices or m.results) == 1:
                ordinal = 1
            if self.text in {"keep original", "keep the original"}:
                m.resume = None
                m.dish_choice = False
                self.say("TEXT", "Okay, your cart is unchanged.")
                return {"route": "render", "memory": m}
            if ordinal and m.source_choices and ordinal <= len(m.source_choices):
                self.resuming = True
                return {
                    "route": "merge",
                    "intent": m.resume.model_copy(
                        update={
                            "target": m.source_choices[ordinal - 1],
                            "ordinal": None,
                        }
                    ),
                }
            if ordinal and m.dish_choice and ordinal <= len(m.results):
                self.resuming = True
                self.selected_proposed_dish = True
                return {
                    "route": "merge",
                    "intent": m.resume.model_copy(update={"ordinal": ordinal}),
                }
        assent = self.text in policy.SEARCH_ASSENT
        if not m.pending and m.resume:
            if (
                m.search_offer
                and m.resume == Intent(action="search")
                and (
                    assent
                    or self.text
                    in {"show similar dishes", "show similar", "search another dish"}
                )
            ):
                m.preferences.query = None
                if self.text == "search another dish":
                    m.resume = None
                    m.search_offer = False
                    self.ask("Which dish would you like me to find?")
                    return {"route": "render", "memory": m}
                return {"route": "merge", "intent": m.resume}
            if (
                m.search_offer
                and m.resume.action == "search"
                and (m.resume.target or m.intent in {"set", "increase"})
                and policy.keep_one(self.text)
            ):
                self.recovery_offer = m.resume
                return {"route": "merge", "intent": Intent(action="cart", quantity=1)}
            if (
                m.search_offer
                and m.resume.action == "search"
                and m.resume.eta is None
                and self.text == "find cheaper"
            ):
                return {"route": "merge", "intent": m.resume}
            if assent and m.resume.action == "checkout":
                self.resuming = True
                return {"route": "merge", "intent": m.resume}
        if assent or self.text in policy.APPROVE:
            if (
                assent
                and not m.pending
                and m.resume
                and m.resume.action == "search"
                and m.search_offer
            ):
                self.accepting_resume = True
                return {"route": "merge", "intent": m.resume}
            if self.text in policy.APPROVE and not m.resume:
                return {"route": "approval"}
            if m.resume:
                self.ask(m.clarification or "Which item do you mean?")
            elif m.pending:
                self.ask(
                    "Please review the order preview and explicitly confirm the order to proceed."
                )
            else:
                self.ask("What would you like me to find?")
            return {"route": "render", "memory": m}
        if self.text in policy.DENY:
            checkout.invalidate(m, "CANCELLED")
            m.resume = None
            self.say("TEXT", "Okay, I won’t proceed.")
            return {"route": "render", "memory": m}
        if m.search_offer:
            # A new request supersedes the preceding yes/no question, including
            # when this turn needs clarification or the provider is unavailable.
            m.resume = None
            m.search_offer = False
            m.offer_expires = None
        self.edit = bool(m.pending)
        checkout.invalidate(m)
        try:
            i = (
                Intent(action="search")
                if self.text.rstrip("?") in REQUESTS
                else literal(self.text)
            )
            if i is None:
                i = await cuisine_add(self.db, self.text)
                self.choosing_cuisine_dish = i is not None
            if i is None:
                i = await self.model(self.settings, self.raw, m, self.answer.usage)
            i = policy.parse_literals(self.text, Intent.model_validate(i))
            # A dish request without a cart command is discovery, even for groups.
            if i.action == "add" and not policy.permitted("add", self.text) and i.query:
                i = i.model_copy(update={"action": "search"})
            if re.fullmatch(
                r"(?:something|anything)(?: (?:nice|good|tasty|delicious))?", self.text
            ):
                self.ask("What kind of food are you in the mood for?")
                return {"route": "render", "memory": m}
            return {"route": "merge", "intent": i, "memory": m}
        except ModelFailure as exc:
            m.resume = None
            self.say("ERROR", str(exc))
            return {"route": "render", "memory": m}
        except (ValidationError, ValueError):
            m.resume = None
            self.say("ERROR", "I couldn’t interpret that safely. Please try again.")
            return {"route": "render", "memory": m}

    def merge(self, state):
        m, i = state["memory"], state["intent"]
        if (
            m.resume
            and (i.action == "reply" or i.ordinal and i.action in {"search", "chat"})
            and (i.ordinal or i.query or i.quantity)
        ):
            previous = m.resume
            i = previous.model_copy(
                update={
                    "ordinal": i.ordinal,
                    "query": i.query or previous.query,
                    "quantity": i.quantity or previous.quantity,
                }
            )
            self.resuming = True
        m.resume = None
        m.search_offer = False
        m.offer_expires = None
        m.dish_choice = False
        m.source_choices = []
        m.intent, m.language = i.action, i.language
        try:
            prior_eta = m.preferences.eta
            m.preferences = policy.merge(m.preferences, i, self.text)
            if (
                self.accepting_resume
                and i.action == "search"
                and i.eta is not None
                and i.eta > (prior_eta or 0)
            ):
                m.preferences.eta = i.eta
        except ValueError:
            self.ask("What positive budget should I use?")
        return {"memory": m, "intent": i}

    async def resolve(self, state):
        m, i = state["memory"], state["intent"]
        if self.answer.message:
            return {"route": "render"}
        changes = {}
        if m.preferences.eta != self.active_eta:
            changes["max_eta_minutes"] = m.preferences.eta
        if m.preferences.budget is not None:
            if (
                self.active_budget is not None
                and m.preferences.budget > self.active_budget
            ):
                if (
                    i.budget is not None
                    and policy.explicit_budget(self.text) == m.preferences.budget
                ):
                    changes["authorize_budget_change"] = True
                else:
                    m.preferences.budget = self.active_budget
            if (
                changes or i.budget is not None
            ) and m.preferences.budget != self.active_budget:
                changes["budget"] = m.preferences.budget
        if changes:
            try:
                # Commit before search or MCP mutations, which use separate connections.
                async with AsyncSession(
                    self.db.bind, expire_on_commit=False
                ) as session:
                    view = await cart_operation(
                        session,
                        self.user,
                        self.settings,
                        clock(),
                        "update_constraints",
                        Constraints(
                            expected_version=self.version,
                            **changes,
                        ),
                        expected_cart_id=self.cart_id,
                    )
                m.cart = view.model_dump(mode="json")
                self.version, self.cart_id = view.version, str(view.cart_id)
                self.active_eta = view.max_eta_minutes
                self.active_budget = view.active_budget
            except CartError as err:
                m.preferences.eta = self.active_eta
                m.preferences.budget = self.active_budget
                self.failure(ToolFailure(err.code, err.details))
                return {"route": "render", "memory": m}
        if i.ordinal and i.action == "add" and i.ordinal > len(m.results):
            self.ask("Which dish should I look up?")
        elif i.action == "reply":
            self.ask("Which dish or cart item do you mean?")
        elif i.action == "reject":
            checkout.invalidate(m, "CANCELLED")
            self.say("TEXT", "I won’t place an order.")
        elif i.action == "chat":
            self.say(
                "TEXT",
                "Namaste! Kya khana chahenge?"
                if i.language == "hinglish"
                else "I can find food, manage your cart or track an order.",
            )
        elif re.search(
            r"\b(?:veg|vegetarian)\b.*\b(?:chicken|mutton|beef)\b", self.text
        ):
            self.ask("Would you like a vegetarian alternative?")
        return {"route": "render" if self.answer.message else "plan", "memory": m}

    def plan(self, state):
        i = state["intent"]
        if not self.resuming and not policy.permitted(i.action, self.text):
            self.ask("What would you like me to do with your cart or order?")
            return {"route": "render"}
        return {"route": "approval" if i.action == "checkout" else "execute"}

    async def run_tools(self, state, approval=False):
        m = state["memory"]
        try:
            async with self.tools.stack:
                try:
                    if approval:
                        if self.text in policy.APPROVE and not self.resuming:
                            await checkout.approve(self, m)
                        else:
                            await checkout.preview(self, m)
                    else:
                        i = state["intent"]
                        mode = REQUESTS.get(self.text.rstrip("?"))
                        if self.recovery_offer:
                            await actions.keep_cart_portion(
                                self, m, self.recovery_offer.target
                            )
                        elif mode:
                            await recall(self, m, mode)
                        else:
                            await actions.execute(self, m, i)
                        if (
                            i.language == "hinglish"
                            and self.answer.response_type == "CART_UPDATED"
                        ):
                            self.answer.message = "Theek hai. " + self.answer.message
                        if (
                            self.edit
                            and self.answer.response_type == "CART_UPDATED"
                            and m.cart["items"]
                        ):
                            await checkout.preview(self, m)
                except ToolFailure as err:
                    if err.code == "CART_VERSION_CONFLICT":
                        self.answer.cart = await actions.cart_view(self, m)
                    if err.code in {"ETA_EXCEEDED", "BUDGET_EXCEEDED"}:
                        m.search_offer = True
                    if err.code == "BUDGET_EXCEEDED":
                        # Don't auto-set resume to search - let user choose to increase budget
                        pass
                    if err.code == "ETA_EXCEEDED":
                        limit = err.details.get("eta_limit_minutes")
                        m.resume = (
                            Intent(action="search", eta=limit)
                            if isinstance(limit, int) and limit > 0
                            else None
                        )
                    self.failure(err)
        except Exception:  # noqa: BLE001
            if not self.answer.message:
                self.failure(ToolFailure("MCP_FAILURE"))
        return {"memory": m}

    async def approval(self, state):
        return await self.run_tools(state, True)

    def failure(self, err):
        if err.code == "BUDGET_EXCEEDED":
            over = err.details.get("amount_exceeded")
            proposed = err.details.get("proposed_total")
            required = (
                Decimal(proposed)
                if proposed
                else (Decimal(over) if over else Decimal("0"))
            )
            self.ask(
                f"That would exceed your budget by ₹{over}. "
                f"Reply 'Keep one', 'Find cheaper', or 'Increase budget to ₹{int(required.to_integral_value())}'."
            )
            return
        if err.code == "ETA_EXCEEDED":
            estimated = err.details.get("estimated_delivery_minutes")
            limit = err.details.get("eta_limit_minutes")
            if isinstance(estimated, int) and isinstance(limit, int):
                if limit < 1:
                    self.ask(
                        f"The estimated delivery time is {estimated} minutes, but "
                        "your delivery deadline has passed. Set a later deadline "
                        "before I search for options."
                    )
                    return
                self.ask(
                    f"Using your saved delivery location, estimated delivery is "
                    f"{estimated} minutes, over your {limit}-minute limit. "
                    "Would you like me to search for an eligible faster option?"
                )
                return
        if err.code == "ETA_UNKNOWN":
            self.ask(
                "I can’t calculate delivery time from your saved location. "
                "Please confirm or update your delivery location, then I can check again."
            )
            return
        messages = {
            "ALLERGEN_CONFLICT": "That dish conflicts with an excluded allergen. Try another matching dish.",
            "DIET_CONFLICT": "That item conflicts with your dietary requirements. Try another match.",
            "RESTAURANT_CLOSED": "That restaurant is closed. Try another open restaurant.",
            "CART_VERSION_CONFLICT": "Your cart changed. Review the refreshed cart before trying again.",
            "TOOL_LIMIT": "I reached the action limit. Please check your cart before continuing.",
            "EMPTY_CART": "Add a dish before checkout.",
            "ETA_EXCEEDED": "This would miss your delivery time limit. I can look for an eligible faster option.",
            "ETA_UNKNOWN": "I can’t calculate delivery time from your saved location. Please confirm or update your delivery location before checkout.",
            "DELIVERY_ADDRESS_REQUIRED": "Add a default delivery address in your account settings before checkout. Your cart is unchanged.",
            "DELIVERY_LOCATION_REQUIRED": "Add delivery coordinates to a saved address in your account settings so I can estimate delivery. Your cart is unchanged.",
            "CHECKOUT_VALIDATION_FAILED": "I can’t verify checkout yet. Review your profile and cart eligibility, then request a new preview. Your cart is unchanged.",
            "BUDGET_AUTHORIZATION_REQUIRED": "Your saved budget is lower. Choose a cheaper option.",
            "ORDER_NOT_CANCELLABLE": "This order can no longer be cancelled.",
        }
        self.say(
            "ERROR",
            messages.get(
                err.code,
                "I couldn’t verify that action. Check your cart or orders before retrying.",
            ),
        )

    def validate(self, state):
        if not self.answer.message:
            self.failure(ToolFailure("INVALID_RESULT"))
        return {"memory": state["memory"]}

    def render(self, state):
        m = state["memory"]
        if m.resume and m.offer_expires is None:
            m.offer_expires = datetime.now(UTC) + timedelta(minutes=10)
        if m.resume and (m.resume.eta or m.dish_choice or m.source_choices):
            m.proposal_cart, m.proposal_version = self.cart_id, self.version
        m.clarification = self.answer.clarification
        self.answer.pending_action = m.phase if m.pending else None
        for entry in self.answer.tool_trace:
            if entry["success"]:
                m.last_results[entry["tool"]] = entry["result"]
        return {"memory": m}

    async def persist(self, state):
        self.row.state = state["memory"].model_dump(mode="json")
        self.row.updated_at = datetime.now(UTC)
        await self.db.flush()
        self.answer.usage.latency_ms = round((perf_counter() - self.start) * 1000, 2)
        self.db.add_all(
            [
                Message(
                    conversation_id=self.row.id,
                    role="user",
                    content=self.raw,
                    created_at=self.arrived,
                ),
                Message(
                    conversation_id=self.row.id,
                    role="assistant",
                    content=self.answer.message,
                    created_at=self.row.updated_at,
                    tool_metadata={
                        "key": self.key,
                        "answer": self.answer.model_dump(mode="json"),
                    },
                ),
            ]
        )
        await self.db.flush()
        return {"route": "done"}

    async def run(self):
        graph = StateGraph(State)
        for name in (
            "load",
            "understand",
            "merge",
            "resolve",
            "plan",
            "approval",
            "validate",
            "render",
            "persist",
        ):
            graph.add_node(name, getattr(self, name))
        graph.add_node("execute", self.run_tools)
        graph.add_edge(START, "load")
        graph.add_edge("load", "understand")
        graph.add_edge("merge", "resolve")
        for name in ("understand", "resolve", "plan"):
            graph.add_conditional_edges(name, lambda state: state["route"])
        for name in ("execute", "approval"):
            graph.add_edge(name, "validate")
        graph.add_edge("validate", "render")
        graph.add_edge("render", "persist")
        graph.add_edge("persist", END)
        if self.settings.agent_iteration_limit < 10:
            self.say("ERROR", "The configured workflow limit is too low.")
            await self.persist(await self.load({}))
        else:
            with tracing_context(enabled=False):
                await graph.compile().ainvoke(
                    {"route": "load"},
                    {"recursion_limit": self.settings.agent_iteration_limit},
                )
        return self.answer
