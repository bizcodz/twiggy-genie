"""Short-lived food preferences and read-only suggestions, scoped to one cart version."""

import re

from ..cart_rules import Limits, tighten
from .advice import recommend, score
from .client import Tools
from .language import Clarify, Intent
from .state import Reply, Turn


def family(item: dict) -> str:
    return item["name"].split(" (")[0].casefold()


def restore(plan: Intent, saved: dict) -> None:
    if plan.filters.keys() & {"min_spice", "max_spice"}:
        keep = {k: v for k, v in saved["filters"].items() if k not in {"min_spice", "max_spice"}}
        plan.filters = {**keep, **plan.filters}
    else:
        plan.filters = {**saved["filters"], **plan.filters}
    plan.query = plan.query or saved["query"]
    plan.alternative = plan.alternative or saved.get("alternative", "")
    plan.restaurant = plan.restaurant or saved["restaurant"]
    plan.quantity = plan.quantity or saved["quantity"]
    plan.limits = tighten(Limits.model_validate(saved["limits"]), plan.limits)
    plan.same_place |= saved["same_place"]
    plan.other = saved["other"] if plan.more else (plan.other or saved["other"])
    plan.swap |= saved["swap"]
    plan.target = plan.target or saved["target"]
    plan.priority = plan.priority or saved.get("priority", "")
    plan.browse = True


def recall(turn: Turn, plan: Intent, cart: dict) -> bool:
    """Merge short answers, including answers to a question from an older deployment."""
    prev = turn.previous
    if prev.get("pending_question") == "preference":
        plan.limits = tighten(Limits.model_validate(prev["limits"]), plan.limits)
        plan.browse = True
    saved = prev.get("search")
    swaps = plan.text in {"show swaps", "show replacements"}
    if swaps and not prev.get("can_swap"):
        raise Clarify("Which item would you like to replace?")
    if not saved:
        if plan.more and not cart["items"]:
            raise Clarify("Which dish or cuisine should I find alternatives for?")
        return False

    new_request = plan.restaurant or plan.swap or re.match(
        r"^(?:please )?(?:add|order|get me|give me|i want)\b", plan.text
    )
    if prev.get("question") in {"other_dishes", "diet_conflict", "no_match"} and (
            plan.more or (plan.delegate and not plan.query and not plan.filters)):
        if cart["version"] != prev.get("version"):
            raise Clarify("Your cart changed. Shall I look again?")
        plan.limits = tighten(Limits.model_validate(saved["limits"]), plan.limits)
        plan.same_place = plan.other = bool(cart["items"])
        plan.restaurant = saved["restaurant"]
        plan.browse = True
        return True
    if swaps or plan.more or (prev.get("can_swap") and plan.same_place and not plan.query):
        if cart["version"] != prev.get("version"):
            raise Clarify("Your cart changed. Which dish should I look for now?")
        restore(plan, saved)
        if prev.get("can_swap"):
            plan.swap = True
        elif plan.more and plan.text in {"something else", "anything else"} and not prev.get("choices"):
            plan.query = ""
        return True
    if new_request or plan.same_place or cart["version"] != prev.get("version"):
        return False
    new_cuisine = plan.filters.get("cuisine")
    new_dish = plan.query and plan.query != saved["query"]
    new_type = plan.filters.get("dish_type") and "dish_type" not in saved["filters"]
    new_menu = new_cuisine and new_cuisine != saved["filters"].get("cuisine")
    # A cuisine can narrow a taste, but dessert after chicken starts a different search.
    changing_menu = new_menu and (saved["query"] or saved["restaurant"] or saved["same_place"]
                                  or saved["swap"] or new_cuisine == "Desserts"
                                  or saved["filters"].get("cuisine") == "Desserts")
    if changing_menu or new_dish or new_type or plan.alternative:
        plan.limits = tighten(Limits.model_validate(saved["limits"]), plan.limits)
        plan.browse = True
        return False
    if plan.filters or plan.query or plan.quantity or plan.limits != Limits() or plan.browse:
        restore(plan, saved)
    return False


