"""Normalize everyday Roman Hindi and common hi-IN speech transcripts before parsing."""

import re


WORDS = {
    "मुझे": "mujhe", "कुछ": "kuch", "दिखाओ": "dikhao", "बताओ": "batao", "भाई": "bhai",
    "चाहिए": "chahiye", "जल्दी": "jaldi", "बिना": "bina", "शाकाहारी": "veg", "वेज": "veg",
    "जैन": "jain", "नॉन": "non", "अंडा": "egg", "अंडे": "egg", "मूंगफली": "peanut",
    "दूध": "milk", "सोया": "soy", "तीखा": "teekha", "कम": "kam", "मीठा": "meetha",
    "सस्ता": "sasta", "और": "aur", "में": "mein", "से": "se", "के": "ke", "तक": "tak",
    "अंदर": "andar", "नीचे": "neeche", "रुपए": "rs", "रुपये": "rs", "मिनट": "minutes",
    "एक": "ek", "दो": "do", "तीन": "teen", "पहला": "pehla", "दूसरा": "dusra", "वाला": "wala",
    "डोसा": "dosa", "दोसा": "dosa", "इडली": "idli", "बिरयानी": "biryani", "पनीर": "paneer",
    "मसाला": "masala", "चिकन": "chicken", "साउथ": "south", "इंडियन": "indian",
    "मिठाई": "mithai", "कर": "kar", "दोनों": "dono", "कार्ट": "cart", "ऑर्डर": "order",
    "हाँ": "haan", "हां": "haan", "नहीं": "nahi", "मत": "mat", "डालना": "daalna", "चावल": "rice", "चाइनीज": "chinese",
}

HINDI = re.compile(
    r"[\u0900-\u097f]|\b(?:namaste|bhai|yaar|mujhe|chahiye|dikha\w*|batao|bataana|kuch|kya|kaisa|"
    r"kaise|badhiya|mast|theek|pet bhar\w*|kaunsa|kaun|wala|wali|waala|wahi|aur|teekhi?|teekha|tikha|meetha|mithai|jaldi|sast\w+|"
    r"th?od[aie]|zara|m(?:i|ee|e)th?aa?|mithas|mithaas|kh?aunga|khaana|khau|"
    r"chah?i?ye|chaiye|bh[ie]|karo|de do|pehla|pahla|doosra|dusra|teesra|"
    r"meri|mera|maine|toh|bolo|kyun?|kyon|hain?|hoon|kaafi|lagta|lagenge|milega|raha|"
    r"aaj|mann|mein|tum|tumhe|aap|apne|liye|khao|khaun|karna|chahoge|karein|karo|ya|thik|"
    r"kitn[ai]|kaunse|kaisi|karen|karun|karna|suna|rahega|pehle|kam|ek|nhi|mujhko|"
    r"pasand|chalo|sahi|achha|badiya|badhiya|suno|halka|shukriya|hinglish|"
    r"bina|mat|nahi|nahin|haan|kar do|kardo|ke andar|se kam|tak|bhookh|khana|acha|accha)\b", re.I
)


def hinglish(message: str) -> bool:
    """Language follows this turn. A dish name alone is not a language signal."""
    if re.search(r"\b(?:in english|english please|english mein)\b", message, re.I):
        return False
    return bool(HINDI.search(re.sub(r"\bchow mein\b", "", message, flags=re.I)))


