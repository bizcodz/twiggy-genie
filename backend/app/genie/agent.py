"""Turn-by-turn ordering. Only an explicit approval may enter place_order."""

import re
from uuid import UUID

from ..cart_rules import Limits, tighten
from .advice import comparison, ranked_reply, recommend, value_comparison
from .client import ToolFailure, Tools
from .dialogue import DIETS, MEAT, conflict, keep_browse, reference
from .hinglish import HINDI_ERRORS, hinglish, localized_question
from .language import Clarify, Intent, description_hint, normalize, parse
from .llm import LOG, food_context, interpret, opening, planning_mode, refine
from .state import Reply, Turn, wants_usual
from .suggestions import city_options, family, new_search, offer, recall, remember, restore, with_place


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
    if turn.context.get("hinglish"):
        message = (f"{quote['restaurant_name']} se {lines(quote)} ka total ₹{quote['total']:,} hai. "
                   f"{quote['city']} mein lagbhag {quote['eta_minutes']} min lagenge. "
                   + ("Do baar confirm karna hoga. " if extra else "")
                   + "Order place karun? Confirm karne ke liye haan bolo.")
    return turn.reply("preview", message, preview=quote)


async def approve(turn: Turn, tools: Tools) -> Reply:
    state = turn.previous.get("pending_question")
    quote = turn.previous.get("preview")
    hindi = turn.context.get("hinglish")
    if not turn.pending or not quote or state not in {"confirm_order", "confirm_again"}:
        raise Clarify("Abhi koi order review ke liye nahi hai. Kya mangwana hai?" if hindi else
                      "There’s no active checkout. What would you like to order or preview?")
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
            (f"{lines(quote)} ka total ₹{quote['total']:,} hai, jo ₹2,000 se zyada hai. "
             "Abhi order place nahi hua. Pakka karun? Dobara haan bolo." if hindi else
             f"{lines(quote)} totals ₹{quote['total']:,}, above ₹2,000. No order has been placed. "
             "Please confirm again. Should I place it? Reply yes."),
            preview=quote,
        )
    turn.context["order_id"] = result["order_id"]
    if hindi:
        return turn.reply("order", f"₹{result['total']:,} ka order place ho gaya. "
                          f"Kareeb {result['eta_minutes']} min lagenge.", order=result)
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
        result.update(q=plan.query, dish_only=True)
    if plan.priority in {"price", "rating"}:
        result["sort_by"] = plan.priority
    if limits.diet:
        result["diet"] = limits.diet
    if limits.max_eta:
        result["max_eta"] = limits.max_eta
    return result


def budget_cap(turn: Turn, limits: Limits) -> int:
    cap = turn.budget
    if limits.under is not None:
        cap = min(cap, limits.under - 1)
    if limits.max_total is not None:
        cap = min(cap, limits.max_total)
    return max(0, cap)


async def edit(turn: Turn, tools: Tools, cart: dict, **change) -> Reply:
    turn.cart = await tools.call("add_to_cart", expected_version=cart["version"], **change)
    if not turn.cart["items"]:
        return turn.reply("cart", "Your cart is empty.")
    return await preview(turn, tools)


async def alternatives(turn: Turn, tools: Tools, plan: Intent, restaurant_id: str | None,
                       args: dict, quantity: int, limits: Limits) -> Reply:
    """Compare one eligible result per requested dish, preserving the cart's restaurant."""
    choices = []
    missing = []
    for dish in (plan.query, plan.alternative):
        params = {**args, "q": dish, "dish_only": True}
        if restaurant_id:
            menu = await tools.call("get_menu", restaurant_id=restaurant_id, **params)
            matches = [with_place(item, menu) for item in menu["items"]]
        else:
            results = await tools.call("search_restaurants", **params)
            matches = [with_place(hit["best_match"], hit) for hit in results["restaurants"]]
        if matches:
            choices.append(matches[0])
        else:
            missing.append(dish)
    hindi = turn.context.get("hinglish")
    if not choices:
        turn.context["question"] = "no_match"
        raise Clarify("Dono mein se koi match nahi mila. Kuch aur dekhein?" if hindi else
                      "Neither option fits your current limits. Should I look for another dish?")
    if missing:
        absent = missing[0].capitalize()
        profile = DIETS.get(turn.profile_diet)
        if profile and MEAT.search(missing[0]):
            plan.opener = (f"Profile {profile} hai, toh {absent} nahi dikha sakta. {{pick}} {{price}} ka hai."
                           if hindi else f"Your {profile} diet rules out {absent.lower()}. "
                           "I found {pick} for {price}.")
        else:
            plan.opener = (f"{absent} nahi mila. {{pick}} {{price}} ka hai." if hindi else
                           f"{absent} doesn’t fit your current filters. I found {{pick}} for {{price}}.")
    else:
        a, b = choices
        plan.opener = (f"{a['name']} ₹{a['price']} ka hai aur {b['name']} ₹{b['price']} ka. Kaunsa loge?"
                       if hindi else f"{a['name']} is ₹{a['price']} and {b['name']} is ₹{b['price']}. "
                       "Which sounds better?")
    return offer(turn, plan, choices, quantity, limits)