def remember(turn: Turn, plan: Intent, limits: Limits, version: int, inferred: tuple[str, ...]) -> None:
    search = {
        "query": "" if "q" in inferred else plan.query,
        "alternative": plan.alternative,
        "filters": {k: v for k, v in plan.filters.items() if k not in inferred},
        "restaurant": plan.restaurant, "quantity": plan.quantity,
        "same_place": plan.same_place, "other": plan.other or plan.same_place, "swap": plan.swap,
        "target": plan.target, "limits": limits.model_dump(), "priority": plan.priority,
    }
    prev = turn.previous
    same_cart = prev.get("version") == version
    same_search = same_cart and prev.get("search") == search
    turn.context.update(search=search, version=version,
                        seen=list(prev.get("seen", [])) if same_search else [],
                        recent=prev.get("recent", []) if same_cart else [])


def label(plan: Intent) -> str:
    spice = "mild" if "max_spice" in plan.filters else "spicy" if "min_spice" in plan.filters else ""
    return " ".join(v for v in (spice, plan.filters.get("cuisine")) if v)


def unique(items: list[dict], skip: list[str]) -> list[dict]:
    seen = set(skip)
    matches = []
    for item in items:
        name = family(item)
        if name not in seen:
            matches.append(item)
            seen.add(name)
    return matches


