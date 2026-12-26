"""Turn-by-turn ordering. Only an explicit approval may enter place_order."""

import re
from uuid import UUID

from ..cart_rules import Limits, tighten
from .client import ToolFailure, Tools
from .language import Clarify, Intent, normalize, parse
from .llm import interpret, refine
from .state import Reply, Turn
from .suggestions import city_options, family, offer, recall, remember, restore, with_place


APPROVALS = {"yes", "yes please", "yes, please", "yes confirm", "yes place it", "haan", "haaan"}
DECLINES = {"no", "no thanks", "no thank you", "nope", "stop", "nah", "nahi", "never mind",
            "nevermind", "cancel", "don't order", "do not order", "cancel checkout"}
ERRORS = {
    "DIET_OR_ALLERGEN": "That conflicts with dietary or allergen restrictions.",
    "OVER_BUDGET": "The whole cart would exceed your budget.",
    "OVER_ETA": "The full order would arrive too late.",
    "CLOSED": "That restaurant is closed.",
    "SWITCH_REQUIRED": "Your cart already has food from a different restaurant.",
    "STALE_CART": "Your cart changed during this request.",
    "NOT_FOUND": "I couldn’t find that restaurant in your city. Try another restaurant or dish.",
    "CATALOGUE_ERROR": "I can’t check that menu right now. Check the restaurant and delivery location.",
    "EMPTY_CART": "Your cart is empty.",
    "TOO_LATE_TO_CANCEL": "Preparation has started, so the order can’t be cancelled.",
    "LOCATION_NEEDED": "Please add your delivery address and coordinates before checkout.",
    "UNKNOWN_ORDER": "I couldn’t find that order in this account.",
    "INVALID_SESSION": "Please sign in again.",
}


def lines(cart: dict) -> str:
    return ", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])


async def preview(turn: Turn, tools: Tools) -> Reply:
    quote = await tools.call("preview_order")
    turn.confirmation = UUID(quote.pop("confirmation_id"))
    turn.cart = {k: v for k, v in quote.items() if k not in ("expires_at", "city")}
    turn.context["preview"] = quote
    extra = " This total needs two approvals." if quote["requires_second_approval"] else ""
    message = (
        f"{lines(quote)} from {quote['restaurant_name']} for ₹{quote['total']:,}. "
        f"Delivery to {quote['city']} in about {quote['eta_minutes']} minutes.{extra} "
        "Would you like to place this order? Reply yes to confirm."
    )
    return turn.reply("preview", message, preview=quote)


async def approve(turn: Turn, tools: Tools) -> Reply:
    state = turn.previous.get("pending_question")
    quote = turn.previous.get("preview")
    if not turn.pending or not quote or state not in {"confirm_order", "confirm_again"}:
        raise Clarify("There’s no active checkout. What would you like to order or preview?")
    args = {"confirmation_id": str(turn.pending)}
    if state == "confirm_again":
        args["second_challenge_id"] = turn.previous["challenge"]
    result = await tools.call("place_order", **args)
    if result["status"] == "AWAITING_SECOND":
        turn.confirmation = turn.pending
        turn.context.update(challenge=result["second_challenge_id"], preview=quote)
        turn.cart = {k: v for k, v in quote.items() if k not in ("expires_at", "city")}
        return turn.reply(
            "confirm_again",
            f"{lines(quote)} totals ₹{quote['total']:,}, above ₹2,000. No order has been placed. "
            "Please confirm again. Should I place it? Reply yes.",
            preview=quote,
        )
    turn.context["order_id"] = result["order_id"]
    return turn.reply("order", f"Order placed for ₹{result['total']:,}. "
                      f"Estimated delivery in {result['eta_minutes']} minutes.", order=result)


def select_line(items: list[dict], target: str) -> dict:
    target = target.casefold()
    if target in {"it", "that", "this"}:
        target = ""
    if not target and len(items) == 1:
        return items[0]
    words = set(re.findall(r"[a-z0-9]+", target)) - {"a", "the", "my", "some"}
    matches = [i for i in items if i["dish_id"].lower() in words or (
        words and words.issubset(i["name"].lower().split())
    )]
    if len(matches) == 1:
        return matches[0]
    raise Clarify("Which dish in your cart should I change?")


