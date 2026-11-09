"""Tokenisation and Hindi/Hinglish normalisation shared by all retrievers and guards."""
from __future__ import annotations

import math
import re

# Romanised Hindi / Hinglish -> English retrieval terms.
HINGLISH = {
    "mandir": "temple", "kila": "fort", "qila": "fort", "pahad": "mountain", "pahadi": "hills",
    "jungle": "wildlife", "bazaar": "market", "bazar": "market", "jheel": "lake", "samundar": "sea",
    "ghoomna": "travel", "yatra": "trip", "safar": "trip", "khana": "food", "shaakahari": "veg",
    "shakahari": "veg", "sasta": "budget", "mehenga": "premium", "dharohar": "heritage",
    "registan": "desert", "raat": "night", "barish": "rain", "sardi": "winter", "garmi": "summer",
    "shaanti": "peace", "parivar": "family", "buzurg": "senior", "bacche": "children", "din": "days",
    "ka": "", "ki": "", "ke": "", "ko": "", "mein": "", "me": "", "se": "", "tak": "", "hai": "", "ek": "",
    "ghumne": "travel", "jana": "go", "jaana": "go", "chahiye": "", "kharcha": "cost",
}
STOP = {"a", "an", "the", "in", "on", "of", "for", "to", "and", "or", "with", "is", "are", "i", "we", "my", "our",
        "want", "need", "trip", "plan", "please", "me", "us", "from", "at", "by", "it", "this", "that"}
_WORD = re.compile(r"[\wऀ-ॿ]+", re.UNICODE)

# Devanagari keywords -> English.
DEVANAGARI = {
    "मंदिर": "temple", "किला": "fort", "पहाड़": "mountain", "जंगल": "wildlife", "झील": "lake",
    "रेगिस्तान": "desert", "जयपुर": "jaipur", "लद्दाख": "ladakh", "लेह": "leh", "सिक्किम": "sikkim",
    "राजस्थान": "rajasthan", "गुजरात": "gujarat", "शिमला": "shimla", "मनाली": "manali",
    "उदयपुर": "udaipur", "गोवा": "goa", "दुबई": "dubai", "बजट": "budget", "परिवार": "family",
    "दिल्ली": "delhi", "मुंबई": "mumbai", "कोलकाता": "kolkata", "चेन्नई": "chennai", "पुणे": "pune", "अहमदाबाद": "ahmedabad",
    "जोधपुर": "jodhpur", "जैसलमेर": "jaisalmer", "गंगटोक": "gangtok", "दार्जिलिंग": "darjeeling", "गुवाहाटी": "guwahati",
    "जनवरी": "january", "फरवरी": "february", "मार्च": "march", "अप्रैल": "april", "मई": "may", "जून": "june", "जुलाई": "july",
    "अगस्त": "august", "सितंबर": "september", "अक्टूबर": "october", "नवंबर": "november", "दिसंबर": "december",
    "से": "se", "घूमना": "travel", "चाहिए": "chahiye", "है": "hai", "मुझे": "mujhe",
}


def tokenize(text: str, *, keep_stop: bool = False) -> list[str]:
    """Lowercase, normalise Hinglish/Devanagari to English terms, drop stopwords."""
    out: list[str] = []
    for tok in _WORD.findall(text.lower()):
        tok = DEVANAGARI.get(tok, tok)
        tok = HINGLISH.get(tok, tok)
        if not tok or (tok in STOP and not keep_stop):
            continue
        out.extend(tok.split())
    return out


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(a))