def localize(text: str) -> str:
    if re.search(r"[\u0900-\u097f]", text):
        text = re.sub(r"[\u0966-\u096f]", lambda m: str(int(m[0])), text)
        text = re.sub(r"[\u0900-\u0963]+", lambda m: WORDS.get(m[0], m[0]), text).strip("। ")
    replacements = (
        (r"\b(?:nhi|nai chahiye)\b", "nahi"),
        (r"\b(?:mungfali|moongfali|moongphali|mungphali)\b", "peanut"),
        (r"\b(?:anda|ande)\b", "egg"),
        (r"\b(?:shakahari|shaakahari)\b", "veg"),
        (r"\b(?:kam (?:teekha|tikha|mirch|spicy)|(?:teekha|tikha|spicy) (?:nahi|nahin))\b", "mild"),
        (r"\b(?:teekhi?|tikha|chatpata|masaledar)\b", "spicy"),
        (r"\b(?:aadhe? ghante?|aadha ghanta)\b", "30 minutes"),
        (r"\b(?:rupay|rupaye|rupaiye|rupey)\b", "rupees"),
        (r"(?:₹\s*)?(\d+)\s*(?:rs|rupees?)?\s*(?:se kam|ke (?:neeche|niche))\b", r"under \1"),
        (r"(?:₹\s*)?(\d+)\s*(?:rs|rupees?)?\s*(?:ke andar|tak|mein|me)\b", r"within \1"),
        (r"\b([a-z]+) aur ([a-z]+) ke bina\b", r"without \1 and \2"),
        (r"\b([a-z]+) (?:ke bina|mat (?:dalna|daalna|dena)|nahi chahiye|se allergy)\b", r"without \1"),
        (r"\bbina\b", "without"),
        (r"\b(?:dikhao|dikha do|batao|suggest karo|kuch aur dikhao)\b", "show"),
        (r"\b(?:usi|ussi|wahi|same) (?:restaurant|jagah|dukaan) se\b", "from the same restaurant"),
        (r"\b(?:kuch aur|aur kuch)\b", "something else"),
        (r"\b(?:m(?:i|ee|e)th?aa?|mithai)\b", "dessert"),
        (r"\b(?:halka|halka phulka)\b", "light"),
        (r"\b(?:sasta|sasti|saste)\b", "cheap"),
        (r"\bjaldi\b", "quick"),
        (r"\b(?:aur)\b", "and"),
    )
    if re.fullmatch(r"(?:sabse )?(?:sasta|sasti) (?:kaun ?sa|kaunsi) hai\??", text):
        return "which one is cheapest"
    if re.fullmatch(r"(?:kaun ?sa|kaunsi) (?:sabse )?jaldi (?:aayega|ayega)\??", text):
        return "which one is fastest"
    if re.fullmatch(r"(?:kuch aur|aur (?:kuch|options?))(?: dikhao| batao)?\??", text):
        return "show more"
    if re.fullmatch(r"(?:tum|aap) (?:hi )?(?:batao|decide karo|chuno|choose karo)", text):
        return "you decide"
    quantity = re.fullmatch(r"(?:isko |quantity )?(do|2|teen|3|ek|1) (?:kar do|kardo)", text)
    if quantity:
        return "make it " + {"do": "2", "teen": "3", "ek": "1"}.get(quantity[1], quantity[1])
    for pattern, replacement in replacements:
        text = re.sub(pattern, replacement, text)
    return " ".join(text.split())


HINDI_ERRORS = {
    "DIET_OR_ALLERGEN": "Ye dish tumhari diet ya allergy se match nahi karti.",
    "OVER_BUDGET": "Isse cart ka total budget se zyada ho jayega.",
    "OVER_ETA": "Is order ki delivery mein zyada waqt lagega.",
    "CLOSED": "Ye restaurant abhi band hai.",
    "EMPTY_CART": "Abhi cart khaali hai.",
    "INVALID_SESSION": "Dobara sign in karo.",
    "STALE_CART": "Cart badal gaya hai. Naya preview dekh lo.",
    "TOO_LATE_TO_CANCEL": "Khana ban raha hai, ab order cancel nahi ho sakta.",
}


def localized_question(message: str) -> str:
    """Shared safety refusals for parser, cart and stale-selection errors."""
    if message.startswith("What price range"):
        return "Kitne se kitne rupaye tak dekhun?"
    if message.startswith("Is that a price range"):
        return "Budget bata rahe ho ya kitni plates chahiye?"
    if "allergen" in message:
        return "Menu se ye confirm nahi kar sakta. Kaunsa allergen avoid karna hai?"
    if message.startswith(("Your cart changed", "Your cart has changed")):
        return "Cart badal gaya hai. Dobara check karun?"
    if message.startswith("That option isn’t listed"):
        return "Ye option list mein nahi hai. Kaunsi dish dekhni hai?"
    if message.startswith(("How many portions", "Can you use positive")):
        return "Kitne portion chahiye? Ek se sau tak ka number batao."
    if message.startswith(("I can’t verify that requirement", "The catalogue lists")):
        return "Menu mein iski jaankari nahi hai. Koi aur filter lagayein?"
    if message.startswith(("Which dish in your cart", "Which item would you like to replace")):
        return "Cart ki kaunsi dish badalni hai?"
    if message.startswith("Let’s choose one item"):
        return "Ek baar mein ek dish chunte hain. Pehle kaunsi chahiye?"
    return message
