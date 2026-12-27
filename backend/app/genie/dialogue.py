"""Resolve references using structured conversation state, never a model's guess at consent."""

import re

from ..cart_rules import Limits
from .language import DISHES, Intent
from .state import Reply, Turn


DIETS = {"veg": "vegetarian", "eggetarian": "eggetarian", "jain": "Jain"}
MEAT = re.compile(r"\b(?:chicken|fish|prawn|mutton|crab|rogan josh)\b")


def keep_browse(turn: Turn) -> None:
    """Retain references only. Never copy a preview, challenge or an earlier language."""
    prev = turn.previous
    for key in ("search", "version", "question", "limits", "choices", "pick", "quantity",
                "replace", "separate_cart", "has_more", "seen", "recent", "can_swap"):
        if key in prev:
            turn.context[key] = prev[key]
    turn.context["ai_context"] = bool(turn.context.get("ai_context") and prev.get("ai_context"))


def subject(saved: dict, hindi: bool) -> str:
    filters = saved.get("filters", {})
    dish = saved.get("query", "")
    if dish in DISHES:
        if saved.get("alternative"):
            return dish + (" ya " if hindi else " or ") + saved["alternative"]
        return dish
    if filters.get("dish_type") == "nonveg":
        heat = "spicy " if "min_spice" in filters else "mild " if "max_spice" in filters else ""
        return heat + ("non-veg" if hindi else "non-veg food")
    cuisine = filters.get("cuisine", "")
    if cuisine == "Desserts":
        return "kuch meetha" if hindi else "dessert"
    spice = "spicy" if "min_spice" in filters else "mild" if "max_spice" in filters else ""
    return " ".join(v for v in (spice, cuisine, "food" if cuisine or spice else "") if v)


def reference(turn: Turn, text: str) -> Reply | None:
    prev, hindi = turn.previous, turn.context.get("hinglish")
    saved = prev.get("search", {})
    social = re.fullmatch(
        r"(?:(?:hi|hey|hello|genie)[ ,]+)?(?P<repair>i (?:just )?(?:asked|said)(?: you)?[ ,]+)?"
        r"(?:how (?:are|r) (?:you|u)(?: doing| today)?|how(?:'s| is) (?:it going|your day)|"
        r"what's up|(?:aap |tum )?kais[aei] (?:ho|hain)(?: tum| aap)?|kya haal hai)"
        r"(?:[ ,]+genie)?[?!.\s]*", text,
    )
    if social:
        keep_browse(turn)
        turn.context["social"] = True
        if hindi:
            reply = "Main badhiya hoon! Tum kaise ho?"
        elif social["repair"]:
            reply = "Sorry, I missed that. I’m doing well, thanks for asking!"
        else:
            reply = "I’m doing well, thanks for asking! How’s your day going?"
        return turn.reply("chat", reply)
    if prev.get("social") and re.fullmatch(
            r"(?:(?:i'm|i am|doing) )?(?:good|great|fine|well|okay|badhiya|mast|theek(?: hoon)?)"
            r"(?:[ ,]+thanks)?[.!]*", text):
        keep_browse(turn)
        return turn.reply("chat", "Achha laga sunke!" if hindi else "Glad to hear it!")
    if re.fullmatch(r"(?:what (?:did i|have i) (?:ask(?:ed)?(?: for)?|request)|"
                    r"what was my (?:last )?request|maine kya (?:bola|manga|maanga|pucha)(?: tha)?)\??", text):
        keep_browse(turn)
        name = subject(saved, bool(hindi))
        if prev.get("preview"):
            items = prev["preview"]["items"]
            name = ", ".join(f"{i['quantity']} × {i['name']}" for i in items)
        if not name:
            return turn.reply("clarify", "Is chat mein abhi koi dish nahi chuni. Kya khana hai?" if hindi else
                              "I don’t have a specific food request in this chat yet. What are you craving?")
        limits = saved.get("limits", {})
        notes = []
        if limits.get("under") is not None:
            notes.append(f"₹{limits['under']} se kam" if hindi else f"under ₹{limits['under']}")
        if saved.get("min_total") is not None and limits.get("max_total") is not None:
            notes.append(f"₹{saved['min_total']}–₹{limits['max_total']}")
        elif limits.get("max_total") is not None:
            notes.append(f"₹{limits['max_total']} tak" if hindi else f"up to ₹{limits['max_total']}")
        if limits.get("max_eta"):
            notes.append(f"{limits['max_eta']} min mein" if hindi else f"within {limits['max_eta']} minutes")
        if limits.get("exclude"):
            exclusions = ", ".join(v.replace("_", " ") for v in limits["exclude"])
            notes.append(f"{exclusions} ke bina" if hindi else f"without {exclusions}")
        details = ", " + ", ".join(notes) if notes else ""
        message = f"Tumne {name} maanga tha{details}." if hindi else f"You asked for {name}{details}."
        if prev.get("question") == "diet_conflict":
            message += (" Tumhari diet setting mein ye allowed nahi hai." if hindi else
                        " Your diet settings rule that out.")
        if prev.get("preview"):
            message += (" Aage badhne ke liye phir se preview maango." if hindi else
                        " Ask for a fresh preview before ordering.")
        return turn.reply("chat", message)
    choices = prev.get("choices", [])
    if choices and re.fullmatch(r"(?:(?:i )?(?:need|want|would like) |just )?(?:one|ek)(?: please)?", text):
        keep_browse(turn)
        names = [d["name"].split(" (")[0] for d in choices]
        if len(names) > 1:
            options = ", ".join(names[:-1]) + (" ya " if hindi else " or ") + names[-1]
            prompt = (f"Ek portion kis ka chahiye, {options}?" if hindi else
                      f"One portion, got it. Would you like {options}?")
        else:
            prompt = (f"{names[0]} ka ek portion chahiye? “Pehla” bolo." if hindi else
                      f"Do you mean one portion of {names[0]}? Say “the first one” to review it.")
        turn.context["quantity"] = 1
        return turn.reply("options", prompt, option_prompt=prompt, options=choices,
                          separate_cart=prev.get("separate_cart", False))
    return None


