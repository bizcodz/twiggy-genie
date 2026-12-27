"""Compare the actual options on screen without giving a model authority to edit them."""

import re

from .language import Clarify, Intent
from .state import Reply, Turn


def score(item: dict, priority: str) -> tuple:
    minutes = item["eta_minutes"] if item["eta_minutes"] is not None else float("inf")
    price, rating = item["price"], item["rating"]
    if priority == "price":
        return price, minutes, -rating
    if priority == "rating":
        return -rating, minutes, price
    if priority == "mild":
        return item["spice_level"], minutes, price
    if priority == "hot":
        return -item["spice_level"], minutes, price
    return minutes, price, -rating


def summary(item: dict, quantity: int, hindi: bool) -> str:
    total = quantity * item["price"]
    price = f"₹{total:,}"
    if quantity > 1:
        price = f"{quantity} × ₹{item['price']:,} = {price}"
    heat = "teekha" if hindi else "spice"
    eta = item["eta_minutes"]
    time = f", {eta} min" if eta is not None else ""
    return f"{price}{time}, {heat} {item['spice_level']}/5, {item['rating']:.1f}★"


def recommend(item: dict, quantity: int, hindi: bool, opener: str = "") -> str:
    name = item["name"]
    eta = item["eta_minutes"]
    facts = {
        "{pick}": name, "{price}": f"₹{item['price']:,}", "{heat}": f"{item['spice_level']}/5",
        "{rating}": f"{item['rating']:.1f}★", "{eta}": f"{eta} min",
    }
    if "{eta}" in opener and eta is None:
        opener = ""
    if "{pick}" in opener:
        lead = opener
        for slot, value in facts.items():
            lead = lead.replace(slot, value)
    else:
        pick = f"Meri pick {name} hai." if hindi else f"I’d pick {name}."
        lead = f"{opener} {pick}".strip()
    if quantity == 1 and any(k in opener for k in ("{price}", "{eta}", "{heat}", "{rating}")):
        return lead
    if quantity > 1 or eta is None:
        return f"{lead} {item['restaurant_name']} · {summary(item, quantity, hindi)}."
    price = facts["{price}"]
    place = item["restaurant_name"]
    if hindi:
        return f"{lead} {place} se {price} mein, lagbhag {eta} min mein aa sakta hai."
    return f"{lead} It’s {price} from {place}, with delivery in about {eta} minutes."


def comparison(text: str) -> bool:
    return bool(re.search(
        r"^(?:why|compare|tell me (?:more )?about|how (?:spicy|hot|much|long)|which (?:one|of)|"
        r"what (?:would you|do you|makes|is the (?:price|eta))|k(yun|yu|yon)|kaun ?sa|kitna|"
        r"(?:the )?(?:cheapest|fastest|best|highest rated|quickest|least spicy|spiciest)(?: one)?)\b",
        text,
    ))


def ranked_reply(turn: Turn, plan: Intent, focus: int = 0) -> Reply:
    prev = turn.previous
    items = prev["choices"]
    if turn.cart is None or turn.cart["version"] != prev["version"]:
        raise Clarify("Your cart changed since I showed those options. Shall I look again?")
    hindi = turn.context.get("hinglish", False)
    key = plan.priority
    if re.search(r"\b(?:mildest|least spicy|least hot|kam teekha)\b", plan.text):
        key = "mild"
    elif re.search(r"\b(?:spiciest|hottest)\b", plan.text):
        key = "hot"
    ordinal = re.search(r"\b(first|second|third|pehla|dusra|doosra|teesra)\b", plan.text)
    if ordinal:
        index = {"first": 0, "second": 1, "third": 2, "pehla": 0, "dusra": 1,
                 "doosra": 1, "teesra": 2}[ordinal[1]]
    elif key:
        index = min(range(len(items)), key=lambda i: score(items[i], key))
    elif focus and focus <= len(items):
        index = focus - 1
    elif plan.delegate:
        index = max(range(len(items)), key=lambda i: (items[i]["rating"], -items[i]["price"]))
    else:
        index = prev.get("pick", 0)
    if index >= len(items):
        raise Clarify("That option isn’t listed. Which one should I compare?")
    item = items[index]
    qty = prev["quantity"]
    sentence = recommend(item, qty, hindi, plan.opener)
    explain = plan.text.startswith(("why", "kyun", "kyon"))
    if explain and not plan.opener:
        heat = item["spice_level"]
        sentence = (f"{item['name']} ka spice level {heat}/5 hai." if hindi else
                    f"I picked {item['name']} for its {item['rating']:.1f}★ rating and {heat}/5 spice level.")
    if key == "price" and not ordinal and len(items) > 1:
        amount = item["price"] * qty
        sentence = (f"Inmein sabse sasta {item['name']} hai, ₹{amount:,} mein." if hindi else
                    f"Of these, {item['name']} costs the least at ₹{amount:,}.")
    elif key == "speed" and not ordinal and len(items) > 1 and item["eta_minutes"] is not None:
        wait = item["eta_minutes"]
        sentence = (f"{item['name']} sabse jaldi aa sakta hai, kareeb {wait} min mein." if hindi else
                    f"{item['name']} has the shortest estimate at {wait} minutes.")
    differences = []
    for other in items:
        if item is other:
            continue
        delta = (other["price"] - item["price"]) * qty
        wait = (other["eta_minutes"] or 0) - (item["eta_minutes"] or 0)
        if delta > 0 and key != "speed":
            tradeoff = (f" {abs(wait)} min zyada lagenge." if hindi else
                        f" It takes about {abs(wait)} minutes longer.") if wait < 0 and other["eta_minutes"] else ""
            differences.append((f"{other['name']} se ₹{delta} kam." if hindi else
                                f"That saves ₹{delta} compared with {other['name']}.") + tradeoff)
        elif wait > 0 and item["eta_minutes"] is not None:
            differences.append(f"{other['name']} se {wait} min jaldi aa sakta hai." if hindi else
                               f"That’s about {wait} minutes quicker than {other['name']}.")
        elif other["rating"] < item["rating"]:
            differences.append(f"{other['name']} ki rating {other['rating']}★ hai." if hindi else
                               f"{other['name']} is rated {other['rating']}★ in comparison.")
    if differences:
        sentence += " " + differences[-1 if explain else 0]
    elif len(items) > 1 and key == "price" and not ordinal:
        sentence += " The lowest price is a tie."
    if "allerg" in plan.text or "contain" in plan.text:
        labels = ", ".join(a.replace("_", " ") for a in item["allergens"]) or "none listed"
        sentence += f" Listed allergens — {labels}. The catalogue can’t verify cross-contact."
    if prev.get("separate_cart"):
        sentence += " Your current cart is unchanged. This would require switching restaurants."
    elif prev.get("replace"):
        sentence += " Select a replacement to review the swap."
    else:
        sentence += " Review ke liye “add it” bolo." if hindi else " Say ‘add it’ to review this one."
    turn.context.update({k: v for k, v in prev.items() if k not in {"ai_context", "hinglish"}})
    turn.context["pick"] = index
    turn.context["ai_context"] = bool(turn.context.get("ai_context") and prev.get("ai_context"))
    return turn.reply("options", sentence, option_prompt=sentence, options=items, pick_index=index,
                      separate_cart=prev.get("separate_cart", False), has_more=prev.get("has_more", False))
