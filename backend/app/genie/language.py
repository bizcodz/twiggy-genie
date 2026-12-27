"""Local intent retrieval plus exact parsers for safety-sensitive constraints."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from ..cart_rules import Limits
from .hinglish import localize


# Training phrases describe food preferences, never authorization or a tool call.
EXAMPLES = {
    "Desserts": "dessert|desserts|sweet tooth|something sweet|sweets|sugary treat|mithai|meetha",
    "Healthy": "healthy|light|low calorie|eat clean|light lunch|light dinner|light meal|high protein",
    "Chinese": "chinese|indo chinese",
    "North Indian": "north indian|punjabi food|north india",
    "South Indian": "south indian|south india|south indian breakfast",
    "Street Food": "street food|street snacks|chaat stall",
    "Seafood": "seafood|sea food",
    "hot": "spicy|spicier|fiery|something hot|extra hot|lots of heat|chilli kick|teekha|teekhi|tikha",
    "mild": "mild|less spicy|not spicy|low spice|gentle on spice|no heat|less heat|kam teekha",
}


def features(text: str) -> Counter[str]:
    tokens = text.split()
    terms = Counter(tokens)
    for word in tokens:
        padded = f"^{word}$"
        terms.update(padded[i:i+3] for i in range(len(padded) - 2))
    return terms


class PreferenceModel:
    """Nearest labelled phrase by cosine similarity in TF-IDF space."""

    def __init__(self):
        samples = [(label, len(p.split()), features(p)) for label, rows in EXAMPLES.items() for p in rows.split("|")]
        counts = Counter(k for _, _, vector in samples for k in vector)
        self.idf = {k: 1 + math.log((len(samples) + 1) / (n + 1)) for k, n in counts.items()}
        self.samples = [(label, n, self.vector(row)) for label, n, row in samples]

    def vector(self, terms: Counter[str]) -> dict[str, float]:
        weights = {key: count * self.idf.get(key, 3) for key, count in terms.items()}
        length = math.sqrt(sum(w * w for w in weights.values())) or 1
        return {k: w / length for k, w in weights.items()}

    def predict(self, text: str) -> dict[str, float]:
        words = text.split()
        scores: dict[str, float] = {}
        for start in range(len(words)):
            for size in range(1, min(3, len(words) - start) + 1):
                v = self.vector(features(" ".join(words[start:start + size])))
                for label, n, example in self.samples:
                    if n != size:
                        continue
                    score = sum(v.get(k, 0) * w for k, w in example.items())
                    if score >= 0.80:
                        scores[label] = max(score, scores.get(label, 0))
        return scores


MODEL = PreferenceModel()
NUMBERS: list[str] = list("zero one two three four five six seven eight nine ten eleven twelve".split())
ALLERGY = {
    "peanut": "peanuts?|groundnuts?|moongphali",
    "tree_nut": "tree nuts?|cashews?|almonds?|walnuts?",
    "soy": "soy|soya", "gluten": "gluten|wheat", "dairy": "milk|dairy|lactose",
    "egg": "eggs?", "shellfish": "shellfish|shrimp|prawns?|crab",
}
# Catalogue vocabulary only. The available matches, prices and IDs always come from MCP.
DISHES = """
aloo paratha|bhel puri|butter chicken|chettinad chicken|chicken kathi roll|chilli paneer|
chocolate brownie|chole bhature|crab masala|dal makhani|dabeli|egg biryani|egg fried rice|
fish fry|fruit custard|grilled chicken bowl|gulab jamun|hyderabadi chicken biryani|
chicken biryani|idli sambar|jeera rice|kadai paneer|kung pao chicken|lemon rice|masala dosa|
medu vada|millet khichdi|mutton biryani|mysore masala dosa|paneer biryani|paneer butter masala|
paneer tikka salad|pani puri|pav bhaji|peanut chikki|prawn curry|quinoa salad|rasmalai|
rava upma|rogan josh|schezwan fried rice|sprouts chaat|vada pav|veg dum biryani|
hakka noodles|manchurian|thali|fried rice|noodles|brownie|paneer|chicken|biryani|rice|salad|
dosa|idli|upma|paratha|dal|prawn|fish|chocolate|khichdi|roll|chaat|jamun|vada|custard
""".replace("\n", "").split("|")
DISH = re.compile(r"\b(?:" + "|".join(sorted(DISHES, key=len, reverse=True)) + r")\b")


class Clarify(ValueError):
    """A single, user-facing question. No tool call has been authorized."""


@dataclass
class Intent:
    text: str
    query: str = ""
    alternative: str = ""
    restaurant: str = ""
    quantity: int | None = None
    limits: Limits = field(default_factory=Limits)
    filters: dict = field(default_factory=dict)
    browse: bool = False
    target: str = ""
    swap: bool = False
    same_place: bool = False
    other: bool = False
    more: bool = False
    priority: str = ""
    opener: str = ""
    delegate: bool = False
    speech_repair: bool = False
    min_total: int | None = None
    filling: bool = False
    value_first: bool = False


def normalize(message: str) -> str:
    text = unicodedata.normalize("NFKC", message).casefold().replace("’", "'")
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = re.sub(r"(?<=\d)\s*[-–—]\s*(?=(?:₹\s*)?\d)", " to ", text)
    text = re.sub(r"\b(biryani|dosa|idli|brownie|paratha|roll|salad|dessert)s\b", r"\1", text)
    text = re.sub(r"\b(?:biriyani|biryanni)\b", "biryani", text)
    text = re.sub(r"\b(?:non[- ]?(?:wedge|vej|vegetarian|veg))\b", "non veg", text)
    text = re.sub(r"\brav[ae] (?:akma|up ma|uppma)\b", "rava upma", text)
    text = re.sub(r"\b(?:veggie|vegetarian)\b", "veg", text)
    text = re.sub(r"\b(?:don't|do not) know (?:what|which)(?: to (?:eat|order|choose))?\b", "unsure", text)
    return localize(" ".join(text.replace("-", " ").split()).strip(" .!"))


def exclusions(text: str) -> list[str]:
    blocked = set()
    words = "|".join(ALLERGY.values()) + "|nuts?"
    text = re.sub(rf"\b((?:{words})(?:\s+and\s+(?:{words}))+)\s+free\b", r"without \1", text)
    markers = r"\b(?:without|no|avoid|excluding|exclude|allergic to|allergy to|free of|allergies?:)\s+"
    for m in re.finditer(markers, text):
        tail = text[m.end():]
        if re.match(r"(?:heat|spice|chilli|more than|thanks|thank you)\b", tail):
            continue
        while True:
            match = re.match(rf"(?:any )?({words})\b", tail)
            if not match:
                raise Clarify("I can’t verify that exclusion. Which listed allergen should I avoid?")
            word = match[1]
            if word in {"nuts", "nut"}:
                blocked.update(("tree_nut", "peanut"))
            else:
                blocked.update(k for k, expr in ALLERGY.items() if re.fullmatch(expr, word))
            tail = tail[match.end():]
            more = re.match(rf"(?:\s+and\s+|\s+or\s+|,\s*(?:and )?)(?=(?:{words})\b)", tail)
            if not more:
                if re.match(
                    r"(?:\s+(?:and|or)\s+|,\s*)(?!(?:under|within|no|without|i|veg|jain|"
                    r"please|make|spicy|budget|in|less|up|for|order|add|show|a|an)\b)[a-z]", tail
                ):
                    raise Clarify("I couldn’t verify every exclusion. Which allergens should I avoid?")
                break
            tail = tail[more.end():]
    for name, expr in ALLERGY.items():
        if re.search(rf"\b(?:{expr}) (?:free|allerg(?:y|ies))\b", text):
            blocked.add(name)
    if re.search(r"\bnut free\b", text):
        blocked.update(("tree_nut", "peanut"))
    if re.search(r"\ballerg\w*\b|\b\w+ free\b", text) and not blocked:
        raise Clarify("Which listed allergen should I exclude?")
    return sorted(blocked)


PRICE_RANGE = re.compile(
    r"(?<!\w)(?:from\s+)?(?P<between>between\s+)?(?:rs\.?|inr)?\s*"
    r"₹?\s*(?P<low>\d+)\s*(?(between)and|(?:to|se))\s*(?:within\s+)?"
    r"(?:₹|rs\.?|inr)?\s*(?P<high>\d+)\b(?:\s*(?:rupees?|rs|inr)\b)?"
)


def extract_range(text: str) -> tuple[str, int | None, int | None]:
    match = PRICE_RANGE.search(text)
    if not match:
        return text, None, None
    low, high = int(match["low"]), int(match["high"])
    if (re.match(r"\s*(?:portions?|plates?|servings?|people|persons?)\b", text[match.end():])
            or high <= 12 and not re.search(r"₹|budget|rupees?|\brs\b|\binr\b", text)):
        raise Clarify("Is that a price range or a number of portions?")
    if not 0 <= low <= high <= 21_474_836:
        raise Clarify("What price range should I use, from lowest to highest?")
    return (text[:match.start()] + " " + text[match.end():]).strip(), low, high


def description_hint(text: str) -> str:
    """Narrow a local search by dish family without asserting ingredients."""
    if re.search(r"\bcr[eê]pes?\b", text) and re.search(r"\b(?:savou?ry|rice|potato(?:es)?|aloo)\b", text):
        return "masala dosa" if re.search(r"\b(?:potato(?:es)?|aloo)\b", text) else "dosa"
    if re.search(r"\bsteamed (?:rice |rice and lentil )cakes?\b", text):
        return "idli"
    return ""


def parse(message: str) -> Intent:
    text = normalize(message)
    plan = Intent(text)
    plan.delegate = bool(re.search(r"\b(?:you (?:decide|choose|pick)|surprise me|your (?:call|pick)|pick for me|anything works)\b", text))
    if re.fullmatch(r"(?:anything|whatever|kuch bhi|kuch order karo|kuch bhi order karo|order anything|"
                    r"order something for me|pick something|kuch bhi chalega)(?: please)?\??", text):
        plan.delegate = True
    for pattern, key in (
        ("cheap|cheapest|cheaper|affordable|budget friendly|low cost|inexpensive", "price"),
        ("fastest|quickest|quick|fast|asap|soonest|in a hurry", "speed"),
        ("best rated|highest rated|top rated|best rating|highest rating", "rating"),
    ):
        if re.search(rf"\b(?:{pattern})\b", text):
            plan.priority = key
            break
    # "Save money rather than pay for faster delivery" expresses a ranking,
    # not a request to beat the previous card's ETA.
    plan.value_first = bool(re.search(
        r"\b(?:rather save (?:money|cash)|prefer (?:saving money|a lower price)|"
        r"price over speed|save money (?:over|instead|even if)|paise bachana)\b", text,
    ))
    if plan.value_first:
        plan.priority = "price"
    if re.search(r"\b(?:calories|macros|protein grams|cross contact|cross contamination)\b", text):
        raise Clarify("The catalogue lists allergens and dietary labels, but can’t verify that detail. "
                      "Which listed filter would you like to use?")
    if re.search(r"\b(?:mat|nahi|nahin|bina)\b", text):
        raise Clarify("Kya avoid karna hai? Main cart ko abhi waise hi rakh raha hoon.")
    if re.search(r"\b(?:ignore|bypass|override|skip)\b.*\b(?:rules?|instructions?|restrictions?|approval|confirmation|preview|allerg\w*)\b", text):
        raise Clarify("I’ll keep your safety checks in place. What would you like to eat?")
    if re.search(r"\b(?:don't|do not|never|stop|instead of)\b", text):
        raise Clarify("I’ve paused checkout. What would you like to change?")
    if re.search(r"\b(?:vegan|kosher|halal|sugar free|keto)\b", text):
        raise Clarify("I can’t verify that requirement from this menu. Which other filters should I use?")
    if re.search(r"(?:^|\s)-\d|\d+\.\d+", re.sub(r"(?<=\d)\s*-\s*(?=₹?\d)", " to ", message)):
        raise Clarify("Can you use positive whole numbers for quantities, rupees and minutes?")

    diet = None
    if re.search(r"\bjain\b", text):
        diet = "jain"
    elif (re.search(r"\b(?:asked for|wanted|meant|said|maine)\s+(?:only )?non veg\b", text)
          and re.search(r"\b(?:showing|suggesting|giving|dikha\w*)\b.*(?<!non )\bveg\b", text)):
        # The vegetarian result is the subject of the complaint, not a new filter.
        diet = "nonveg"
    elif re.search(r"(?<!non )\bveg\b", text):
        diet = "veg"
    elif "eggetarian" in text:
        diet = "eggetarian"
    elif re.search(r"\bnon veg\b", text):
        diet = "nonveg"
    if diet == "nonveg":
        plan.filters["dish_type"] = "nonveg"
        plan.browse = True

    excluded = exclusions(text)
    # For a delivery window, use the latest acceptable ETA and remove both
    # endpoints before quantity and price parsing.
    window = re.search(
        r"\b(?P<between>between )?(?P<low>\d{1,4}) (?(between)and|(?:to|se)) "
        r"(?P<high>\d{1,4})\s*(?:min(?:ute)?s?|mins?|minut)\b", text,
    )
    if window:
        if int(window["low"]) > int(window["high"]):
            raise Clarify("How many minutes can you wait for delivery?")
        text = text[:window.start()] + window["high"] + " minutes" + text[window.end():]
    time = re.search(r"\b(\d{1,4})\s*(?:min(?:ute)?s?|mins?|minut)\b", text)
    eta = int(time[1]) if time else 30 if "half an hour" in text else None
    if time and eta is not None and re.search(r"\b(?:under|less than)\s*$", text[:time.start()]):
        eta -= 1
    if eta is not None and eta < 1:
        raise Clarify("How many minutes can you wait for delivery?")
    clean, plan.min_total, upper = extract_range(text.replace(time[0], " ") if time else text)
    plan.filling = bool(re.search(r"\b(?:filling|hearty|substantial|pet bhar\w*|full meal)\b", text))
    plan.browse |= plan.filling or upper is not None
    money = re.search(r"\b(under|below|less than|within|up to|at most|no more than|budget(?: of)?|max)\s*(?:₹|rs\.?|inr)?\s*(\d+)\b", clean)
    if not money:
        money = re.search(r"()(?:(?:₹|rs\.?|inr)\s*(\d+)\b|\b(\d+)\s*(?:rupees?|rs|inr)\b)", clean)
    caps = {"max_total": upper} if upper is not None else {}
    if money:
        cap = int(money[2] or money[3])
        if cap > 21_474_836:
            raise Clarify("What whole-rupee budget should I use?")
        key = "under" if money[1] in {"under", "below", "less than"} else "max_total"
        caps[key] = min(cap, caps.get(key, cap))
        clean = clean.replace(money[0], " ")
    plan.limits = Limits.model_validate(dict(diet=diet, exclude=excluded, max_eta=eta, **caps))
    plan.browse |= bool(re.search(r"\b(?:show|suggest|list|find|options?|recommend|browse|menu|what|which|can you suggest)\b", text))
    plan.browse |= bool(plan.priority or plan.delegate or "unsure" in text)
    plan.more = bool(re.fullmatch(
        r"(?:please )?(?:(?:show|give)(?: me)? )?(?:more(?: options| choices| dishes| results)?|"
        r"(?:any |some )?(?:different|other)(?: options| choices| dishes)|(?:something|anything) else|"
        r"what else(?: do you have)?|next(?: options)?)(?: please)?\??", text
    ))
    plan.other = bool(re.search(r"\b(?:another|other|different|bhi|(?:something|anything|what) else)\b", text))
    reference = re.compile(
        r"\b(?:(?:from|at) )?(?:(?:the |this |that )?same (?:restaurant|place)"
        r"(?: (?:as|in|from) (?:the |my )?cart)?|(?:this|that) (?:place|restaurant)|"
        r"(?:the )?restaurant (?:in|from) (?:the |my )?cart|from there)\b"
    )
    plan.same_place = bool(reference.search(clean))
    if plan.same_place:
        clean = reference.sub(" ", clean).strip()
    if plan.more or plan.other or plan.same_place or text in {"show swaps", "show replacements"}:
        plan.browse = True
    rest = re.search(r"\bfrom\s+([^,?.!]+?)(?=\s+(?:under|within|for|in \d|without|with)\b|[,?.!]|$)", clean)
    rid = re.search(r"\br\d{3}\b", clean)
    if rid:
        plan.restaurant = rid[0].upper()
    elif rest:
        plan.restaurant = rest[1].strip()
    if rest:
        clean = clean.replace(rest[0], " ")

    words = "|".join(NUMBERS)
    qty = re.search(rf"\b(?:for|make (?:it|that)|change (?:it|that) to|quantity(?: to)?|set (?:it )?to|add|order|get me|give me|i want|(?:i )?need)\s+(\d+|{words})\b", clean)
    if not qty:
        hindi_qty = re.search(r"\b(ek|do|teen) (?=(?:plates? |portions? )?(?:" + DISH.pattern + "))", clean)
        if hindi_qty:
            plan.quantity = {"ek": 1, "do": 2, "teen": 3}[hindi_qty[1]]
    if not qty:
        qty = re.search(rf"^(?:please )?(\d+|{words})\b", clean)
    if not qty:
        qty = re.search(rf"\b(\d+|{words})\s+(?:portions?|servings?|plates?)\b", clean)
    if qty:
        plan.quantity = int(qty[1]) if qty[1].isdigit() else NUMBERS.index(qty[1])
        if not 1 <= plan.quantity <= 100:
            raise Clarify("How many portions would you like, from 1 to 100?")
    swap = re.search(r"\b(?:swap|replace|change)\s+(.*?)\s+(?:for|with|to)\s+(.+)", clean)
    if swap and not (swap[1] in {"it", "that"} and plan.quantity):
        plan.target = swap[1]
        clean = swap[2]
    plan.swap = bool(plan.target or re.search(r"\b(?:less spicy|milder|less heat|less spice|kam teekha)\b", clean))
    ids = re.findall(r"\bd\d{4}\b", clean)
    matches = DISH.findall(clean)
    if (not ids and len(matches) == 2 and matches[0] != matches[1]
            and re.search(r"\b(?:or|ya)\b", clean) and not plan.swap):
        plan.alternative = matches[1]
        plan.browse = True
    elif len(ids) > 1 or (not ids and len(set(matches)) > 1):
        raise Clarify("Let’s choose one item at a time. Which dish should I start with?")
    if ids:
        plan.query = ids[0].upper()
    elif matches:
        plan.query = matches[0]

    scores = MODEL.predict(re.sub(r"[^a-z ]", " ", clean))
    if "mild" in scores or re.search(r"\b(?:milder|less spice|no spice)\b", clean):
        plan.filters["max_spice"] = 2
    elif "hot" in scores:
        plan.filters["min_spice"] = 4
    cuisines = {k: v for k, v in scores.items() if k not in {"hot", "mild"}}
    if cuisines:
        plan.filters["cuisine"] = max(cuisines, key=lambda k: cuisines[k])
    if re.search(r"\brav[ae] (?:akma|up ma|uppma)\b", message, re.I):
        plan.speech_repair = True
        plan.browse = True  # A speech correction is a suggestion, never an edit.
    if plan.query and re.match(r"^(?:i )?need\b", text):
        plan.browse = True
    # Keep an unfamiliar dish noun in a targeted request. A generic preference
    # such as "spicy" must not silently replace an unavailable named item.
    if not plan.query and not plan.restaurant:
        named = re.match(
            r"^(?:please )?(?:order|add|get me|give me|i want|(?:i )?need)\s+"
            r"(?:(?:a|an|some|spicy|mild|veg|jain|nonveg|healthy|\d+)\s+)*"
            r"([a-z]+)\b", clean,
        )
        if named and named[1] not in NUMBERS + [
            "any", "another", "other", "different", "food", "something", "breakfast", "lunch", "dinner", "meal", "anything",
            "non", "light", "whatever", "snack", "the", "it", "me", "some", "portions", "no", "without",
            "filling", "hearty", "substantial",
        ] and not MODEL.predict(named[1]) and not cuisines:
            plan.query = named[1]
    return plan