def conflict(turn: Turn, plan: Intent, limits: Limits) -> Reply | None:
    """A non-veg request must never be answered with an unrelated vegetarian suggestion."""
    if plan.alternative or not (plan.filters.get("dish_type") == "nonveg" or MEAT.search(plan.query)):
        return None
    profile = DIETS.get(turn.profile_diet)
    restriction = profile or DIETS.get(limits.diet or "")
    if not restriction:
        return None
    dish = plan.query or "non-veg"
    hindi = turn.context.get("hinglish")
    repeated = turn.previous.get("question") == "diet_conflict"
    turn.context.update(question="diet_conflict", limits=limits.model_dump())
    if not profile:
        msg = (f"Is order par {restriction} ki limit hai. {dish} usmein fit nahi hota. Kuch aur dekhna hai?"
               if hindi else f"This order has a {restriction} restriction. {dish.capitalize()} conflicts with it. "
               "Would you like another option within that restriction?")
    elif repeated and "showing" in plan.text:
        msg = ("Tumne non-veg maanga tha. Veg dikhana galat tha. Profile mein diet abhi "
               f"{restriction} hai. Kya yeh setting sahi hai?" if hindi else
               f"You asked for non-veg. I shouldn’t substitute veg dishes. Your profile is set to "
               f"{restriction}, so I’ll leave the cart alone. Would you like alternatives within that diet?")
    elif repeated:
        msg = (f"Tumhari profile {restriction} hai, isliye {dish} nahi dikha sakta. "
               "Cart waise hi hai. Koi aur dish dekhein?" if hindi else
               f"I understood the request for {dish}. Your profile is still {restriction}. "
               "If that’s outdated, change Diet in Your preferences. Shall I keep looking within your current diet?")
    else:
        msg = (f"Tumhari profile {restriction} hai, isliye {dish} nahi dikha sakta. "
               "Kya isi diet mein kuch aur dikhaun?" if hindi else
               f"You asked for {dish}, but your profile is {restriction}. "
               "You can edit Diet in Your preferences. Would you like options that fit your current diet?")
    return turn.reply("clarify", msg)
