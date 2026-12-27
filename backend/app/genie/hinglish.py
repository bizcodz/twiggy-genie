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
    r"kaunsa|kaun|wala|wali|waala|wahi|aur|teekhi?|teekha|tikha|meetha|mithai|jaldi|sast\w+|"
    r"bina|mat|nahi|nahin|haan|kar do|kardo|ke andar|se kam|tak|bhookh|khana|acha|accha)\b", re.I
)


def localize(text: str) -> str:
    if re.search(r"[\u0900-\u097f]", text):
        text = re.sub(r"[\u0966-\u096f]", lambda m: str(int(m[0])), text)
        text = re.sub(r"[\u0900-\u0963]+", lambda m: WORDS.get(m[0], m[0]), text).strip("। ")
    replacements = (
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
        (r"\b(?:meetha|mitha|mithai)\b", "dessert"),
        (r"\b(?:halka|halka phulka)\b", "light"),
        (r"\b(?:sasta|sasti|saste)\b", "cheap"),
        (r"\bjaldi\b", "quick"),
        (r"\b(?:aur)\b", "and"),
    )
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