def offer(turn: Turn, plan: Intent, choices: list[dict], quantity: int, limits: Limits,
          *, old=None, separate=False) -> Reply:
    seen = turn.context["seen"]
    recent = turn.context["recent"]
    # After a refinement, prefer a newly eligible dish over another size of the same dish.
    names = {i["name"] for i in recent}
    ids = {i["id"] for i in recent}
    if plan.priority:
        choices = sorted(choices, key=lambda d: score(d, plan.priority))
    else:
        choices = sorted(choices, key=lambda d: (family(d) in names, d["dish_id"] in ids))
    available = unique(choices, seen)
    if not available and not plan.more and turn.previous.get("choices") and seen:
        # A repeated preference is not a request to paginate past the last page.
        # Reuse eligible results, never a confirmation or an outdated cart.
        available = unique(choices, [])
        if available:
            best = min(available, key=lambda item: score(item, "price"))
            available = [best, *(item for item in available if item != best)]
            plan.opener = ("Inmein {pick} sirf {price} ka hai. Ye try karoge?" if turn.context.get("hinglish")
                           else "Of the matching dishes, {pick} is {price}. Want to try that one?")
    if not available:
        if turn.context.get("hinglish"):
            raise Clarify("Saare matching options dikha diye. Ab kya badalna chahoge?")
        raise Clarify("You’ve seen all the different dishes that match. Which preference would you like to change?")
    options = available[:3]
    repeated = bool(seen)
    seen.extend(family(d) for d in options if family(d) not in seen)
    turn.context["recent"] = (recent + [{"name": family(d), "id": d["dish_id"]} for d in options])[-12:]
    turn.context.update(question="choose", choices=options, quantity=quantity,
                        limits=limits.model_dump(), separate_cart=separate,
                        replace=old["dish_id"] if old else None)
    desc = label(plan)
    cart = turn.cart or {}
    if separate:
        if repeated:
            prompt = f"I found {len(options)} more {desc} {'dish' if len(options) == 1 else 'dishes'} elsewhere. "
            prompt += f"Your cart at {cart['restaurant_name']} is unchanged."
        elif turn.previous.get("separate_cart"):
            prompt = f"I’ve narrowed it down to {desc} food. Your {cart['restaurant_name']} cart is still saved."
        else:
            prompt = (f"{cart['restaurant_name']} serves {turn.context['cart_cuisine']} food. "
                      f"Here are {desc} dishes elsewhere. Your cart is unchanged.")
        if turn.context.get("hinglish"):
            prompt = f"{desc} ke liye ye doosre restaurants hain. {cart['restaurant_name']} ka cart waise hi hai."
    elif old:
        prompt = (f"{old['name']} ki jagah kya lena chahoge?" if turn.context.get("hinglish")
                  else f"Which dish should replace {old['name']}?")
    else:
        hindi = turn.context.get("hinglish", False)
        opener = plan.opener
        if not opener:
            if turn.previous.get("question") == "other_dishes":
                opener = ("Yahin se {pick} bhi mil raha hai, {price} mein." if hindi else
                          "You could add {pick} for {price} from the same restaurant.")
            elif repeated:
                opener = ("Phir {pick} kaisa rahega? Ye {price} ka hai." if hindi else
                          "Another option is {pick} from {place} for {price}.")
            elif plan.speech_repair:
                opener = "Rava Upma chahiye tha? {pick} {price} ka hai." if hindi else "Did you mean {pick}? It’s {price}."
            elif "min_spice" in plan.filters:
                opener = ("Teekhe mein meri pick {pick} hai. Iska spice level {heat} hai." if hindi else
                          "If you like heat, {pick} scores {heat} for spice.")
            elif "max_spice" in plan.filters:
                opener = ("Kam teekha chahiye toh {pick} try karo. Spice level {heat} hai." if hindi else
                          "For something milder, try {pick}. Its spice level is {heat}.")
            elif plan.filters.get("cuisine") == "Desserts":
                opener = ("Meetha khane ka mann hai toh {pick} kaisa rahega?" if hindi else
                          "How about {pick} for dessert?")
            elif plan.filters.get("dish_type") == "nonveg":
                opener = ("Non-veg mein {pick} try karoge? Ye {price} ka hai." if hindi else
                          "For non-veg, try {pick} from {place} for {price}.")
            elif plan.priority == "price":
                opener = ("Budget ke hisaab se {pick} achha hai, {price} mein." if hindi else
                          "For value, I’d go with {pick} at {price}.")
        prompt = (opener if plan.alternative and "{pick}" not in opener else
                  recommend(options[0], quantity, hindi, opener))
        if cart.get("items") and not separate:
            total = cart["total"] + options[0]["price"] * quantity
            prompt += (f" Isse total ₹{total} hoga." if hindi else f" That would bring your total to ₹{total}.")
    has_more = len(available) > 3 or turn.context.get("more_menus", False)
    turn.context.update(pick=0, has_more=has_more)
    each = "per plate" if turn.context.get("hinglish") else "each"
    lines = " · ".join(f"{i}. {o['name']} (₹{o['price']} {each})" for i, o in enumerate(options, 1))
    return turn.reply("options", f"{prompt} {lines}", options=options, option_prompt=prompt,
                      separate_cart=separate, pick_index=0 if not separate and not old else None, has_more=has_more)


def with_place(item: dict, place: dict) -> dict:
    return {**item, "restaurant_id": place["restaurant_id"], "restaurant_name": place["name"]}


async def city_options(turn: Turn, tools: Tools, hits: list[dict], args: dict) -> list[dict]:
    """Use the ranked best matches first. Read more of each menu only as needed."""
    items = [with_place(h["best_match"], h) for h in hits]
    seen = turn.context["seen"]
    after_refinement = bool(turn.context["recent"]) and not seen
    if len(unique(items, seen)) < 3 and (seen or not args.get("q")):
        for hit in hits:
            if hit["matching_count"] <= 1:
                continue
            menu = await tools.call("get_menu", restaurant_id=hit["restaurant_id"], **args)
            items.extend(with_place(d, menu) for d in menu["items"])
            if len(unique(items, seen)) >= 4 and not after_refinement:
                break
            after_refinement = False
    else:
        turn.context["more_menus"] = not args.get("q") and any(h["matching_count"] > 1 for h in hits)
    return items
