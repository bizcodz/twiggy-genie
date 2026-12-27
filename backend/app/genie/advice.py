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
        "{pick}": name, "{place}": item["restaurant_name"],
        "{price}": f"₹{item['price']:,}", "{heat}": f"{item['spice_level']}/5",
        "{rating}": f"{item['rating']:.1f}★", "{eta}": f"{eta} min",
    }
    if "{eta}" in opener and eta is None:
        opener = ""
    if "{pick}" in opener:
        lead = opener
        for slot, value in facts.items():
            lead = lead.replace(slot, value)
    else:
        if opener:
            lead = f"{opener} {name}."
        elif hindi:
            lead = f"{name} kaisa rahega?"
        else:
            lead = f"How about {name}?"
    if quantity == 1 and ("{price}" in opener or "{eta}" in opener):
        return lead
    if quantity > 1 or eta is None:
        return f"{lead} {item['restaurant_name']} · {summary(item, quantity, hindi)}."
    price = facts["{price}"]
    place = item["restaurant_name"]
    if hindi:
        return f"{lead} {place} se {price} ka padega, aur kareeb {eta} min lagenge."
    return f"{lead} {place} has it for {price}, about {eta} minutes away."


def value_comparison(options: list[dict], pick: int, quantity: int, hindi: bool, lead: str) -> str:
    """Explain the actual price of faster delivery using just the visible options."""
    item = options[pick]
    fastest = min(options, key=lambda d: score(d, "speed"))
    if item["eta_minutes"] is None or fastest["eta_minutes"] is None:
        return ""
    saving = (fastest["price"] - item["price"]) * quantity
    wait = item["eta_minutes"] - fastest["eta_minutes"]
    if saving <= 0 or wait <= 0:
        return ""
    price = f"₹{item['price'] * quantity:,}"
    if hindi:
        intro = "" if price in lead else f"{price} mein "
        return (f"{intro}{fastest['name']} ke muqable ₹{saving:,} bachenge aur "
                f"kareeb {wait} min aur lagenge.")
    unit = "minute" if wait == 1 else "minutes"
    intro = "You" if price in lead else f"At {price}, you"
    return (f"{intro} save ₹{saving:,} compared with {fastest['name']} "
            f"for about {wait} extra {unit}.")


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
    if plan.delegate and not plan.opener:
        sentence = (f"Chalo, {item['name']} lete hain. Iski rating {item['rating']:.1f}★ hai "
                    f"aur total ₹{item['price'] * qty} hoga." if hindi else
                    f"I’d go with {item['name']}. It’s rated {item['rating']:.1f}★ "
                    f"and comes to ₹{item['price'] * qty}.")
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
    if re.search(r"\b(?:how much|price|kitna|kitne)\b", plan.text) and not key:
        cost = item["price"] * qty
        sentence = (f"{item['name']} ka total ₹{cost} hoga." if hindi else
                    f"{qty} × {item['name']} comes to ₹{cost}.")
    elif re.search(r"\b(?:how long|eta)\b", plan.text) and item["eta_minutes"] is not None:
        sentence = (f"{item['name']} ke liye kareeb {item['eta_minutes']} min lagenge." if hindi else
                    f"{item['name']} should take about {item['eta_minutes']} minutes.")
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
    if differences and not (plan.delegate and len(sentence) > 100):
        sentence += " " + differences[-1 if explain else 0]
    elif len(items) > 1 and key == "price" and not ordinal:
        sentence += " Dono ka daam barabar hai." if hindi else " The lowest price is a tie."
    if "allerg" in plan.text or "contain" in plan.text:
        labels = ", ".join(a.replace("_", " ") for a in item["allergens"]) or "none listed"
        sentence += (f" Menu ke hisaab se allergens — {labels}. Cross-contact ki jaankari nahi hai." if hindi else
                     f" Listed allergens — {labels}. The catalogue can’t verify cross-contact.")
    if prev.get("separate_cart"):
        sentence += (" Cart waise hi hai. Iske liye restaurant badalna hoga." if hindi else
                     " Your current cart is unchanged. This would require switching restaurants.")
    elif prev.get("replace"):
        sentence += (" Badalne ke liye ek dish chuno." if hindi else " Select a replacement to review the swap.")
    elif plan.delegate:
        sentence += " Preview ke liye ‘wahi add karo’ bolo." if hindi else " Say ‘add it’ to review it."
    turn.context.update({k: v for k, v in prev.items() if k not in {"ai_context", "hinglish"}})
    turn.context["pick"] = index
    turn.context["ai_context"] = bool(turn.context.get("ai_context") and prev.get("ai_context"))
    return turn.reply("options", sentence, option_prompt=sentence, options=items, pick_index=index,
                      separate_cart=prev.get("separate_cart", False), has_more=prev.get("has_more", False))