async def find_food(
    turn: Turn, tools: Tools, plan: Intent, cart: dict, inferred: tuple[str, ...] = (),
) -> Reply:
    saved = Limits.model_validate(cart["limits"])
    limits = tighten(saved, plan.limits)
    if plan.same_place and not cart["restaurant_id"]:
        raise Clarify("Cart khaali hai. Kaunse restaurant se lena hai?" if turn.context.get("hinglish") else
                      "Your cart is empty. Which restaurant should I use?")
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
    cap = budget_cap(turn, limits)
    available = cap - cart["total"] + (old["subtotal"] if old else 0)
    args = filters(plan, limits, available, quantity)
    if plan.min_total is not None:
        remaining = plan.min_total - (cap - available)
        args["min_price"] = max(0, (remaining + quantity - 1) // quantity)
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
    if "q" not in inferred and (refusal := conflict(turn, plan, limits)):
        return refusal
    if plan.alternative:
        return await alternatives(turn, tools, plan, restaurant_id, args, quantity, limits)
    if not restaurant_id:
        hits = (await tools.call("search_restaurants", **args))["restaurants"]
        if not hits and inferred and plan.browse:
            args = {k: v for k, v in args.items() if k not in inferred}
            if "cuisine" in inferred:
                plan.filters.pop("cuisine", None)
            if "q" in inferred:
                plan.query = ""
            plan.opener = ""
            hits = (await tools.call("search_restaurants", **args))["restaurants"]
        if not hits:
            turn.context["question"] = "no_match"
            target = plan.query or plan.filters.get("cuisine") or (
                "non-veg food" if plan.filters.get("dish_type") == "nonveg" else "food"
            )
            count = f"{quantity} portions of " if quantity > 1 else ""
            window = f" in {limits.max_eta} minutes" if limits.max_eta else ""
            if plan.min_total is not None:
                turn.context["question"] = "price_range"
                price_range = f"₹{plan.min_total:,}–₹{cap:,}"
                if plan.min_total > cap:
                    raise Clarify(f"Budget ₹{cap:,} hai. Iske andar kaunsi range chahiye?" if turn.context.get("hinglish")
                                  else f"Your limit is ₹{cap:,}. What range within it should I use?")
                spicy = "spicy " if "min_spice" in plan.filters else ""
                raise Clarify(f"{price_range} mein {spicy}{target} nahi mila. Budget range badalni hai?"
                              if turn.context.get("hinglish") else
                              f"I couldn’t match {spicy}{target} at {price_range}{window}. "
                              "What price range would you like to try?")
            if turn.context.get("hinglish"):
                raise Clarify(f"₹{cap:,} ke budget mein {target} ka match nahi mila. Koi aur dish dikhaun?")
            raise Clarify(f"I couldn’t find {count}{target}{window} within ₹{cap:,} and your dietary limits. "
                          "Shall I look for something else within those limits?")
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
    if not items and matches and not old and cart["items"]:
        cheapest = min(i["price"] for i in matches) * quantity
        total = cap - available + cheapest
        can_swap = len(cart["items"]) == 1 and any(
            family(i) != family(cart["items"][0]) for i in matches
        )
        turn.context.update(can_swap=can_swap, question="budget")
        prompt = ("Would you like to see replacements?" if can_swap else
                  "Which item would you like to change?")
        if turn.context.get("hinglish"):
            question = "Replacement dekhna hai?" if can_swap else "Kaunsi dish badalni hai?"
            return turn.reply("clarify", f"{menu['name']} mein ₹{max(0, available):,} bache hain. "
                              f"Sabse sasti matching dish ₹{cheapest:,} ki hai, total ₹{total:,} ho jayega. "
                              + question, can_swap=can_swap)
        return turn.reply("clarify", f"You have ₹{max(0, available):,} left at {menu['name']}. "
                          f"The cheapest matching addition costs ₹{cheapest:,}, bringing the total "
                          f"to ₹{total:,}. {prompt}", can_swap=can_swap)
    if not items:
        if cart["items"] and not old:
            remaining = max(0, available)
            hindi = turn.context.get("hinglish")
            if turn.previous.get("question") == "other_dishes" and not plan.filters and not plan.query:
                raise Clarify(f"{menu['name']} mein ₹{remaining} tak koi aur dish nahi mili. Cart dekhna hai?"
                              if hindi else f"No other dish at {menu['name']} fits the ₹{remaining} left. "
                              "Would you like to review your cart?")
            turn.context["question"] = "other_dishes"
            target = plan.query or ("spicy" if "min_spice" in plan.filters else "matching")
            raise Clarify(f"{menu['name']} mein ₹{remaining} tak koi {target} dish nahi mili. "
                          "Yahin se kuch aur dikhaun?" if hindi else
                          f"I couldn’t find a {target} addition at {menu['name']} within the ₹{remaining} left. "
                          "Should I check other dishes there?")
        raise Clarify(f"{menu['name']} mein aisi dish nahi mili. Kuch aur dikhaun?"
                      if turn.context.get("hinglish") else
                      f"No matching dish fits your limits at {menu['name']}. Which alternative should I try?")
    if plan.browse:
        return offer(turn, plan, items, quantity, limits, old=old)
    chosen = items[0]["dish_id"]
    if old:
        return await edit(turn, tools, cart, action="replace", dish_id=old["dish_id"],
                          replacement_id=chosen, quantity=quantity, limits=limits.model_dump())
    return await edit(turn, tools, cart, dish_id=chosen, quantity=quantity, limits=limits.model_dump())


async def handle_command(turn: Turn, tools: Tools, message: str, use_ai: bool) -> Reply | None:
    text = normalize(message)
    hindi = hinglish(message)
    turn.context.update(hinglish=hindi, ai_context=use_ai)
    if reply := reference(turn, text):
        return reply
    if wants_usual(message):
        if not turn.usual:
            raise Clarify("Abhi koi delivered order nahi mila. Kya khana chahoge?" if hindi else
                          "I don’t have a delivered order to go on yet. What do you feel like eating?")
        rid, did = turn.usual
        cart = turn.cart = await tools.call("view_cart")
        if cart["restaurant_id"] and cart["restaurant_id"] != rid:
            raise Clarify("Your last delivery was from another restaurant. Would you like to keep your cart?")
        repeat = Intent(text, restaurant=rid, query=did, browse=True)
        repeat.opener = ("Pichli delivery se ek dish dobara check ki." if hindi else
                         "Here’s one dish from your last delivery, checked at today’s price.")
        return await find_food(turn, tools, repeat, cart)
    if (text in APPROVALS and not turn.pending
            and turn.previous.get("question") in {"other_dishes", "diet_conflict", "no_match"}):
        return await search(turn, tools, message, parse("anything"), False)
    if text in APPROVALS and not turn.pending and turn.previous.get("question") == "healthy_menu":
        cart = turn.cart = await tools.call("view_cart")
        if turn.previous["version"] != cart["version"]:
            raise Clarify("Your cart changed. Shall I look again?")
        healthy = Intent(text, filters={"cuisine": "Healthy"}, browse=True,
                         limits=Limits.model_validate(turn.previous["limits"]))
        return await find_food(turn, tools, healthy, cart)
    if text in APPROVALS and turn.previous.get("can_swap") and not turn.pending:
        return await search(turn, tools, "show swaps", parse("show swaps"), False)
    elif text in APPROVALS:
        if turn.previous.get("choices") and not turn.pending:
            keep_browse(turn)
            raise Clarify("Kaunsi dish add karun? Pehla, doosra ya dish ka naam bolo." if hindi else
                          "Which option should I add for review? Say its number or “add your pick”.")
        return await approve(turn, tools)
    if text in {"keep my cart", "keep cart", "keep the cart", "cart rehne do"}:
        turn.cart = await tools.call("view_cart")
        return turn.reply("cart", "Cart waise hi hai." if hindi else "I’ve kept your cart unchanged.")
    if text in DECLINES or text in {"nahin", "nahi chahiye", "रुको", "rehne do"}:
        return turn.reply("declined", "Theek hai, cart waise hi rakha hai." if hindi else
                          "Checkout stopped. I’ve left your cart unchanged.")
    if re.match(r"^(?:yes|nope|haan)\b", text) or re.search(r"\b(?:don’t|don't|do not|not yet)\b", text):
        raise Clarify("Order rok diya hai. Naye preview se pehle kya badalna hai?" if hindi else
                      "I’ve paused checkout. What should I change before a new preview?")
    if text.rstrip("?") in {"help", "what can you do", "who are you", "how does this work"}:
        return turn.reply("chat", "I can find food near you, compare dishes and help with an order. "
                          "Try “a quick dinner under ₹350” or “my usual”. I’ll ask before checkout.")
    if text in {"hello", "hi", "hey", "hi genie", "hey genie", "namaste", "hello genie"}:
        turn.context["question"] = "greeting"
        turn.context["limits"] = turn.previous.get("limits", {})
        return turn.reply("clarify", "Namaste! Aaj kya khane ka mann hai?" if hindi else
                          "Hey! What are you craving today? I can also pick something for you.")
    if text in {"thanks", "thank you", "shukriya", "thank you genie"}:
        return turn.reply("chat", "Koi baat nahi!" if hindi else "You’re welcome!")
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
    return None


async def select_option(turn: Turn, tools: Tools, text: str) -> Reply | None:
    choices = turn.previous.get("choices", [])
    pick = turn.previous.get("pick", 0)
    if text in {"add that", "add that one", "add it", "add your pick", "i'll take it",
                "i'll have that", "add this", "isko add karo", "wahi add karo"}:
        text = str(pick + 1)
    hindi_pick = re.fullmatch(r"(pehla|pahla|dusra|doosra|teesra)(?: wa?ala)?(?: (?:add karo|de do|kar do))?", text)
    if hindi_pick:
        text = {"pehla": "1", "pahla": "1", "dusra": "2", "doosra": "2", "teesra": "3"}[hindi_pick[1]]
    selection = re.fullmatch(r"(?:(?:the|add|order|option|choose|i'll take|go with) )*(first|second|third|[123])(?: one)?(?: please)?", text)
    if selection:
        idx = {"first": 1, "second": 2, "third": 3}.get(selection[1])
        index = (idx or int(selection[1])) - 1
        if index >= len(choices):
            raise Clarify("That option isn’t listed. Which dish should I search for?")
        cart = turn.cart = await tools.call("view_cart")
        if cart["version"] != turn.previous.get("version"):
            raise Clarify("Your cart changed since I showed those options. Shall I look again?")
        if turn.previous.get("separate_cart"):
            keep_browse(turn)
            if turn.context.get("hinglish"):
                return turn.reply("clarify", "Doosre restaurant se lene ke liye pehle cart khaali karna hoga. "
                                  "Abhi cart waise hi hai.", separate_cart=True)
            return turn.reply("clarify", "I kept your cart. To choose from a different restaurant, "
                              "say “clear cart” first or keep your current items.", separate_cart=True)
        chosen = choices[index]["dish_id"]
        old = turn.previous.get("replace")
        return await edit(turn, tools, cart, action="replace" if old else "add", dish_id=old or chosen,
                          replacement_id=chosen if old else None, quantity=turn.previous["quantity"],
                          limits=turn.previous["limits"])
    return None


async def follow_up(turn: Turn, tools: Tools, message: str, plan: Intent, use_ai: bool) -> Reply | None:
    choices = turn.previous.get("choices", [])
    pick = turn.previous.get("pick", 0)
    text, hindi = plan.text, turn.context.get("hinglish")
    if re.search(r"\b(?:oil|oily|fried in|deep fried|tel|tala hua)\b", text):
        cart = turn.cart = await tools.call("view_cart")
        prior = turn.previous.get("limits", {})
        limits = tighten(Limits.model_validate(prior), plan.limits)
        turn.context.update(question="healthy_menu", limits=limits.model_dump(), version=cart["version"])
        return turn.reply("clarify", "Menu mein oil ki quantity nahi di hai. Healthy options dikhaun?" if hindi else
                          "The menu doesn’t say how much oil each kitchen uses. "
                          "Would you like to browse the Healthy menu instead?")
    if turn.pending and text in {"why", "why?", "how much", "how much?", "how long", "how long?"}:
        turn.cart = await tools.call("view_cart")
        if not turn.cart["items"]:
            return turn.reply("cart", "Your cart is empty.")
        return turn.reply("cart", f"{lines(turn.cart)} comes to ₹{turn.cart['total']:,}. "
                          f"Estimated delivery is {turn.cart['eta_minutes']} min. Ask for a new preview to proceed.")
    if (choices and (plan.delegate or comparison(text)) and not plan.query and not plan.restaurant
            and not plan.filling
            and plan.limits == Limits() and "cuisine" not in plan.filters and not plan.target
            and not plan.quantity and not plan.same_place):
        turn.cart = await tools.call("view_cart")
        if turn.cart["version"] != turn.previous.get("version"):
            raise Clarify("Your cart changed since I showed those options. Shall I look again?")
        context = food_context(turn.previous) if use_ai else {}
        focus = 0
        if (context and not plan.priority and text not in {"anything", "kuch bhi"}
                and (plan.delegate or text.startswith(("why", "what would", "kyun")))):
            tools.emit("planning", {})
            advice = await interpret(message, context)
            if advice and advice.intent in {"compare", "recommend"} and advice.limits() == Limits():
                plan.opener = opening(advice.opening, hindi=bool(hindi))
                if (advice.intent == "compare" and not text.startswith(("why", "kyun"))
                        and 1 <= advice.focus <= len(choices)):
                    focus = advice.focus
                turn.planner = "groq" if plan.opener or focus else "fallback"
            elif advice is None:
                turn.planner = "fallback"
        reply = ranked_reply(turn, plan, focus)
        reply.selection_only = bool(focus and not plan.opener)
        return reply
    if (choices and not plan.quantity and plan.limits.under is None and plan.limits.max_total is None
            and re.search(r"\b(?:cheaper|kuch cheap)\b", text)):
        plan.priority = "price"
        plan.browse = True
        ceiling = choices[pick]["price"] * turn.previous["quantity"]
        plan.limits = tighten(plan.limits, Limits(under=ceiling))
    if (choices and not plan.quantity and plan.limits.max_eta is None and not plan.value_first
            and re.search(r"\b(?:quicker|sooner|faster)\b", text)):
        eta = choices[pick]["eta_minutes"]
        if eta and eta > 1:
            plan.limits = tighten(plan.limits, Limits(max_eta=eta - 1))
        plan.priority, plan.browse = "speed", True
    if choices and not plan.target and not turn.previous.get("replace") and plan.swap:
        plan.swap = False
        plan.browse = True
    return None


async def change_cart(turn: Turn, tools: Tools, plan: Intent) -> Reply | None:
    text, hindi = plan.text, turn.context.get("hinglish")
    choices = turn.previous.get("choices")
    setting = re.search(r"\b(?:make (?:it|that)|change (?:it|that) to|set (?:it )?to|quantity)\b", text)
    more = re.fullmatch(r"(?:add )?(?:\d+|one|two|three|four|five) more", text)
    removing = re.match(r"^(?:remove|delete|take out)\b", text)
    clear = text in {"clear cart", "clear the cart", "clear my cart", "empty my cart", "start over"}
    if setting and plan.quantity and choices and not plan.swap:
        plan.browse = True
        setting = None
    if (setting and not plan.swap and not plan.filters and not plan.priority) or removing or clear or more:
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
        try:
            return await edit(turn, tools, cart, action="add" if more else "set", dish_id=line["dish_id"],
                              quantity=plan.quantity, limits=plan.limits.model_dump())
        except ToolFailure as exc:
            if exc.code != "OVER_BUDGET":
                raise
            qty = plan.quantity + (line["quantity"] if more else 0)
            total = cart["total"] - line["subtotal"] + qty * line["unit_price"]
            cap = budget_cap(turn, tighten(Limits.model_validate(cart["limits"]), plan.limits))
            message = (f"{qty} portions se total ₹{total:,} ho jayega. Limit ₹{cap:,} hai. Cart waise hi hai."
                       if hindi else f"That would bring your cart to ₹{total:,}. Your limit is ₹{cap:,}, "
                       f"so I kept {line['name']} at {line['quantity']}.")
            return turn.reply("blocked", message)
    return None


async def search(turn: Turn, tools: Tools, message: str, plan: Intent, use_ai: bool) -> Reply:
    text, hindi = plan.text, turn.context.get("hinglish")
    choices = turn.previous.get("choices")
    cart = turn.cart = await tools.call("view_cart")
    if choices and cart["version"] != turn.previous.get("version"):
        raise Clarify("Your cart changed. Shall I look again?")
    new_filters = bool(plan.query or plan.filters or plan.quantity or plan.limits != Limits())
    fresh = new_search(turn, plan, cart)
    continuation = False if fresh else recall(turn, plan, cart)
    if not plan.swap and (hindi or re.search(
            r"\b(?:craving|would like|tell me|hungry|recommendation|feel like)\b|[?]$", text)):
        plan.browse = True
    if choices and not fresh:
        plan.limits = tighten(Limits.model_validate(turn.previous["limits"]), plan.limits)
    if (plan.filters and not plan.swap and not plan.query
            and not re.search(r"\b(?:order|add|get me|give me)\b", text)):
        plan.browse = True
    asked = turn.previous.get("pending_question") == "preference"
    question = None
    inferred: tuple[str, ...] = ()
    mode = planning_mode(plan, hindi=bool(hindi), has_items=bool(cart["items"]),
                         continuation=continuation) if use_ai else "local"
    if (use_ai and mode == "local" and not plan.swap and not plan.restaurant and not plan.same_place
            and not re.fullmatch(r"D[0-9]{4}", plan.query)):
        plan.browse = True
    if mode == "interpret":
        tools.emit("planning", {})
        plan.browse = True
        context = food_context(turn.previous) if not fresh and turn.previous.get("version") == cart["version"] else {}
        proposal = await interpret(message, context) if context else await interpret(message)
        if proposal is None:
            turn.planner = "fallback"
            if not plan.query and not plan.restaurant:
                plan.query = description_hint(text)
                if plan.query:
                    plan.opener = ("Shayad aap {pick} ki baat kar rahe ho." if hindi else
                                   "That sounds like {pick}.")
        elif proposal.intent != "local":
            turn.planner = "groq"
            if (proposal.intent == "compare" and choices and context and not new_filters
                    and proposal.limits() == Limits() and not proposal.dish and not proposal.cuisine
                    and not proposal.spice):
                refine(plan, proposal, hindi=bool(hindi))
                return ranked_reply(turn, plan, proposal.focus)
            # Only broaden if the user's own words give us a searchable preference.
            if plan.query or plan.filters or plan.limits.diet:
                hints = []
                if not plan.query and proposal.dish:
                    hints.append("q")
                if "cuisine" not in plan.filters and proposal.cuisine:
                    hints.append("cuisine")
                inferred = tuple(hints)
            question = refine(plan, proposal, hindi=bool(hindi))
            if proposal.intent == "recommend" and not question and not plan.query and not plan.filters:
                plan.delegate = True

    # A follow-up may fill the missing preference even when Groq asks another question.
    browse_by_limit = plan.browse and any(
        value is not None for value in (plan.limits.under, plan.limits.max_total, plan.limits.max_eta)
    )
    if not (plan.query or plan.restaurant or plan.filters or plan.limits.diet or plan.swap
            or plan.same_place or plan.more or plan.priority or plan.delegate or plan.filling
            or (cart["items"] and plan.other) or browse_by_limit):
        if not asked:
            turn.context.update(question="preference", limits=plan.limits.model_dump())
            remember(turn, plan, plan.limits, cart["version"], ())
            if hindi:
                raise Clarify(question or "Aaj kya pasand karoge, kuch teekha, halka ya meetha?")
            raise Clarify(question or "What sounds good right now, a favourite dish or a particular cuisine?")
        plan.browse = True
    result = await find_food(turn, tools, plan, cart, inferred)
    if mode == "shortlist" and result.options and not result.separate_cart:
        tools.emit("planning", {})
        advice = await interpret(message, food_context(turn.context), shortlist=True)
        if advice is None:
            result.planner = turn.planner = "fallback"
        elif advice.intent in {"compare", "recommend"}:
            # Advice can highlight a filtered option. It cannot change its terms.
            lead = opening(advice.opening, hindi=bool(hindi))
            idx = (advice.focus or 1) - 1
            in_bounds = 0 <= idx < len(result.options) and (not plan.priority or idx == 0)
            if in_bounds and "{eta}" in lead and result.options[idx]["eta_minutes"] is None:
                LOG.info("genie_planner wording=missing_eta")
                lead = ""
            # A safe slot can still contribute even if the prose is rejected.
            picked = bool(advice.focus and len(result.options) > 1 and not plan.priority)
            if in_bounds and (lead or picked):
                result.selection_only = not lead
                if not lead:
                    lead = ("Meri pick {pick} hai. Iski rating {rating} hai." if hindi else
                            "I’d go with {pick}. It’s rated {rating}.")
                LOG.info("genie_planner applied=%s", "pick_only" if result.selection_only else "pick_and_wording")
                turn.context["pick"] = result.pick_index = idx
                result.planner = turn.planner = "groq"
                suffix = result.message.removeprefix(result.option_prompt)
                result.option_prompt = recommend(result.options[idx], turn.context["quantity"], bool(hindi), lead)
                result.message = result.option_prompt + suffix
            else:
                LOG.info("genie_planner rejected=%s", "slot" if not in_bounds else "no_usable_advice")
                result.planner = turn.planner = "fallback"
    if plan.value_first and result.options and result.pick_index is not None and not result.separate_cart:
        extra = value_comparison(result.options, result.pick_index, turn.context["quantity"],
                                 bool(hindi), result.option_prompt)
        if extra:
            suffix = result.message.removeprefix(result.option_prompt)
            result.option_prompt += " " + extra
            result.message = result.option_prompt + suffix
    return result


async def respond(turn: Turn, tools: Tools, message: str, use_ai: bool) -> Reply:
    if result := await handle_command(turn, tools, message, use_ai):
        return result
    if turn.previous.get("choices"):
        if result := await select_option(turn, tools, normalize(message)):
            return result
    plan = parse(message)
    if (plan.quantity and not (plan.query or plan.filters or plan.restaurant or plan.swap or plan.priority)
            and plan.limits == Limits() and re.match(r"^(?:i )?need\b", plan.text)):
        # An unrecognised dictated noun after a quantity cannot select a dish.
        prior = turn.previous.get("choices", [])
        if len(prior) == 1:
            keep_browse(turn)
            name = prior[0]["name"].split(" (")[0]
            return turn.reply("clarify", f"Did you mean {name}? Say “the first one” to review it.")
        return turn.reply("clarify", "I’m not sure I caught the dish name. Which dish did you mean?")
    if result := await follow_up(turn, tools, message, plan, use_ai):
        return result
    if result := await change_cart(turn, tools, plan):
        return result
    return await search(turn, tools, message, plan, use_ai)


async def run(turn: Turn, tools: Tools, message: str, *, use_ai: bool = False) -> Reply:
    try:
        reply = await respond(turn, tools, message, use_ai)
    except Clarify as exc:
        if not turn.pending and "search" not in turn.context and turn.previous.get("choices"):
            # A clarification carries forward restrictions, never checkout authority.
            turn.context.update(search=turn.previous["search"], version=turn.previous["version"],
                                question="preference", limits=turn.previous["limits"])
        detail = str(exc)
        if turn.context.get("hinglish"):
            detail = localized_question(detail)
        reply = turn.reply("clarify", detail)
    except ToolFailure as exc:
        detail = ERRORS.get(exc.code, "I couldn’t complete that request. Check your cart and request a fresh preview.")
        if turn.context.get("hinglish"):
            detail = HINDI_ERRORS.get(exc.code, "Ye kaam poora nahi hua. Cart check karke naya preview maango.")
        reply = turn.reply("blocked", detail)
    reply.trace = tools.trace
    return reply