def filters(plan: Intent, limits: Limits, available: int, quantity: int) -> dict:
    result = {**plan.filters, "exclude": limits.exclude, "max_price": max(0, available // quantity)}
    if plan.query:
        result["q"] = plan.query
    if limits.diet:
        result["diet"] = limits.diet
    if limits.max_eta:
        result["max_eta"] = limits.max_eta
    return result


async def edit(turn: Turn, tools: Tools, cart: dict, **change) -> Reply:
    turn.cart = await tools.call("add_to_cart", expected_version=cart["version"], **change)
    if not turn.cart["items"]:
        return turn.reply("cart", "Your cart is empty.")
    return await preview(turn, tools)


async def find_food(
    turn: Turn, tools: Tools, plan: Intent, cart: dict, inferred: tuple[str, ...] = (),
) -> Reply:
    saved = Limits.model_validate(cart["limits"])
    limits = tighten(saved, plan.limits)
    if plan.same_place and not cart["restaurant_id"]:
        raise Clarify("Your cart is empty. Which restaurant should I use?")
    old = None
    if plan.swap and cart["items"]:
        old = select_line(cart["items"], plan.target)
        if "max_spice" in plan.filters and not plan.browse:
            if not old["spice_level"]:
                raise Clarify("That dish is already at spice level zero. Which other dish should I try?")
            plan.filters["max_spice"] = old["spice_level"] - 1
    elif plan.target:
        raise Clarify("Your cart is empty. Which dish should I start with?")

    quantity = plan.quantity or (old["quantity"] if old else 1)
    cap = turn.budget
    if limits.under is not None:
        cap = min(cap, limits.under - 1)
    if limits.max_total is not None:
        cap = min(cap, limits.max_total)
    available = cap - cart["total"] + (old["subtotal"] if old else 0)
    args = filters(plan, limits, available, quantity)
    restaurant_id = cart["restaurant_id"]
    if plan.restaurant:
        if re.fullmatch(r"R\d{3}", plan.restaurant):
            specified = plan.restaurant
        else:
            hits = await tools.call("search_restaurants", q=plan.restaurant)
            exact = [x for x in hits["restaurants"] if x["name"].casefold() == plan.restaurant]
            if len(exact) != 1:
                raise Clarify("I couldn’t match that restaurant in your city. Which name or restaurant ID did you mean?")
            specified = exact[0]["restaurant_id"]
        if restaurant_id and restaurant_id != specified:
            raise Clarify("This cart is from another restaurant. Would you like to keep it or clear the cart?")
        restaurant_id = specified

    remember(turn, plan, limits, cart["version"], inferred)
    if not restaurant_id:
        hits = (await tools.call("search_restaurants", **args))["restaurants"]
        if not hits and inferred and plan.browse:
            args = {k: v for k, v in args.items() if k not in inferred}
            if "cuisine" in inferred:
                plan.filters.pop("cuisine", None)
            hits = (await tools.call("search_restaurants", **args))["restaurants"]
        if not hits:
            portions = "one portion" if quantity == 1 else f"{quantity} portions"
            raise Clarify(f"I couldn’t find {portions} that fit your profile and limits. Which alternative should I try?")
        if plan.browse:
            choices = await city_options(turn, tools, hits, args)
            return offer(turn, plan, choices, quantity, limits)
        restaurant_id = hits[0]["restaurant_id"]

    # Discover the restaurant's actual cuisine before applying a cuisine preference.
    # A mismatched cuisine filter would otherwise hide the whole restaurant.
    menu_args = {k: v for k, v in args.items() if k != "cuisine"}
    if cart["items"]:
        menu_args["max_price"] = max(0, cap // quantity)
    menu = await tools.call("get_menu", restaurant_id=restaurant_id, **menu_args)
    cuisine = args.get("cuisine")
    if "cuisine" in inferred and cuisine != menu["cuisine"]:
        plan.filters.pop("cuisine", None)
    if cuisine and cuisine != menu["cuisine"] and "cuisine" not in inferred:
        if not cart["items"] or plan.same_place or plan.restaurant or old:
            raise Clarify(f"{menu['name']} serves {menu['cuisine']} food. Which dish should I look for there?")
        args["max_price"] = max(0, cap // quantity)
        hits = (await tools.call("search_restaurants", **args))["restaurants"]
        if not hits and "q" in inferred:
            args.pop("q", None)
            hits = (await tools.call("search_restaurants", **args))["restaurants"]
        if not hits:
            raise Clarify(f"I found no {cuisine} matches within your limits. Your cart is unchanged. "
                          "Which other cuisine would you like?")
        turn.context["cart_cuisine"] = menu["cuisine"]
        choices = await city_options(turn, tools, hits, args)
        return offer(turn, plan, choices, quantity, limits, separate=True)

    if not menu["items"] and "q" in inferred:
        menu_args.pop("q", None)
        menu = await tools.call("get_menu", restaurant_id=restaurant_id, **menu_args)
    avoid = {family(i) for i in cart["items"]} if plan.other or plan.same_place else set()
    matches = [with_place(i, menu) for i in menu["items"] if family(i) not in avoid
               and (not old or i["dish_id"] != old["dish_id"])]
    items = [i for i in matches if i["price"] * quantity <= available]
    if not items and matches and not old:
        cheapest = min(i["price"] for i in matches) * quantity
        total = cap - available + cheapest
        can_swap = len(cart["items"]) == 1 and any(
            family(i) != family(cart["items"][0]) for i in matches
        )
        turn.context.update(can_swap=can_swap, question="budget")
        prompt = ("Would you like to see replacements?" if can_swap else
                  "Which item would you like to change?")
        return turn.reply("clarify", f"You have ₹{max(0, available):,} left at {menu['name']}. "
                          f"The cheapest matching addition costs ₹{cheapest:,}, bringing the total "
                          f"to ₹{total:,}. {prompt}", can_swap=can_swap)
    if not items:
        raise Clarify(f"No matching dish fits your limits at {menu['name']}. Which alternative should I try?")
    if plan.browse:
        return offer(turn, plan, items, quantity, limits, old=old)
    chosen = items[0]["dish_id"]
    if old:
        return await edit(turn, tools, cart, action="replace", dish_id=old["dish_id"],
                          replacement_id=chosen, quantity=quantity, limits=limits.model_dump())
    return await edit(turn, tools, cart, dish_id=chosen, quantity=quantity, limits=limits.model_dump())


async def respond(turn: Turn, tools: Tools, message: str, use_ai: bool) -> Reply:
    text = normalize(message)
    if text in APPROVALS and turn.previous.get("can_swap") and not turn.pending:
        message = text = "show swaps"
    elif text in APPROVALS:
        return await approve(turn, tools)
    if text in {"keep my cart", "keep cart", "keep the cart"}:
        turn.cart = await tools.call("view_cart")
        return turn.reply("cart", "I’ve kept your cart unchanged.")
    if text in DECLINES:
        return turn.reply("declined", "Checkout stopped. I’ve left your cart unchanged.")
    if re.match(r"^(?:yes|nope|haan)\b", text) or re.search(r"\b(?:don’t|don't|do not|not yet)\b", text):
        raise Clarify("I’ve paused checkout. What should I change before a new preview?")
    cancel = text in {"cancel order", "cancel my order", "cancel the order", "cancel it"}
    track = bool(re.search(r"\b(?:track|order status|where is my order|where's my order|order update)\b", text))
    if cancel or track:
        if cancel and turn.pending:
            return turn.reply("declined", "Checkout stopped. I haven’t cancelled any existing order.")
        if not turn.context.get("order_id"):
            raise Clarify("There’s no placed order in this conversation. Which order do you mean?")
        order = await tools.call("cancel_order" if cancel else "track_order",
                                 order_id=turn.context["order_id"])
        label = order["status"].replace("_", " ").lower()
        return turn.reply("order", f"Your order is {label}.", order=order)

    if text in {"preview", "checkout", "check out", "review order", "preview order",
                "place order", "place my order", "order now", "show preview"}:
        return await preview(turn, tools)
    if re.fullmatch(r"(?:show |view |what's in |what is in )?(?:my |the )?cart\??", text):
        turn.cart = await tools.call("view_cart")
        return turn.reply("cart", f"{lines(turn.cart)} · ₹{turn.cart['total']}" if turn.cart["items"]
                          else "Your cart is empty.")

    choices = turn.previous.get("choices", [])
    selection = re.fullmatch(r"(?:the |add |order |option )?(first|second|third|[123])(?: one)?", text)
    if choices and selection:
        idx = {"first": 1, "second": 2, "third": 3}.get(selection[1])
        index = (idx or int(selection[1])) - 1
        if index >= len(choices):
            raise Clarify("That option isn’t listed. Which dish should I search for?")
        cart = turn.cart = await tools.call("view_cart")
        if cart["version"] != turn.previous.get("version"):
            raise Clarify("Your cart changed since I showed those options. Shall I look again?")
        if turn.previous.get("separate_cart"):
            turn.context.update(turn.previous)
            return turn.reply("clarify", "I kept your cart. To choose from a different restaurant, "
                              "say “clear cart” first or keep your current items.", separate_cart=True)
        chosen = choices[index]["dish_id"]
        old = turn.previous.get("replace")
        return await edit(turn, tools, cart, action="replace" if old else "add", dish_id=old or chosen,
                          replacement_id=chosen if old else None, quantity=turn.previous["quantity"],
                          limits=turn.previous["limits"])

    plan = parse(message)
    setting = re.search(r"\b(?:make (?:it|that)|change (?:it|that) to|set (?:it )?to|quantity)\b", text)
    more = re.fullmatch(r"(?:add )?(?:\d+|one|two|three|four|five) more", text)
    removing = re.match(r"^(?:remove|delete|take out)\b", text)
    clear = text in {"clear cart", "clear the cart", "clear my cart", "empty my cart", "start over"}
    if (setting and not plan.swap) or removing or clear or more:
        cart = turn.cart = await tools.call("view_cart")
        if clear and turn.previous.get("separate_cart"):
            if cart["version"] != turn.previous.get("version"):
                raise Clarify("Your cart has changed. Would you like to review it first?")
            emptied = turn.cart = await tools.call("add_to_cart", action="clear", expected_version=cart["version"])
            resume = Intent("")
            restore(resume, turn.previous["search"])
            return await find_food(turn, tools, resume, emptied)
        if clear:
            return await edit(turn, tools, cart, action="clear")
        if not cart["items"]:
            raise Clarify("There’s nothing in your cart yet. Which dish would you like?")
        line = select_line(cart["items"], plan.query)
        if removing:
            return await edit(turn, tools, cart, action="remove", dish_id=line["dish_id"])
        if not plan.quantity:
            raise Clarify("How many portions would you like?")
        return await edit(turn, tools, cart, action="add" if more else "set", dish_id=line["dish_id"],
                          quantity=plan.quantity, limits=plan.limits.model_dump())

    cart = turn.cart = await tools.call("view_cart")
    continuation = recall(turn, plan, cart)
    if (plan.filters and not plan.swap and not plan.query
            and not re.search(r"\b(?:order|add|get me|give me)\b", text)):
        plan.browse = True
    asked = turn.previous.get("pending_question") == "preference"
    question = None
    inferred: tuple[str, ...] = ()
    # Exact edits, approvals and order management never reach an external model.
    if (use_ai and not continuation and not plan.same_place and not plan.swap
            and not plan.restaurant and not re.fullmatch(r"D[0-9]{4}", plan.query)):
        tools.emit("planning", {})
        plan.browse = True
        proposal = await interpret(message)
        if proposal is None:
            turn.planner = "fallback"
        elif proposal.intent != "local":
            turn.planner = "groq"
            # Only broaden if the user's own words give us a searchable preference.
            if plan.query or plan.filters or plan.limits.diet:
                hints = []
                if not plan.query and proposal.dish:
                    hints.append("q")
                if "cuisine" not in plan.filters and proposal.cuisine:
                    hints.append("cuisine")
                inferred = tuple(hints)
            question = refine(plan, proposal)

    # A follow-up may fill the missing preference even when Groq asks another question.
    browse_by_limit = plan.browse and any(
        value is not None for value in (plan.limits.under, plan.limits.max_total, plan.limits.max_eta)
    )
    if not (plan.query or plan.restaurant or plan.filters or plan.limits.diet or plan.swap
            or plan.same_place or plan.more or (cart["items"] and plan.other) or browse_by_limit):
        if not asked:
            turn.context.update(question="preference", limits=plan.limits.model_dump())
            remember(turn, plan, plan.limits, cart["version"], ())
            raise Clarify(question or "What would you prefer, a specific dish, a cuisine or something spicy?")
        plan.browse = True
    return await find_food(turn, tools, plan, cart, inferred)


async def run(turn: Turn, tools: Tools, message: str, *, use_ai: bool = False) -> Reply:
    try:
        reply = await respond(turn, tools, message, use_ai)
    except Clarify as exc:
        reply = turn.reply("clarify", str(exc))
    except ToolFailure as exc:
        detail = ERRORS.get(exc.code, "I couldn’t complete that request. Check your cart and request a fresh preview.")
        reply = turn.reply("blocked", detail)
    reply.trace = tools.trace
    return reply
